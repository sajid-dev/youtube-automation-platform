"""Smoke tests against the running test stack (spec US1 scenarios 1–2, SC-006, constitution X).

Run through scripts/run-tests.sh, which starts the test stack first.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.request
from pathlib import Path

import pytest

from tests.conftest import LONG_RUNNING, ROOT, run

FIXTURE = ROOT / "tests" / "lint" / "fixtures" / "valid_stage.json"
FIXTURE_ID = "LintFixtureStage01"


def test_long_running_services_are_healthy(stack):
    health = stack.health()
    for name in LONG_RUNNING:
        assert health.get(name) == "healthy", health


def test_migrations_applied_and_rerun_is_noop(stack):
    env = stack.env
    count = stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
                       "select count(*) from schema_migrations").stdout.strip()
    assert int(count) >= 1
    for _ in range(2):
        result = stack.compose("run", "--rm", "migrate", check=False)
        assert result.returncode == 0, result.stderr
    again = stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
                       "select count(*) from schema_migrations").stdout.strip()
    assert again == count


def test_pg_trgm_available(stack):
    env = stack.env
    out = stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
                     "select similarity('maillard reaction', 'the maillard reaction') > 0.5").stdout.strip()
    assert out == "t"


def test_database_roles_are_isolated(stack):
    env = stack.env
    cross = [
        (env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["N8N_DB_NAME"]),
        (env["N8N_DB_USER"], env["N8N_DB_PASSWORD"], env["YTAUTO_DB_NAME"]),
    ]
    for user, password, db in cross:
        result = stack.psql(user, password, db, "select 1", check=False)
        assert result.returncode != 0 and "CONNECT" in result.stderr, (user, db)
    superuser = stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
                           "select rolsuper from pg_roles where rolname = current_user").stdout.strip()
    assert superuser == "f"


@pytest.mark.parametrize("service", ["renderer", "postgres"])
def test_internal_services_cannot_reach_the_internet(stack, service):
    probe = {
        "renderer": ["python", "-c", "import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)"],
        "postgres": ["sh", "-c", "wget -q -T 5 -O /dev/null https://example.com"],
    }[service]
    result = stack.compose("exec", "-T", service, *probe, check=False, timeout=60)
    assert result.returncode != 0


def test_renderer_health_endpoint(stack):
    out = stack.compose("exec", "-T", "renderer", "python", "-c",
                        "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/health').read().decode())").stdout
    body = json.loads(out)
    assert body["status"] == "ok" and body["ffmpeg_version"].startswith("ffmpeg version") and body["work_writable"]


def test_n8n_health_on_localhost_only(stack):
    with urllib.request.urlopen("http://127.0.0.1:5679/healthz", timeout=5) as resp:
        assert json.load(resp) == {"status": "ok"}


def test_web_health_on_localhost_only(stack):
    with urllib.request.urlopen("http://127.0.0.1:3001/api/health", timeout=5) as resp:
        assert json.load(resp) == {"ok": True}
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["Referrer-Policy"] == "no-referrer"
        assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]
        assert "X-Powered-By" not in resp.headers


def test_web_runs_as_non_root_with_read_only_work(stack):
    assert stack.compose("exec", "-T", "web", "id", "-u").stdout.strip() != "0"
    result = stack.compose("exec", "-T", "web", "sh", "-c", "touch /work/_web_probe", check=False)
    assert result.returncode != 0 and "Read-only file system" in result.stderr


def test_web_uses_the_read_only_role_and_holds_no_n8n_or_owner_secret(stack):
    env = dict(line.split("=", 1) for line in stack.compose("exec", "-T", "web", "printenv").stdout.splitlines() if "=" in line)
    assert env["DATABASE_URL"].startswith(f"postgres://{stack.env['WEB_DB_USER']}:")
    for secret in ("N8N_ENCRYPTION_KEY", "YTAUTO_DB_PASSWORD", "N8N_DB_PASSWORD", "POSTGRES_SUPERUSER_PASSWORD"):
        assert stack.env[secret] not in "\n".join(env.values()), secret
    assert not [k for k in env if k.startswith("NEXT_PUBLIC_")]


def test_n8n_hardening_is_active(stack):
    env_out = stack.compose("exec", "-T", "n8n", "printenv", "NODES_EXCLUDE", "N8N_BLOCK_ENV_ACCESS_IN_NODE").stdout
    assert "executeCommand" in env_out and "true" in env_out


def test_n8n_and_renderer_share_writable_work_volume(stack):
    stack.compose("exec", "-T", "n8n", "sh", "-c", "mkdir -p /work/_smoke && echo hi > /work/_smoke/n8n.txt")
    out = stack.compose("exec", "-T", "renderer", "sh", "-c",
                        "cat /work/_smoke/n8n.txt && echo ok > /work/_smoke/renderer.txt && rm -rf /work/_smoke && echo done").stdout
    assert "hi" in out and "done" in out


def _delete_fixture_workflow(stack):
    # import-workflows.sh publishes what it imports; n8n's published-version row restricts deletes.
    stack.n8n_sql(f"delete from workflow_published_version where \"workflowId\" = '{FIXTURE_ID}'; "
                  f"delete from workflow_entity where id = '{FIXTURE_ID}'")


def test_workflow_export_import_round_trip_and_persistence(stack, tmp_path):
    """T010: export -> import into an empty instance -> export yields no diff; workflows survive a restart."""
    env_test = {"YTAUTO_STACK": "test"}
    src = tmp_path / "src" / "stage"
    src.mkdir(parents=True)
    shutil.copy(FIXTURE, src / FIXTURE.name)
    _delete_fixture_workflow(stack)
    try:
        run([str(ROOT / "scripts/import-workflows.sh"), "--test", "--src", str(tmp_path / "src")], env={**_env(), **env_test})
        first = tmp_path / "first"
        run([str(ROOT / "scripts/export-workflows.sh"), "--test", "--dest", str(first)], env={**_env(), **env_test})
        exported = first / "stage" / "stage-lint-fixture.json"
        assert exported.exists()
        assert json.loads(exported.read_text())["description"].startswith("Lint fixture")

        _delete_fixture_workflow(stack)  # empty instance
        run([str(ROOT / "scripts/import-workflows.sh"), "--test", "--src", str(first)], env={**_env(), **env_test})
        second = tmp_path / "second"
        run([str(ROOT / "scripts/export-workflows.sh"), "--test", "--dest", str(second)], env={**_env(), **env_test})
        assert (second / "stage" / "stage-lint-fixture.json").read_text() == exported.read_text()

        # Exported workflow passes the repository lint
        lint = run(["python3", str(ROOT / "scripts/check_workflows.py"), str(exported)], check=False)
        assert lint.returncode == 0, lint.stdout

        # Persistence across an n8n restart
        stack.compose("restart", "n8n")
        stack.wait_healthy(timeout=300)
        listed = stack.compose("exec", "-T", "n8n", "n8n", "list:workflow").stdout
        assert FIXTURE_ID in listed
    finally:
        _delete_fixture_workflow(stack)


def test_full_restart_returns_to_healthy_within_ten_minutes(stack):
    """SC-006: after a restart every service is healthy again within 10 minutes, data intact."""
    env = stack.env
    stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
               "create table if not exists smoke_marker (id int primary key); insert into smoke_marker values (1) on conflict do nothing")
    try:
        stack.compose("restart", timeout=600)
        elapsed = stack.wait_healthy(timeout=600)
        assert elapsed < 600
        kept = stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
                          "select count(*) from smoke_marker").stdout.strip()
        assert kept == "1"
    finally:
        stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
                   "drop table if exists smoke_marker")


def _env() -> dict:
    import os
    return dict(os.environ)
