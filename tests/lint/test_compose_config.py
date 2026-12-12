"""Static checks of the Compose configuration (no containers needed).

Covers constitution X / spec FR-1501–FR-1507: pinned images, health checks, restart policy,
capped log rotation, resource limits, only n8n and web published and only on 127.0.0.1, internal network,
and .env.example listing every variable the Compose files use.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LONG_RUNNING = ("postgres", "renderer", "n8n", "web", "backup")


def config(*files: str, project: str = "ytauto") -> dict:
    cmd = ["docker", "compose", "-p", project, "--env-file", str(ROOT / ".env.example")]
    for f in files:
        cmd += ["-f", str(ROOT / f)]
    out = subprocess.run([*cmd, "config", "--format", "json"], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


@pytest.fixture(scope="module")
def prod() -> dict:
    return config("docker-compose.yml")


@pytest.fixture(scope="module")
def test_stack() -> dict:
    return config("docker-compose.yml", "docker-compose.test.yml", project="ytauto-test")


def test_images_are_pinned(prod):
    for name, svc in prod["services"].items():
        image = svc.get("image", "")
        assert ":" in image and not image.endswith(":latest"), f"{name}: image {image!r} not pinned"


def test_long_running_services_have_healthcheck_restart_and_limits(prod):
    for name in LONG_RUNNING:
        svc = prod["services"][name]
        assert svc.get("healthcheck", {}).get("test"), f"{name}: no health check"
        assert svc.get("restart") == "unless-stopped", f"{name}: restart policy"
        assert svc.get("deploy", {}).get("resources", {}).get("limits", {}).get("memory"), f"{name}: no memory limit"
    assert prod["services"]["renderer"]["deploy"]["resources"]["limits"]["cpus"]


def test_every_service_uses_capped_log_rotation(prod):
    for name, svc in prod["services"].items():
        log = svc.get("logging", {})
        assert log.get("driver") == "json-file", name
        assert log.get("options", {}).get("max-size") == "10m", name
        assert log.get("options", {}).get("max-file") == "5", name


def test_only_n8n_and_web_are_published_and_only_on_localhost(prod, test_stack):
    for cfg, ports in ((prod, {"n8n": "5678", "web": "3000"}), (test_stack, {"n8n": "5679", "web": "3001"})):
        published = {n: s.get("ports") for n, s in cfg["services"].items() if s.get("ports")}
        assert sorted(published) == ["n8n", "web"]
        for name, port in ports.items():
            assert [(p["host_ip"], str(p["published"])) for p in published[name]] == [("127.0.0.1", port)], name


def test_internal_services_have_no_internet_network(prod):
    assert prod["networks"]["backend"].get("internal") is True
    for name in ("postgres", "renderer", "migrate", "backup"):
        assert list(prod["services"][name]["networks"]) == ["backend"], name
    assert set(prod["services"]["n8n"]["networks"]) == {"backend", "egress"}
    assert set(prod["services"]["web"]["networks"]) == {"backend", "egress"}


def test_web_service_is_interface_only(prod, test_stack):
    """Constitution XII: read-only database role, read-only /work, no secret exposed to the browser."""
    web = prod["services"]["web"]
    env = web["environment"]
    assert env["DATABASE_URL"].startswith("postgres://ytauto_web:"), "web must use the read-only role"
    assert env["N8N_INTERNAL_URL"] == "http://n8n:5678"
    assert env["NEXT_TELEMETRY_DISABLED"] == "1"
    assert not [k for k in env if k.startswith("NEXT_PUBLIC_")]
    # /work for previews and the runbooks for the Setup page (FR-1717), both read only
    assert [(v["target"], v.get("read_only")) for v in web["volumes"]] == [("/work", True), ("/docs/runbooks", True)]
    assert env["DOCS_DIR"] == "/docs/runbooks"
    deps = web["depends_on"]
    assert deps["postgres"]["condition"] == "service_healthy"
    assert deps["migrate"]["condition"] == "service_completed_successfully"
    assert deps["n8n"]["condition"] == "service_healthy"
    assert test_stack["services"]["web"]["environment"]["N8N_EDITOR_URL"] == "http://localhost:5679"
    pg_env = prod["services"]["postgres"]["environment"]
    assert pg_env["WEB_DB_USER"] == "ytauto_web" and "WEB_DB_PASSWORD" in pg_env


def test_every_container_and_the_database_run_in_utc(prod, test_stack):
    """T149 (FR-1718): settings.timezone is the only local time zone; containers, n8n and Postgres run in UTC."""
    for stack in (prod, test_stack):
        for name, svc in stack["services"].items():
            env = svc.get("environment") or {}
            assert env.get("TZ", "UTC") == "UTC", name
        assert stack["services"]["n8n"]["environment"]["GENERIC_TIMEZONE"] == "UTC"
        cmd = stack["services"]["postgres"]["command"]
        assert "timezone=UTC" in cmd and "log_timezone=UTC" in cmd


def test_init_env_generates_every_web_secret(tmp_path):
    """T115: a new env file gets every web secret; WEB_OPERATOR_PASSWORD_HASH stays empty."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "init-env.sh").write_text((ROOT / "scripts" / "init-env.sh").read_text())
    (tmp_path / ".env.example").write_text((ROOT / ".env.example").read_text())
    subprocess.run(["sh", "scripts/init-env.sh", "--test"], cwd=tmp_path, check=True, capture_output=True)
    env = dict(l.split("=", 1) for l in (tmp_path / ".env.test").read_text().splitlines() if "=" in l and not l.startswith("#"))
    assert env["WEB_DB_USER"] == "ytauto_web"
    assert re.fullmatch(r"[0-9a-f]{48}", env["WEB_DB_PASSWORD"])
    assert re.fullmatch(r"[0-9a-f]{64}", env["WEB_N8N_API_KEY"])
    assert re.fullmatch(r"[0-9a-f]{64}", env["WEB_SESSION_SECRET"])
    assert env["WEB_OPERATOR_PASSWORD_HASH"] == ""
    assert env["WEB_OPERATOR_USERNAME"] == "operator"
    assert not [k for k, v in env.items() if "CHANGE_ME" in v]


def test_init_env_adds_missing_variables_without_touching_existing_ones(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "init-env.sh").write_text((ROOT / "scripts" / "init-env.sh").read_text())
    (tmp_path / ".env.example").write_text((ROOT / ".env.example").read_text())
    (tmp_path / ".env.test").write_text("TZ=UTC\nN8N_DB_PASSWORD=keepme\nWEB_SESSION_SECRET=existing\n")
    out = subprocess.run(["sh", "scripts/init-env.sh", "--test"], cwd=tmp_path, check=True, capture_output=True, text=True)
    text = (tmp_path / ".env.test").read_text()
    assert text.count("N8N_DB_PASSWORD=") == 1 and "N8N_DB_PASSWORD=keepme" in text
    assert text.count("WEB_SESSION_SECRET=") == 1 and "WEB_SESSION_SECRET=existing" in text
    assert "WEB_N8N_API_KEY=" in text and "WEB_DB_PASSWORD=" in text
    assert "keepme" not in out.stdout + out.stderr  # names only, never values
    again = subprocess.run(["sh", "scripts/init-env.sh", "--test"], cwd=tmp_path, check=True, capture_output=True, text=True)
    assert (tmp_path / ".env.test").read_text() == text and "nothing changed" in again.stderr


def test_only_the_test_stack_may_use_stub_rendering(prod, test_stack):
    assert "RENDER_STUB" not in prod["services"]["renderer"]["environment"]
    assert test_stack["services"]["renderer"]["environment"]["RENDER_STUB"] in ("0", "1")


def test_state_lives_in_named_volumes(prod):
    assert {"pgdata", "n8n_data", "work"} <= set(prod["volumes"])


def test_n8n_hardening_flags(prod):
    env = prod["services"]["n8n"]["environment"]
    assert env["N8N_BLOCK_ENV_ACCESS_IN_NODE"] == "true"
    excluded = json.loads(env["NODES_EXCLUDE"])
    assert {"n8n-nodes-base.executeCommand", "n8n-nodes-base.ssh"} <= set(excluded)
    assert env["EXECUTIONS_DATA_PRUNE"] == "true"
    assert env["DB_TYPE"] == "postgresdb"


def test_env_example_lists_every_compose_variable():
    used = set()
    for f in ("docker-compose.yml", "docker-compose.test.yml"):
        used |= set(re.findall(r"\$\{([A-Z0-9_]+)", (ROOT / f).read_text()))
    example = {line.split("=", 1)[0] for line in (ROOT / ".env.example").read_text().splitlines()
               if line and not line.startswith("#") and "=" in line}
    assert used - example == set(), f"missing from .env.example: {sorted(used - example)}"


def test_env_example_has_no_real_values():
    for line in (ROOT / ".env.example").read_text().splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if re.search(r"PASSWORD|KEY|SECRET|TOKEN", key):
                assert value == "CHANGE_ME", f"{key} must be a placeholder"
