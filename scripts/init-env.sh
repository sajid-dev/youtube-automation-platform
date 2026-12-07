#!/bin/sh
# Create an environment file from .env.example with freshly generated secrets, or add the variables
# a newer .env.example introduced to an existing file.
# Usage: scripts/init-env.sh [--test]
#   default    writes .env       (production stack)
#   --test     writes .env.test  (throwaway test stack)
# The time zone is not set here: it is the `timezone` setting on the web Settings page, the one time zone
# (2026-12-06); the containers run in UTC. --timezone is accepted for older instructions and ignored.
# An existing file is never rewritten: variables it already has keep their values, missing ones are
# appended (with generated secrets). Provider API keys are NOT set here; they go into n8n credentials.
# WEB_OPERATOR_PASSWORD_HASH is left empty: set it with scripts/set-web-password.sh.
# Prints variable names only, never values.
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
target="$repo_root/.env"
while [ $# -gt 0 ]; do
  case "$1" in
    --test) target="$repo_root/.env.test" ;;
    --timezone) echo "init-env: --timezone is ignored; set the time zone on the web Settings page (General)" >&2; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
umask 077

# Fill the template: CHANGE_ME -> random value; a few keys get a specific length or stay empty.
render() {
  awk '
    function rnd(n,   cmd, v) { cmd = "openssl rand -hex " n; cmd | getline v; close(cmd); return v }
    /^WEB_OPERATOR_PASSWORD_HASH=/ { print "WEB_OPERATOR_PASSWORD_HASH="; next }
    /^(N8N_ENCRYPTION_KEY|WEB_N8N_API_KEY|WEB_SESSION_SECRET)=/ { split($0, kv, "="); print kv[1] "=" rnd(32); next }
    /=CHANGE_ME$/ { sub(/CHANGE_ME$/, rnd(24)) }
    { print }' "$repo_root/.env.example"
}

if [ ! -e "$target" ]; then
  render > "$target"
  echo "init-env: wrote $target"
  case "$target" in
    */.env) echo "init-env: copy N8N_ENCRYPTION_KEY from .env into your password manager now." ;;
  esac
  exit 0
fi

existing=$(sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' "$target")
added=""
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
render | while IFS= read -r line; do
  case "$line" in \#*|"") continue ;; esac
  key=${line%%=*}
  printf '%s\n' "$existing" | grep -qx "$key" || printf '%s\n' "$line"
done > "$tmp"
if [ -s "$tmp" ]; then
  { printf '\n# Added by scripts/init-env.sh on %s (see .env.example for what each one does)\n' "$(date +%Y-%m-%d)"
    cat "$tmp"; } >> "$target"
  added=$(cut -d= -f1 "$tmp" | tr '\n' ' ')
  echo "init-env: added to $target: $added"
else
  echo "init-env: $target already has every variable; nothing changed" >&2
fi
