"""T103/T104: the backup service writes and prunes dumps of both databases, and scripts/restore.sh restores
them (verification into scratch databases; the stack's own databases are not touched). US1 scenario 3,
AC-1502."""

from __future__ import annotations

import subprocess
import time

from tests.conftest import ROOT, TEST_COMPOSE

BACKUP = ["exec", "-T", "backup"]


def dumps(stack, prefix: str) -> list[str]:
    out = stack.compose(*BACKUP, "sh", "-c", f"ls -1 /backups/{prefix}-*.dump 2>/dev/null | sort").stdout
    return out.split()


def take(stack) -> None:
    time.sleep(1)  # file names carry the second
    result = stack.compose(*BACKUP, "sh", "/usr/local/bin/backup-loop.sh", "--once", check=False, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr


def test_backups_cover_both_databases_and_keep_only_the_newest(stack):
    for _ in range(4):
        take(stack)
    for prefix in ("ytauto", "n8n"):
        assert len(dumps(stack, prefix)) == 3, prefix  # BACKUP_KEEP=3 in the test stack
    assert stack.health()["backup"] == "healthy"


def test_restore_brings_back_the_rows(stack, tmp_path):
    env = stack.env
    tables = ("channels", "videos", "approvals", "cost_entries")

    def live(table: str) -> str:
        return stack.psql(env["YTAUTO_DB_USER"], env["YTAUTO_DB_PASSWORD"], env["YTAUTO_DB_NAME"],
                          f"SELECT count(*) FROM {table}").stdout.strip()

    expected = {t: live(t) for t in tables}
    take(stack)
    files = []
    for prefix in ("ytauto", "n8n"):
        data = subprocess.run([*TEST_COMPOSE, *BACKUP, "cat", dumps(stack, prefix)[-1]], check=True,
                              capture_output=True, timeout=300).stdout
        path = tmp_path / f"{prefix}.dump"
        path.write_bytes(data)
        files.append(str(path))
    result = subprocess.run(["sh", str(ROOT / "scripts" / "restore.sh"), *files, "--verify", "--test"],
                            capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    restored = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line and not line.startswith("restore"))
    assert {t: restored[t] for t in tables} == expected
    assert int(restored["n8n_workflows"]) > 0 and int(restored["n8n_credentials"]) > 0


def test_restore_never_replaces_anything_without_being_told(stack, tmp_path):
    dump = tmp_path / "x.dump"
    dump.write_bytes(b"x")
    result = subprocess.run(["sh", str(ROOT / "scripts" / "restore.sh"), str(dump), str(dump), "--test"],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 2 and "--verify" in result.stderr
