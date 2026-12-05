"""T113: the web application's database role `ytauto_web` can read every table and change nothing
(data-model.md "Database roles and access", constitution XII, FR-1703)."""

from __future__ import annotations

import subprocess
import uuid

import pytest

from tests.conftest import ROOT
from tests.db.conftest import DbError


@pytest.fixture(scope="module")
def web(db):
    env = db.env
    user, password = env.get("WEB_DB_USER"), env.get("WEB_DB_PASSWORD")
    if not user or not password:
        pytest.fail("WEB_DB_USER / WEB_DB_PASSWORD missing from .env.test; run scripts/init-env.sh --test")

    def run(sql: str, database: str | None = None) -> str:
        return db.run(sql, user=user, password=password, db=database)

    run.user = user
    return run


def _refused(web, sql: str, needle: str = "permission denied") -> str:
    with pytest.raises(DbError) as err:
        web(sql)
    assert needle in str(err.value), str(err.value)
    return str(err.value)


def test_reads_every_table(db, web):
    tables = db.run("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1").splitlines()
    assert "videos" in tables and "stage_runs" in tables and "settings" in tables
    web("".join(f"SELECT count(*) FROM {t};\n" for t in tables))


def test_sessions_are_read_only_by_default(web):
    assert web("SHOW default_transaction_read_only") == "on"


@pytest.mark.parametrize("sql", [
    "INSERT INTO settings (key, value) VALUES ('web_probe', '1')",
    "UPDATE settings SET value = value WHERE key = 'timezone'",
    "DELETE FROM events WHERE false",
    "TRUNCATE events",
])
def test_writes_refused_even_in_a_read_write_transaction(web, sql):
    _refused(web, f"BEGIN READ WRITE; {sql}; ROLLBACK;")


@pytest.mark.parametrize("sql", [
    "CREATE TABLE web_probe (x int)",
    "CREATE TEMPORARY TABLE web_probe (x int)",
    "CREATE FUNCTION web_probe() RETURNS int LANGUAGE sql AS 'SELECT 1'",
])
def test_ddl_refused(web, sql):
    _refused(web, f"BEGIN READ WRITE; {sql}; ROLLBACK;")


def test_writing_function_fails_on_table_grants(web):
    # Valid mock units get past pricing to budget_lock_day, the first statement that writes.
    _refused(web, "BEGIN READ WRITE; SELECT budget_reserve(1, NULL, NULL, 'image', 'mock', 'mock', "
                  "'{\"image\": 1}'::jsonb); ROLLBACK;")


def test_no_application_function_is_security_definer(db):
    count = db.run("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                   "WHERE n.nspname = 'public' AND p.prosecdef")
    assert count == "0"


def test_cannot_connect_to_n8n_database(db, web):
    with pytest.raises(DbError) as err:
        web("SELECT 1", database=db.env["N8N_DB_NAME"])
    assert "permission denied for database" in str(err.value)


def test_role_has_no_elevated_attributes(db, web):
    attrs = db.run(f"SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
                   f"FROM pg_roles WHERE rolname = '{web.user}'", user="postgres", db="postgres")
    assert attrs == "f|f|f|f|f"


def test_tables_created_by_later_migrations_are_readable(db, web):
    name = f"web_probe_{uuid.uuid4().hex[:8]}"
    db.run(f"CREATE TABLE {name} (x int); INSERT INTO {name} VALUES (7);")
    try:
        assert web(f"SELECT x FROM {name}") == "7"
        _refused(web, f"BEGIN READ WRITE; INSERT INTO {name} VALUES (8); ROLLBACK;")
    finally:
        db.run(f"DROP TABLE {name}")


def _privileges(db) -> str:
    return db.run(
        "SELECT string_agg(c.relname || ':' || coalesce(c.relacl::text, ''), ';' ORDER BY c.relname) "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind = 'r';"
        "SELECT datname || ':' || datacl::text FROM pg_database WHERE datname IN ('ytauto', 'n8n') ORDER BY 1;"
        "SELECT coalesce(string_agg(defaclacl::text, ';'), '') FROM pg_default_acl;",
        user="postgres")


def test_setup_script_is_idempotent(db, web):
    before = _privileges(db)
    for _ in range(2):
        proc = subprocess.run([str(ROOT / "scripts" / "setup-web-role.sh"), "--test"],
                              capture_output=True, text=True, timeout=120)
        assert proc.returncode == 0, proc.stderr
        assert db.env["WEB_DB_PASSWORD"] not in proc.stdout + proc.stderr
    assert _privileges(db) == before
    assert web("SELECT 1") == "1"
