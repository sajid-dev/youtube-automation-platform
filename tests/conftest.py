"""Shared helpers for host-side tests.

Tests that need running containers use the *test* stack (project `ytauto-test`, port 5679, env file
`.env.test`), started by scripts/run-tests.sh. They are skipped when that stack is not running, so
`pytest tests/lint` works on its own.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEST_ENV_FILE = ROOT / ".env.test"
TEST_COMPOSE = [
    "docker", "compose", "-p", "ytauto-test", "--env-file", str(TEST_ENV_FILE),
    "-f", str(ROOT / "docker-compose.yml"), "-f", str(ROOT / "docker-compose.test.yml"),
]
LONG_RUNNING = ("postgres", "renderer", "n8n", "web", "backup")


def read_env(path: Path) -> dict[str, str]:
    env = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def run(cmd: list[str], check: bool = True, timeout: int = 300, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=True, text=True, timeout=timeout, **kw)


class Stack:
    """Thin wrapper around `docker compose` for the test stack."""

    def __init__(self) -> None:
        self.env = read_env(TEST_ENV_FILE)

    def compose(self, *args: str, check: bool = True, timeout: int = 300) -> subprocess.CompletedProcess:
        return run([*TEST_COMPOSE, *args], check=check, timeout=timeout)

    def health(self) -> dict[str, str]:
        out = self.compose("ps", "--all", "--format", "json").stdout.strip()
        rows = [json.loads(line) for line in out.splitlines() if line.strip()] if not out.startswith("[") else json.loads(out)
        return {r["Service"]: (r.get("Health") or r.get("State")) for r in rows}

    def wait_healthy(self, timeout: int = 600) -> float:
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            h = self.health()
            if all(h.get(s) == "healthy" for s in LONG_RUNNING):
                return time.monotonic() - start
            time.sleep(3)
        raise AssertionError(f"stack not healthy after {timeout}s: {self.health()}")

    def psql(self, user: str, password: str, db: str, sql: str, check: bool = True) -> subprocess.CompletedProcess:
        return self.compose("exec", "-T", "-e", f"PGPASSWORD={password}", "postgres",
                            "psql", "-h", "127.0.0.1", "-U", user, "-d", db, "-tAc", sql, check=check)

    def n8n_sql(self, sql: str) -> str:
        return self.psql(self.env["N8N_DB_USER"], self.env["N8N_DB_PASSWORD"], self.env["N8N_DB_NAME"], sql).stdout.strip()


@pytest.fixture(scope="session")
def stack() -> Stack:
    if not TEST_ENV_FILE.exists():
        pytest.skip("test stack not configured (.env.test missing); run scripts/run-tests.sh")
    st = Stack()
    if st.compose("ps", "-q", "n8n", check=False).stdout.strip() == "":
        pytest.skip("test stack not running; run scripts/run-tests.sh")
    return st


def compliance_pass_sql(vid: int | str) -> str:
    """SQL recording a passing compliance check of the video's stored files (spec 028), without which it can be
    neither approved nor uploaded. For fixtures that put a video in review without running the stages."""
    return f"""
WITH r AS (INSERT INTO stage_runs (video_id, stage, attempt, status) VALUES ({vid}, 'compliance', 1, 'succeeded') RETURNING id)
INSERT INTO compliance_checks (video_id, channel_id, stage_run_id, verdict, round, findings, video_sha256, metadata_sha256,
                               thumbnail_sha256s, prompt_version, model)
SELECT v.id, v.channel_id, r.id, 'pass', 1, '[]', h.video_sha256, h.metadata_sha256, compliance_thumbnails(v.id), '1', 'mock'
  FROM r, videos v, video_review_hashes(v.id) h WHERE v.id = {vid};
"""
