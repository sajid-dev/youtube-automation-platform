#!/bin/sh
# Single entry point for every automated check (constitution XI). Runs, in order:
#   1. workflow lint            scripts/check_workflows.py workflows/
#   2. secret scan              gitleaks over tracked and new (non-ignored) files
#   3. static tests             pytest tests/lint (lint rules, Compose config, .env.example)
#   4. image tests              docker build --target test renderer/ and web/ (web: lint, typecheck, Vitest)
#   5. test stack               docker compose -p ytauto-test ... up (mock providers, n8n on 5679, web on
#                               3001), test Operator password (scripts/set-web-password.sh --test), the
#                               web role (scripts/setup-web-role.sh --test), test seeds, n8n credentials
#                               (scripts/setup-credentials.sh --test) and every workflow, test workflows
#                               included (scripts/import-workflows.sh --test --with-tests)
#   6. stack tests              pytest tests/smoke tests/db tests/e2e tests/web against the test stack
# The test stack is removed afterwards (volumes included) unless KEEP_TEST_STACK=1.
# Usage: scripts/run-tests.sh [--no-stack]
set -eu
repo_root=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo_root"
no_stack=0
[ "${1:-}" = "--no-stack" ] && no_stack=1

# Timing: every step and every part of step 5 prints its duration, so slow parts are visible.
run_start=$(date +%s)
mark_at=$run_start
mark() { now=$(date +%s); printf '    [%ss] %s\n' "$((now - mark_at))" "$*"; mark_at=$now; }
step_name=""
step() {
  now=$(date +%s)
  [ -n "$step_name" ] && printf '    step took %ss (total %ss)\n' "$((now - step_at))" "$((now - run_start))"
  step_name=$*; step_at=$now; mark_at=$now
  printf '\n==> %s\n' "$*"
}
fail() { printf '\nFAILED: %s\n' "$*" >&2; exit 1; }

# --- Python environment for host-side tests ---
if [ ! -x .venv/bin/python ]; then
  step "creating .venv"
  if command -v uv >/dev/null 2>&1; then uv venv -q .venv; else python3 -m venv .venv; fi
fi
if command -v uv >/dev/null 2>&1; then
  uv pip install -q -p .venv -r tests/requirements.txt
else
  .venv/bin/python -m pip install -q -r tests/requirements.txt
fi
PY=.venv/bin/python

mark "python environment"
step "1/6 workflow lint"
$PY scripts/check_workflows.py workflows || fail "workflow lint"

step "2/6 secret scan (gitleaks)"
command -v gitleaks >/dev/null 2>&1 || fail "gitleaks not installed (brew install gitleaks)"
scan_dir=$(mktemp -d)
trap 'rm -rf "$scan_dir"' EXIT
git ls-files -z --cached --others --exclude-standard | (cd "$repo_root" && xargs -0 tar -cf - 2>/dev/null) | tar -xf - -C "$scan_dir"
# Paths are relative to the scan dir, so the repository allowlist in .gitleaks.toml applies.
(cd "$scan_dir" && gitleaks dir --config "$repo_root/.gitleaks.toml" --redact --no-banner .) || fail "secrets found"

step "3/6 static tests"
$PY -m pytest -q tests/lint || fail "static tests"

step "4/6 image tests"
docker build -q --target test renderer >/dev/null || fail "renderer tests (rerun: docker build --target test renderer)"
mark "renderer tests passed"
docker build -q --target test web >/dev/null || fail "web tests (rerun: docker build --target test web)"
mark "web tests passed (lint, typecheck, unit tests)"

[ "$no_stack" -eq 1 ] && { step "skipping test stack (--no-stack)"; exit 0; }

step "5/6 test stack up"
scripts/init-env.sh --test >/dev/null
YTAUTO_STACK=test
export YTAUTO_STACK
. scripts/compose.sh
cleanup_stack() {
  rm -rf "$scan_dir"
  if [ "${KEEP_TEST_STACK:-0}" != "1" ]; then
    step "removing test stack"
    $COMPOSE down -v --remove-orphans >/dev/null 2>&1 || true
    mark "test stack removed"
  fi
}
trap cleanup_stack EXIT
$COMPOSE build -q web || fail "web image build"
mark "web image build"
scripts/set-web-password.sh --test >/dev/null || fail "test Operator password"
mark "test Operator password"
$COMPOSE up -d --build --wait --wait-timeout 300 || { $COMPOSE logs --tail 50; fail "test stack did not become healthy"; }
mark "stack up and healthy"
# New volumes get the role from db/init; a kept volume (KEEP_TEST_STACK=1) may predate it.
scripts/setup-web-role.sh --test >/dev/null || fail "web database role"
mark "web database role"

# Test seeds (mock providers, mock Drive/YouTube/notify) after migrations
set -a; . ./.env.test; set +a
for seed in db/seeds/test/*.sql; do
  [ -f "$seed" ] || continue
  $COMPOSE exec -T -e PGPASSWORD="$YTAUTO_DB_PASSWORD" postgres \
    psql -v ON_ERROR_STOP=1 -q -h 127.0.0.1 -U "$YTAUTO_DB_USER" -d "$YTAUTO_DB_NAME" < "$seed" || fail "seed $seed"
done

mark "test seeds"
scripts/setup-credentials.sh --test || fail "n8n credentials"
mark "n8n credentials"
scripts/import-workflows.sh --test --with-tests || fail "workflow import"
mark "workflow import and publish"

step "6/6 stack tests"
$PY -m pytest -q --durations=25 tests/smoke tests/db tests/e2e tests/web || fail "stack tests"

step "all checks passed"
