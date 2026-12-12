"""Operator scripts (scripts/*.sh) and the setup documentation stay consistent: every script parses, no
script deletes the production volumes, scripts/stack.sh runs the setup steps in the documented order, and
every credential the workflows reference is created by setup-credentials.sh and listed in the
installation guide."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = sorted((ROOT / "scripts").glob("*.sh"))
STACK = ROOT / "scripts" / "stack.sh"


def test_every_shell_script_parses():
    for script in SCRIPTS:
        out = subprocess.run(["sh", "-n", str(script)], capture_output=True, text=True)
        assert out.returncode == 0, (script.name, out.stderr)


def test_only_the_test_runner_and_the_reset_script_remove_volumes():
    # `down -v` deletes the database and n8n volumes. Only the test runner (test stack) and reset-stack.sh
    # (the Operator's explicit "start over", which asks first and dumps both databases) may do that.
    for script in SCRIPTS:
        for line in script.read_text().splitlines():
            if re.search(r"\bdown\b.*\s-v\b", line) and not line.lstrip().startswith("#"):
                assert script.name in ("run-tests.sh", "reset-stack.sh"), (script.name, line)


def test_reset_script_asks_and_dumps_before_deleting():
    body = (ROOT / "scripts" / "reset-stack.sh").read_text()
    code = "\n".join(l for l in body.splitlines() if not l.lstrip().startswith("#"))
    down, confirm, dump = code.find("down -v"), code.find('"delete everything"'), code.find("pg_dump")
    assert 0 <= confirm < dump < down, (confirm, dump, down)
    assert "-p $project" in code and "ytauto-test" not in code
    bad = subprocess.run(["sh", str(ROOT / "scripts" / "reset-stack.sh"), "--nonsense"],
                         capture_output=True, text=True)
    assert bad.returncode == 2 and "unknown option" in bad.stderr


def test_stack_script_usage_and_unknown_command():
    usage = subprocess.run(["sh", str(STACK)], capture_output=True, text=True)
    assert usage.returncode == 2
    for command in ("setup", "start", "stop", "status", "backup", "logs"):
        assert re.search(rf"^\s+{command}\b", usage.stdout, re.M), command
    bad = subprocess.run(["sh", str(STACK), "nonsense"], capture_output=True, text=True)
    assert bad.returncode == 1 and "unknown command" in bad.stderr


def test_stack_setup_runs_the_steps_in_order():
    body = STACK.read_text().split("cmd_setup() {", 1)[1].split("\n}\n", 1)[0]
    steps = ["scripts/init-env.sh", "$COMPOSE build", "scripts/set-web-password.sh", "backup_now",
             "scripts/export-workflows.sh", "scripts/setup-extensions.sh", "$COMPOSE up -d --wait",
             "scripts/setup-web-role.sh", "scripts/setup-credentials.sh", "scripts/import-workflows.sh"]
    positions = [body.find(s) for s in steps]
    assert all(p >= 0 for p in positions), dict(zip(steps, positions))
    assert positions == sorted(positions), dict(zip(steps, positions))
    assert not re.search(r"COMPOSE\s+down", body)


def referenced_credentials() -> dict[str, str]:
    found = {}
    for path in (ROOT / "workflows").rglob("*.json"):
        if "templates" in path.parts:  # per-channel adapters get their credential from new-channel-adapter.sh
            continue
        for node in json.loads(path.read_text()).get("nodes", []):
            for cred in (node.get("credentials") or {}).values():
                found[cred["id"]] = cred["name"]
    return found


def test_every_referenced_credential_is_created_and_documented():
    setup = (ROOT / "scripts" / "setup-credentials.sh").read_text()
    guide = (ROOT / "docs" / "runbooks" / "installation.md").read_text()
    creds = referenced_credentials()
    assert creds
    for cred_id, name in creds.items():
        assert re.search(rf"stage_credential {cred_id} {re.escape(name)} ", setup), (cred_id, name)
        assert f"| `{name}` |" in guide, name


def test_every_form_page_uses_the_form_theme():
    # n8n styles each form page from its own node; scripts/apply-form-theme.py copies workflows/ui/form-theme.css
    # into all of them, and --check fails when one was edited apart from the file.
    out = subprocess.run(["python3", str(ROOT / "scripts" / "apply-form-theme.py"), "--check"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout
