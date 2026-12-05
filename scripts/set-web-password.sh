#!/bin/sh
# Set the Operator password of the web application. Reads it twice without echo, hashes it inside
# the web image (scrypt, web/src/server/password.ts), and writes only the hash to the env file as
# WEB_OPERATOR_PASSWORD_HASH. Recreates the running web container so the new hash takes effect.
# The password is never written to disk, passed on a command line, or printed.
# Usage: scripts/set-web-password.sh          interactive, production stack (.env)
#        scripts/set-web-password.sh --test   test stack: uses WEB_TEST_PASSWORD from .env.test
#                                             (generated on first use) so tests can sign in
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
[ "${1:-}" = "--test" ] && { YTAUTO_STACK=test; export YTAUTO_STACK; }
. "$repo_root/scripts/compose.sh"
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then env_file="$repo_root/.env.test"; else env_file="$repo_root/.env"; fi
[ -f "$env_file" ] || { echo "set-web-password: $env_file missing; run scripts/init-env.sh first" >&2; exit 1; }
umask 077

if [ "${YTAUTO_STACK:-prod}" = "test" ]; then
  grep -q '^WEB_TEST_PASSWORD=' "$env_file" || printf 'WEB_TEST_PASSWORD=%s\n' "$(openssl rand -hex 16)" >> "$env_file"
  password=$(sed -n 's/^WEB_TEST_PASSWORD=//p' "$env_file" | tail -n 1)
else
  [ -t 0 ] || { echo "set-web-password: run this in a terminal" >&2; exit 1; }
  trap 'stty echo 2>/dev/null || true' EXIT INT TERM
  printf 'New Operator password (at least 12 characters): ' >&2
  stty -echo; IFS= read -r password; stty echo; printf '\n' >&2
  printf 'Repeat it: ' >&2
  stty -echo; IFS= read -r again; stty echo; printf '\n' >&2
  [ "$password" = "$again" ] || { echo "set-web-password: the two entries differ; nothing changed" >&2; exit 1; }
  unset again
fi
[ "${#password}" -ge 12 ] || { echo "set-web-password: at least 12 characters; nothing changed" >&2; exit 1; }

hash=$(printf '%s\n' "$password" | $COMPOSE run --rm --no-deps -T --entrypoint node web scripts/hash-password.ts) ||
  { echo "set-web-password: hashing failed; nothing changed" >&2; exit 1; }
unset password
case "$hash" in scrypt:*) ;; *) echo "set-web-password: unexpected hash output; nothing changed" >&2; exit 1 ;; esac

tmp=$(mktemp "$env_file.XXXXXX")
awk -v h="$hash" '
  /^WEB_OPERATOR_PASSWORD_HASH=/ { print "WEB_OPERATOR_PASSWORD_HASH=" h; done = 1; next }
  { print }
  END { if (!done) print "WEB_OPERATOR_PASSWORD_HASH=" h }' "$env_file" > "$tmp"
mv "$tmp" "$env_file"
echo "set-web-password: WEB_OPERATOR_PASSWORD_HASH updated in $env_file"

if [ -n "$($COMPOSE ps -q web 2>/dev/null)" ]; then
  $COMPOSE up -d --no-deps web >/dev/null
  echo "set-web-password: web container recreated with the new hash"
fi
