#!/bin/sh
# Restore the databases from the dumps the backup service writes (docs/runbooks/backup-restore.md).
# Usage: scripts/restore.sh <ytauto-*.dump> <n8n-*.dump> --verify [--test]
#            restores into scratch databases next to the real ones, prints row counts, drops them
#        scripts/restore.sh <ytauto-*.dump> <n8n-*.dump> --yes [--force] [--test]
#            REPLACES both databases. Meant for an empty stack; --force is needed when the application
#            database already holds videos.
# .env must hold the same N8N_ENCRYPTION_KEY as when the dump was taken, or n8n cannot read its credentials.
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
app_dump="" n8n_dump="" mode="" force=0
for arg in "$@"; do
  case "$arg" in
    --verify) mode=verify ;;
    --yes) mode=replace ;;
    --force) force=1 ;;
    --test) YTAUTO_STACK=test; export YTAUTO_STACK ;;
    -*) echo "restore: unknown option $arg" >&2; exit 2 ;;
    *) if [ -z "$app_dump" ]; then app_dump=$arg; elif [ -z "$n8n_dump" ]; then n8n_dump=$arg; else echo "restore: too many files" >&2; exit 2; fi ;;
  esac
done
[ -f "$app_dump" ] && [ -f "$n8n_dump" ] || { echo "restore: give the application dump and the n8n dump" >&2; exit 2; }
[ -n "$mode" ] || { echo "restore: choose --verify (safe) or --yes (replaces the databases)" >&2; exit 2; }
. "$repo_root/scripts/compose.sh"
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then env_file="$repo_root/.env.test"; else env_file="$repo_root/.env"; fi
[ -f "$env_file" ] || { echo "restore: $env_file missing" >&2; exit 1; }
set -a; . "$env_file"; set +a

su_sql() { $COMPOSE exec -T postgres psql -v ON_ERROR_STOP=1 -X -qAt -U postgres -d "$1" -c "$2"; }
restore_into() { # database owner dumpfile
  su_sql postgres "DROP DATABASE IF EXISTS \"$1\" WITH (FORCE)"
  su_sql postgres "CREATE DATABASE \"$1\" OWNER \"$2\""
  su_sql postgres "REVOKE ALL ON DATABASE \"$1\" FROM PUBLIC"
  su_sql postgres "GRANT CONNECT, CREATE, TEMPORARY ON DATABASE \"$1\" TO \"$2\""
  # As superuser, so that extensions and ownership come back as they were.
  $COMPOSE exec -T postgres pg_restore --exit-on-error -U postgres -d "$1" < "$3"
}
counts() { # database
  for t in channels niches videos approvals publications cost_entries assets events settings; do
    printf '%s=%s\n' "$t" "$(su_sql "$1" "SELECT count(*) FROM $t")"
  done
}

$COMPOSE up -d --wait postgres >/dev/null
if [ "$mode" = verify ]; then
  restore_into "${YTAUTO_DB_NAME}_restore_check" "$YTAUTO_DB_USER" "$app_dump"
  restore_into "${N8N_DB_NAME}_restore_check" "$N8N_DB_USER" "$n8n_dump"
  counts "${YTAUTO_DB_NAME}_restore_check"
  printf 'n8n_workflows=%s\n' "$(su_sql "${N8N_DB_NAME}_restore_check" 'SELECT count(*) FROM workflow_entity')"
  printf 'n8n_credentials=%s\n' "$(su_sql "${N8N_DB_NAME}_restore_check" 'SELECT count(*) FROM credentials_entity')"
  su_sql postgres "DROP DATABASE \"${YTAUTO_DB_NAME}_restore_check\" WITH (FORCE)"
  su_sql postgres "DROP DATABASE \"${N8N_DB_NAME}_restore_check\" WITH (FORCE)"
  echo "restore: verification finished; the real databases were not touched"
  exit 0
fi

have=$(su_sql "$YTAUTO_DB_NAME" "SELECT to_regclass('public.videos') IS NOT NULL" 2>/dev/null || echo f)
if [ "$have" = t ] && [ "$(su_sql "$YTAUTO_DB_NAME" 'SELECT count(*) FROM videos')" != 0 ] && [ "$force" -ne 1 ]; then
  echo "restore: the application database already holds videos; add --force to replace it" >&2
  exit 1
fi
$COMPOSE stop web n8n backup >/dev/null 2>&1 || true
restore_into "$YTAUTO_DB_NAME" "$YTAUTO_DB_USER" "$app_dump"
restore_into "$N8N_DB_NAME" "$N8N_DB_USER" "$n8n_dump"
# A dump from before pgvector has no vector extension, and the migrations cannot create it (only the
# superuser can): create it here, so the newer migrations applied below find it.
su_sql "$YTAUTO_DB_NAME" "CREATE EXTENSION IF NOT EXISTS vector"
# Roles are not part of a dump: the web application's read-only role and its grants are applied again.
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then sh "$repo_root/scripts/setup-web-role.sh" --test; else sh "$repo_root/scripts/setup-web-role.sh"; fi
$COMPOSE up -d --wait
counts "$YTAUTO_DB_NAME"
echo "restore: done. Sign in to n8n and the web application and check that credentials open."
echo "restore: the workflows are the ones in the dump; if this repository is newer, run scripts/stack.sh setup --no-backup."
