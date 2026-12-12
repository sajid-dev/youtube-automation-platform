#!/bin/sh
# Store the fal.ai API key in the n8n credential fal-api, so there is no form to fill in wrongly. Asks for the
# key without showing it, checks it with fal.ai (an empty request: nothing is generated or billed), then writes
# the header "Authorization: Key <key>". The key is never printed, put on a command line or saved on this Mac.
# Usage: scripts/set-fal-key.sh
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
. "$repo_root/scripts/compose.sh"
. "$repo_root/scripts/lib-credentials.sh"

printf 'Paste the fal.ai API key (hidden): '
trap 'stty echo 2>/dev/null || true' EXIT
stty -echo 2>/dev/null || true
IFS= read -r key || key=""
stty echo 2>/dev/null || true
printf '\n'
# Spaces and line ends from copying, and a "Key " typed in front, are removed.
key=$(printf '%s' "$key" | tr -d '\r' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//; s/^[Kk]ey[[:space:]][[:space:]]*//')
case "$key" in
  '') echo "set-fal-key: no key entered; nothing changed" >&2; exit 1 ;;
  *[[:space:]]*) echo "set-fal-key: the key contains a space; copy it again. Nothing changed" >&2; exit 1 ;;
esac

# 422 (the prompt is missing) means fal.ai accepted the key; 401 or 403 means it did not.
code=$(printf 'Authorization: Key %s\n' "$key" |
  curl -s -m 30 -o /dev/null -w '%{http_code}' -H @- -H 'Content-Type: application/json' -d '{}' https://fal.run/fal-ai/nano-banana-pro || true)
[ "$code" = 422 ] || { echo "set-fal-key: fal.ai did not accept the key (HTTP ${code:-none}); nothing changed" >&2; exit 1; }

printf '%s\n%s\n' Authorization "Key $key" | import_credential FalApiCred000001 fal-api httpHeaderAuth name value
unset key
echo "set-fal-key: fal-api saved; retry the video in the web application"
