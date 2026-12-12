#!/bin/sh
# Delete the production stack so the next `scripts/stack.sh setup` is a first installation. Removes the
# containers and all three volumes (database, n8n data with its owner account and credentials, working
# files) and takes .env out of the way. Kept: ./backups, the built images, the code, Google Drive and
# YouTube. The test stack (ytauto-test) is not touched.
#
# Before deleting anything it writes backups/pre-reset-<stamp>/:
#   env                    the .env that was in use
#   n8n-config             n8n's own config file, which holds the encryption key its credentials use
#   ytauto-<stamp>.dump    both databases (pg_dump -Fc, as the database superuser over the local socket,
#   n8n-<stamp>.dump       so it works even when .env no longer matches the database passwords)
# The dumps restore with scripts/restore.sh, but only with the N8N_ENCRYPTION_KEY from n8n-config.
# If a dump fails, nothing is deleted.
#
# Usage: scripts/reset-stack.sh [--no-backup] [--yes]
#   --no-backup  skip the database dumps (env and n8n-config are still saved)
#   --yes        do not ask; without it you must type "delete everything"
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo_root"
dump=1 assume_yes=0
for arg in "$@"; do
  case "$arg" in
    --no-backup) dump=0 ;;
    --yes) assume_yes=1 ;;
    *) echo "reset-stack: unknown option $arg (--no-backup, --yes)" >&2; exit 2 ;;
  esac
done

project=ytauto
env_file="$repo_root/.env"
# Compose needs every required variable even to take the stack down; without .env the template's
# placeholders are enough.
if [ -f "$env_file" ]; then compose_env=$env_file; else compose_env="$repo_root/.env.example"; fi
COMPOSE="docker compose -p $project --env-file $compose_env -f $repo_root/docker-compose.yml"
env_value() { sed -n "s/^$1=//p" "$compose_env" | tail -n 1; }
die() { printf 'reset-stack: %s\n' "$*" >&2; exit 1; }

docker info >/dev/null 2>&1 || die "Docker is not running; start Docker Desktop first"
volumes=$(docker volume ls -q --filter "label=com.docker.compose.project=$project")
containers=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
if [ -z "$volumes" ] && [ -z "$containers" ] && [ ! -f "$env_file" ]; then
  echo "reset-stack: nothing to delete; run scripts/stack.sh setup for a fresh installation"
  exit 0
fi

echo "This deletes the production stack '$project':"
[ -n "$containers" ] && echo "  - $(echo "$containers" | wc -l | tr -d ' ') container(s)"
for v in $volumes; do echo "  - volume $v"; done
[ -f "$env_file" ] && echo "  - .env (moved into the backup folder)"
echo "Every video, channel, setting, n8n credential and the n8n owner account goes with it."
if [ "$dump" -eq 1 ]; then echo "Both databases are dumped first."; else echo "The databases are NOT dumped (--no-backup)."; fi
if [ "$assume_yes" -eq 0 ]; then
  [ -t 0 ] || die "no terminal to confirm in; run it in a terminal or pass --yes"
  printf 'Type "delete everything" to continue: '
  read -r answer
  [ "$answer" = "delete everything" ] || die "not confirmed; nothing was changed"
fi

stamp=$(date +%Y%m%d-%H%M%S)
dest="$repo_root/backups/pre-reset-$stamp"
(umask 077; mkdir -p "$dest")
[ -f "$env_file" ] && (umask 077; cp "$env_file" "$dest/env")

if echo "$volumes" | grep -qx "${project}_n8n_data"; then
  (umask 077; docker run --rm --entrypoint cat -v "${project}_n8n_data:/d:ro" n8nio/n8n:3.4.2 /d/config \
     > "$dest/n8n-config" 2>/dev/null) || { rm -f "$dest/n8n-config"; echo "reset-stack: n8n has no config file yet"; }
fi

if [ "$dump" -eq 1 ] && echo "$volumes" | grep -qx "${project}_pgdata"; then
  $COMPOSE up -d --wait postgres >/dev/null || die "PostgreSQL did not start; nothing was deleted (or pass --no-backup)"
  for db in "$(env_value YTAUTO_DB_NAME)" "$(env_value N8N_DB_NAME)"; do
    exists=$($COMPOSE exec -T postgres psql -X -qAt -U postgres -d postgres \
               -c "SELECT 1 FROM pg_database WHERE datname = '$db'" </dev/null) ||
      die "could not query PostgreSQL; nothing was deleted"
    if [ "$exists" != 1 ]; then echo "reset-stack: database $db does not exist; nothing to dump"; continue; fi
    (umask 077; $COMPOSE exec -T postgres pg_dump -U postgres -Fc "$db" </dev/null > "$dest/$db-$stamp.dump") ||
      die "dump of $db failed; nothing was deleted"
  done
fi
echo "reset-stack: saved to backups/pre-reset-$stamp/: $(ls "$dest" | tr '\n' ' ')"

$COMPOSE down -v --remove-orphans
left=$(docker volume ls -q --filter "label=com.docker.compose.project=$project")
[ -z "$left" ] || die "these volumes are still there (is something using them?): $left"
rm -f "$env_file"

cat <<EOF

reset-stack: the stack is gone. For a fresh installation:
  scripts/stack.sh setup
then save the new N8N_ENCRYPTION_KEY from .env in your password manager, create the n8n owner account
at http://localhost:5678 and fill in the credential placeholders (docs/runbooks/installation.md).
The old .env and n8n key are in backups/pre-reset-$stamp/; delete that folder once you no longer need it.
EOF
