#!/bin/sh
# Create or repair the web application's read-only database role on a running stack. Needed once on
# an installation created before the web application, and after restoring a backup into a new
# volume (roles are global and not in the dump). Applies the same SQL as first-start init
# (db/init/02-create-web-role.sh). Idempotent. The password travels on stdin, never on a command line.
# Usage: scripts/setup-web-role.sh [--test]
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
[ "${1:-}" = "--test" ] && { YTAUTO_STACK=test; export YTAUTO_STACK; }
. "$repo_root/scripts/compose.sh"
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then env_file="$repo_root/.env.test"; else env_file="$repo_root/.env"; fi
[ -f "$env_file" ] || { echo "setup-web-role: $env_file missing; run scripts/init-env.sh first" >&2; exit 1; }
set -a; . "$env_file"; set +a
: "${WEB_DB_USER:?WEB_DB_USER missing from $env_file; run scripts/init-env.sh to add it}"
: "${WEB_DB_PASSWORD:?WEB_DB_PASSWORD missing from $env_file; run scripts/init-env.sh to add it}"

printf '%s\n' "$WEB_DB_PASSWORD" |
  $COMPOSE exec -T -e WEB_DB_USER="$WEB_DB_USER" -e YTAUTO_DB_NAME="$YTAUTO_DB_NAME" \
    -e YTAUTO_DB_USER="$YTAUTO_DB_USER" -e N8N_DB_NAME="$N8N_DB_NAME" postgres \
    sh -c 'IFS= read -r WEB_DB_PASSWORD; export WEB_DB_PASSWORD; exec sh /docker-entrypoint-initdb.d/02-create-web-role.sh'
