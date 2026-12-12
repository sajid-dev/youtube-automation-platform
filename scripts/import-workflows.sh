#!/bin/sh
# Import workflow JSON from the repository into the running n8n instance, keeping stable IDs.
# Templates (workflows/templates/) are never imported; test workflows only with --with-tests.
# Usage: scripts/import-workflows.sh [--test] [--with-tests] [--src DIR]
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
src="$repo_root/workflows"
with_tests=0
while [ $# -gt 0 ]; do
  case "$1" in
    --test) YTAUTO_STACK=test; export YTAUTO_STACK ;;
    --with-tests) with_tests=1 ;;
    --src) src="$2"; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
. "$repo_root/scripts/compose.sh"

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
count=0
for f in $(find "$src" -name '*.json' -not -path '*/templates/*' | sort); do
  case "$f" in */test/*) [ "$with_tests" -eq 1 ] || continue ;; esac
  cp "$f" "$stage/$(basename "$f")"
  count=$((count + 1))
done
if [ "$count" -eq 0 ]; then echo "import-workflows: nothing to import"; exit 0; fi

cid=$($COMPOSE ps -q n8n)
$COMPOSE exec -T n8n sh -c 'rm -rf /tmp/wf-import && mkdir -p /tmp/wf-import'
docker cp -q "$stage/." "$cid:/tmp/wf-import/"
$COMPOSE exec -T n8n n8n import:workflow --separate --input=/tmp/wf-import/ 2>&1 | grep -v '^\[license SDK\]' || true
# n8n 3.x runs a sub-workflow (Execute Workflow) only when it is published, and refuses to publish a workflow
# whose sub-workflows are not published yet. Workflows are published in dependency order: level 0 calls no
# imported workflow, level 1 calls only level 0, and so on (from the Execute Workflow nodes' workflow IDs).
# Each `n8n publish:workflow` starts a whole n8n process (about 7 s and 300 MiB, measured 2026-12-03), so
# within a level a few run at once: as many as fit in the n8n container's free memory with 512 MiB to
# spare, at most 3 (8 at once exhausted the 2 GiB limit; 3 peaked at 1.4 GiB). Where the container's
# memory cannot be read, one at a time. Failures are retried while each pass publishes at least one more
# (covers references the level computation cannot see).
levels=$($COMPOSE exec -T n8n node -e '
  const fs = require("fs"), dir = "/tmp/wf-import/";
  const wfs = fs.readdirSync(dir).map((f) => JSON.parse(fs.readFileSync(dir + f, "utf8")));
  const ids = new Set(wfs.map((w) => w.id));
  const deps = new Map(wfs.map((w) => [w.id, (w.nodes || [])
    .filter((n) => n.type === "n8n-nodes-base.executeWorkflow")
    .map((n) => { const v = n.parameters && n.parameters.workflowId; return v && typeof v === "object" ? v.value : v; })
    .filter((v) => typeof v === "string" && ids.has(v) && v !== w.id)]));
  const level = new Map();
  const lv = (id) => {
    if (level.has(id)) return level.get(id);
    level.set(id, 0); // a cycle ends here; the retry passes sort it out
    const l = Math.max(-1, ...deps.get(id).map(lv)) + 1;
    level.set(id, l);
    return l;
  };
  wfs.forEach((w) => lv(w.id));
  [...level].sort((a, b) => a[1] - b[1] || (a[0] < b[0] ? -1 : 1)).forEach(([id, l]) => console.log(l + " " + id));')

publish_slots() {
  mem=$($COMPOSE exec -T n8n sh -c 'echo "$(cat /sys/fs/cgroup/memory.max) $(cat /sys/fs/cgroup/memory.current)"' 2>/dev/null || true)
  set -- $mem
  case "${1:-}${2:-}" in ''|*[!0-9]*) echo 1; return ;; esac
  slots=$(( ($1 - $2 - 536870912) / 314572800 ))
  [ "$slots" -gt 3 ] && slots=3
  [ "$slots" -lt 1 ] && slots=1
  echo "$slots"
}

# Publishes the IDs given, a few at a time; prints the ones that failed. Output goes to $stage/pub-<id>.
publish_ids() {
  failed_ids=""
  todo="$*"
  while [ -n "$(echo $todo)" ]; do
    slots=$(publish_slots)
    batch=""
    rest=""
    for id in $todo; do
      if [ "$slots" -gt 0 ]; then batch="$batch $id"; slots=$((slots - 1)); else rest="$rest $id"; fi
    done
    pids=""
    for id in $batch; do
      ( $COMPOSE exec -T n8n n8n publish:workflow --id="$id" > "$stage/pub-$id" 2>&1 || echo "exit status $?" >> "$stage/pub-$id" ) &
      pids="$pids $!"
    done
    for pid in $pids; do wait "$pid" || true; done
    for id in $batch; do
      if grep -qi "cannot publish\|failed\|exit status" "$stage/pub-$id"; then failed_ids="$failed_ids $id"
      else echo "$id" >> "$stage/published"; fi
    done
    # To stderr: stdout carries the failed IDs. The count is a file because this function runs in a subshell.
    echo "import-workflows: published $(grep -c . "$stage/published" 2>/dev/null || true) of $count" >&2
    todo=$rest
  done
  echo $failed_ids
}

echo "import-workflows: publishing $count workflow(s); this takes a few minutes, do not interrupt it"
: > "$stage/published"
failed=""
for l in $(printf '%s\n' "$levels" | cut -d' ' -f1 | sort -un); do
  failed="$failed $(publish_ids $(printf '%s\n' "$levels" | awk -v l="$l" '$1 == l { print $2 }'))"
done
failed=$(echo $failed)
while [ -n "$failed" ]; do
  again=$(publish_ids $failed)
  [ "$again" = "$failed" ] && break
  failed=$again
done
errors=""
for id in $failed; do errors="$errors
$(grep -i "cannot\|fail\|exit status" "$stage/pub-$id" | head -3)"; done
$COMPOSE exec -T n8n rm -rf /tmp/wf-import
if [ -n "$failed" ]; then
  printf '%s\n' "$errors" | sed '/^$/d' >&2
  echo "import-workflows: imported $count, but could not publish: $failed (run scripts/setup-credentials.sh?)" >&2
  exit 1
fi
echo "import-workflows: $count workflow(s) imported and published"
