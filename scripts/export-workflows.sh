#!/bin/sh
# Export every workflow from the running n8n instance into workflows/<layer>/<name>.json.
# Credentials are never exported. Volatile fields are stripped (see normalize_workflow.py).
# Usage: scripts/export-workflows.sh [--test] [--dest DIR]
#   --test     export from the test stack (project ytauto-test) instead of production
#   --dest DIR write to DIR instead of workflows/ (used by the round-trip test)
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
dest="$repo_root/workflows"
while [ $# -gt 0 ]; do
  case "$1" in
    --test) YTAUTO_STACK=test; export YTAUTO_STACK ;;
    --dest) dest="$2"; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
. "$repo_root/scripts/compose.sh"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
$COMPOSE exec -T n8n sh -c 'rm -rf /tmp/wf-export && mkdir -p /tmp/wf-export && n8n export:workflow --all --separate --output=/tmp/wf-export/ >/dev/null 2>&1 || true'
cid=$($COMPOSE ps -q n8n)
docker cp -q "$cid:/tmp/wf-export/." "$tmp/"
python3 "$repo_root/scripts/normalize_workflow.py" "$tmp" "$dest"
