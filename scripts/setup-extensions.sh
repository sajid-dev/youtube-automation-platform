#!/bin/sh
# Create the PostgreSQL extensions the migrations need but cannot create themselves (pgvector is not a
# trusted extension, so the database superuser must create it). Needed once on a data volume created before
# pgvector was added; new volumes get it from db/init. Idempotent.
# Usage: scripts/setup-extensions.sh [--test]
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
[ "${1:-}" = "--test" ] && { YTAUTO_STACK=test; export YTAUTO_STACK; }
. "$repo_root/scripts/compose.sh"
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then env_file="$repo_root/.env.test"; else env_file="$repo_root/.env"; fi
[ -f "$env_file" ] || { echo "setup-extensions: $env_file missing" >&2; exit 1; }
set -a; . "$env_file"; set +a
$COMPOSE up -d --build --wait postgres >/dev/null
$COMPOSE exec -T postgres psql -v ON_ERROR_STOP=1 -X -q -U postgres -d "$YTAUTO_DB_NAME" \
  -c 'CREATE EXTENSION IF NOT EXISTS vector;'
echo "setup-extensions: pgvector is available in $YTAUTO_DB_NAME"
