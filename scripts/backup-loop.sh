#!/bin/sh
# Runs in the `backup` service (docker-compose.yml): a pg_dump -Fc of the application and n8n databases into
# /backups (the ./backups folder on the host) every day at BACKUP_TIME (local time in settings.timezone),
# keeping BACKUP_KEEP of each.
# Catches up after the host slept. BACKUP_INTERVAL_SECONDS replaces the daily time (tests). A backup requested
# from the web application (settings.backup_requested_at) is taken within about a minute.
# `backup-loop.sh --once` takes one backup now and exits with its result.
set -u
umask 077
dir=${BACKUP_DIR:-/backups}
keep=${BACKUP_KEEP:-14}
at=$(printf '%s' "${BACKUP_TIME:-02:00}" | tr -d ':')
interval=${BACKUP_INTERVAL_SECONDS:-}

log() { printf '{"level":"%s","event":"%s","message":"%s"}\n' "$1" "$2" "$3"; }

app_sql() { # one statement against the application database; failures are ignored (the database may be down)
  PGPASSWORD="$YTAUTO_DB_PASSWORD" psql -h postgres -U "$YTAUTO_DB_USER" -d "$YTAUTO_DB_NAME" -qAt -c "$1" 2>/dev/null
}

dump() { # database user password prefix stamp
  partial="$dir/.partial-$4"
  if PGPASSWORD="$3" pg_dump -h postgres -U "$2" -Fc -f "$partial" "$1"; then
    mv "$partial" "$dir/$4-$5.dump"
  else
    rm -f "$partial"
    return 1
  fi
}

prune() { # prefix
  ls -1 "$dir/$1"-*.dump 2>/dev/null | sort -r | tail -n +"$((keep + 1))" | while IFS= read -r old; do rm -f "$old"; done
}

backup_once() {
  stamp=$(date +%Y%m%d-%H%M%S)
  ok=1
  dump "$YTAUTO_DB_NAME" "$YTAUTO_DB_USER" "$YTAUTO_DB_PASSWORD" ytauto "$stamp" || ok=0
  dump "$N8N_DB_NAME" "$N8N_DB_USER" "$N8N_DB_PASSWORD" n8n "$stamp" || ok=0
  if [ "$ok" -eq 1 ]; then
    rm -f "$dir/.last-failed"
    prune ytauto
    prune n8n
    log info backup_done "backup $stamp written"
    date +%s > "$dir/.last-done"
    app_sql "SELECT log_event('info', 'backup_done', NULL, NULL, NULL, 'Database backup $stamp written.', '{}')" >/dev/null || true
  else
    date > "$dir/.last-failed"
    log error backup_failed "backup $stamp failed; see the lines above"
    # Also shown in the web application, when the application database still answers.
    app_sql "SELECT log_event('error', 'backup_failed', NULL, NULL, NULL, 'The database backup failed; see the backup service log.', '{}')" >/dev/null || true
    return 1
  fi
}

fresh() { [ -n "$(find "$dir" -maxdepth 1 -name 'ytauto-*.dump' -mmin -1500 2>/dev/null)" ]; }

# A backup requested from the web application (settings.backup_requested_at, newer than the last backup).
requested() {
  req=$(app_sql "SELECT extract(epoch FROM (setting('backup_requested_at') #>> '{}')::timestamptz)::bigint") || return 1
  [ -n "$req" ] && [ "$req" -gt "$(cat "$dir/.last-done" 2>/dev/null || echo 0)" ]
}

mkdir -p "$dir"
if [ "${1:-}" = "--once" ]; then
  backup_once
  exit $?
fi
trap 'exit 0' TERM INT
fresh || backup_once || true
last=$(date +%s)
while :; do
  sleep 60 & wait $!
  if requested; then backup_once || true; last=$(date +%s); continue; fi
  if [ -n "$interval" ]; then
    [ $(( $(date +%s) - last )) -ge "$interval" ] && { backup_once || true; last=$(date +%s); }
    continue
  fi
  # BACKUP_TIME is local time in settings.timezone, the one time zone (the container runs in UTC). Without
  # an answer (database down, time zone unset) only the 25-hour freshness rule below applies.
  local_now=$(app_sql "SELECT to_char(local_now(), 'YYYY-MM-DD HH24MI')") || local_now=""
  today=${local_now% *}
  hhmm=${local_now#* }
  if [ -n "$local_now" ] && [ "$hhmm" -ge "$at" ] && [ "$(cat "$dir/.last-day" 2>/dev/null)" != "$today" ]; then
    backup_once && printf '%s' "$today" > "$dir/.last-day"
  elif ! fresh; then
    backup_once || true
    sleep 600 & wait $!
  fi
done
