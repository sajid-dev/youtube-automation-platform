#!/bin/sh
# Everyday commands for the production stack, so the procedures in docs/runbooks/installation.md and
# docs/runbooks/startup-shutdown.md run in the right order. Every command is safe to run again, and none
# deletes a volume. The test stack is run by scripts/run-tests.sh, not by this script.
#
# Usage: scripts/stack.sh <command>
#   setup [--no-backup]  First installation, and after every `git pull`:
#                          1. .env: create it, or add the variables a newer .env.example introduced
#                          2. build the images
#                          3. Operator sign-in for the web application, if none is set (asks in the terminal)
#                          4. back up both databases and the workflows as n8n has them (skipped on a new
#                             installation; --no-backup skips it)
#                          5. pgvector in the application database (scripts/setup-extensions.sh)
#                          6. start everything (the migrate service applies new migrations)
#                          7. the web application's read-only role (scripts/setup-web-role.sh)
#                          8. n8n credentials: rewrite the generated ones, add missing placeholders
#                          9. import and publish every workflow in workflows/
#   start                Start every service and wait until all are healthy.
#   stop                 Stop the containers; all data is kept. Work in progress resumes on start.
#   status               Containers, n8n and web health, newest backup, Operator sign-in.
#   backup               Take a backup of both databases now.
#   logs [service]       Last 100 log lines of one service, or of all.
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo_root"
unset YTAUTO_STACK
. "$repo_root/scripts/compose.sh"
env_file="$repo_root/.env"

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'stack: %s\n' "$*" >&2; exit 1; }
env_value() { sed -n "s/^$1=//p" "$env_file" 2>/dev/null | tail -n 1; }
running() { [ -n "$($COMPOSE ps -q --status running "$1" 2>/dev/null)" ]; }
has_data() { # the application database exists and holds the schema
  running postgres || return 1
  db=$(env_value YTAUTO_DB_NAME)
  [ "$($COMPOSE exec -T postgres psql -X -qAt -U postgres -d "${db:-ytauto}" \
        -c "SELECT to_regclass('public.videos') IS NOT NULL" 2>/dev/null </dev/null)" = t ]
}

backup_now() {
  running backup || die "the backup service is not running; start the stack first (scripts/stack.sh start)"
  $COMPOSE exec -T backup sh /usr/local/bin/backup-loop.sh --once </dev/null ||
    die "backup failed; see 'docker compose logs --tail 50 backup'"
  echo "stack: backup written to ./backups ($(ls -1t backups/ytauto-*.dump 2>/dev/null | head -n 1))"
}

cmd_setup() {
  no_backup=0
  [ "${1:-}" = "--no-backup" ] && no_backup=1

  say "1/9 environment file"
  sh scripts/init-env.sh

  say "2/9 build images"
  $COMPOSE build -q || die "image build failed"

  say "3/9 Operator sign-in for the web application"
  if [ -n "$(env_value WEB_OPERATOR_PASSWORD_HASH)" ]; then
    echo "stack: set (change it with scripts/set-web-password.sh)"
  elif [ -t 0 ]; then
    sh scripts/set-web-password.sh
  else
    die "no Operator password yet; run scripts/set-web-password.sh in a terminal, then this again"
  fi

  say "4/9 backup before changing anything"
  if [ "$no_backup" -eq 1 ]; then
    echo "stack: skipped (--no-backup)"
  elif has_data && running backup && running n8n; then
    backup_now
    stamp=$(date +%Y%m%d-%H%M%S)
    mkdir -p "backups/workflows-$stamp"
    sh scripts/export-workflows.sh --dest "backups/workflows-$stamp" >/dev/null ||
      die "could not save the current workflows; nothing was changed"
    echo "stack: workflows as n8n had them saved in backups/workflows-$stamp (step 9 replaces them)"
  elif has_data; then
    die "the stack holds data but is not fully running, so no backup could be taken; run scripts/stack.sh start, or add --no-backup"
  else
    echo "stack: new installation; nothing to back up"
  fi

  say "5/9 PostgreSQL extensions"
  sh scripts/setup-extensions.sh

  say "6/9 start the stack (migrations run first)"
  $COMPOSE up -d --wait --wait-timeout 600 || {
    $COMPOSE ps -a
    die "a service did not become healthy; see docs/runbooks/startup-shutdown.md (Troubleshooting)"
  }

  say "7/9 web application database role"
  sh scripts/setup-web-role.sh

  say "8/9 n8n credentials"
  sh scripts/setup-credentials.sh

  say "9/9 workflows"
  sh scripts/import-workflows.sh

  n8n_port=$(env_value N8N_HOST_PORT); web_port=$(env_value WEB_HOST_PORT)
  cat <<EOF

stack: setup finished.
  - New installation: create the n8n owner account at http://localhost:${n8n_port:-5678}, then fill in the
    credential placeholders (docs/runbooks/provider-keys.md, docs/runbooks/channel-onboarding.md).
  - Workflows were re-imported from workflows/. If you had enabled a node in the n8n editor (for example
    the weekly niche discovery schedule), enable it again.
  - Web application: http://localhost:${web_port:-3000}
EOF
}

cmd_status() {
  $COMPOSE ps -a
  n8n_port=$(env_value N8N_HOST_PORT); web_port=$(env_value WEB_HOST_PORT)
  printf '\nn8n health: %s\n' "$(curl -fsS -m 5 "http://127.0.0.1:${n8n_port:-5678}/healthz" 2>/dev/null || echo 'no answer')"
  code=$(curl -sS -m 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:${web_port:-3000}/api/health" 2>/dev/null || true)
  case "$code" in 200) web='ok (HTTP 200)' ;; ''|000) web='no answer' ;; *) web="HTTP $code" ;; esac
  printf 'web health: %s\n' "$web"
  newest=$(ls -1t backups/ytauto-*.dump 2>/dev/null | head -n 1)
  printf 'newest backup: %s\n' "${newest:-none in ./backups}"
  [ -n "$(env_value WEB_OPERATOR_PASSWORD_HASH)" ] || echo "web sign-in: not set; run scripts/set-web-password.sh"
}

[ $# -ge 1 ] || { sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
command=$1; shift
case "$command" in
  setup) cmd_setup "$@" ;;
  start|stop|status|backup|logs) [ -f "$env_file" ] || die ".env missing; run scripts/stack.sh setup" ;;
  *) die "unknown command '$command' (setup, start, stop, status, backup, logs)" ;;
esac
case "$command" in
  start) $COMPOSE up -d --wait --wait-timeout 600 || { $COMPOSE ps -a; exit 1; }
         echo "stack: running; check with scripts/stack.sh status" ;;
  stop) $COMPOSE stop; echo "stack: stopped; data kept. Start again with scripts/stack.sh start" ;;
  status) cmd_status ;;
  backup) backup_now ;;
  logs) $COMPOSE logs --tail 100 "$@" ;;
esac
