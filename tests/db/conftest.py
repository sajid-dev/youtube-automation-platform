"""Database test helpers.

Tests talk to the test stack's PostgreSQL through `docker exec` (the database has no published
port). Each `Db.run` call is one psql session; tests wrap their statements in BEGIN ... ROLLBACK so
nothing they create survives, and assert on the error code that the schema raises (data-model.md
"Validation rules from the spec").
"""

from __future__ import annotations

import json
import subprocess

import pytest

from tests.conftest import Stack

PG_CONTAINER = "ytauto-test-postgres-1"


class DbError(AssertionError):
    pass


class Db:
    def __init__(self, stack: Stack) -> None:
        self.stack = stack
        self.env = stack.env

    def run(self, sql: str, *, user: str | None = None, db: str | None = None,
            password: str | None = None) -> str:
        """Run a psql script (stdin, so meta-commands like \\gset work). Returns SELECT output."""
        user = user or self.env["YTAUTO_DB_USER"]
        if user == "postgres":  # superuser: local socket inside the container (trust)
            conn = ["-U", "postgres"]
            password = ""
        else:  # application role: password over TCP, exactly like n8n connects
            conn = ["-h", "127.0.0.1", "-U", user]
            password = password if password is not None else self.env["YTAUTO_DB_PASSWORD"]
        cmd = ["docker", "exec", "-i", "-e", f"PGPASSWORD={password}", PG_CONTAINER,
               "psql", "-X", "-q", "-tA", "-v", "ON_ERROR_STOP=1",
               *conn, "-d", db or self.env["YTAUTO_DB_NAME"]]
        proc = subprocess.run(cmd, input=sql, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            raise DbError(proc.stderr.strip())
        return proc.stdout.strip()

    def tx(self, body: str) -> str:
        """Run statements in a transaction that is always rolled back."""
        return self.run(f"BEGIN;\n{FIXTURE}\n{body}\nROLLBACK;\n")

    def tx_json(self, body: str, query: str):
        out = self.tx(f"{body}\nSELECT coalesce(json_agg(row_to_json(q)), '[]') FROM ({query}) q;")
        return json.loads(out.splitlines()[-1])

    def expect_error(self, body: str, code: str) -> str:
        try:
            self.tx(body)
        except DbError as err:
            assert code in str(err), f"expected {code!r}, got: {err}"
            return str(err)
        raise AssertionError(f"expected error {code!r} but the statements succeeded")


# Standard fixture rows, created inside each test transaction. psql variables:
#   :niche (recommended niche), :ch (onboarding channel linked to :niche), :other (second channel),
#   :glob (_global), :vid (planned short video on :ch), :vid2 (planned video on :other)
FIXTURE = r"""
SELECT id AS glob FROM channels WHERE slug = '_global' \gset
INSERT INTO niches (name, scores, overall_score, content_pillars, example_topics, discovery_run_key)
VALUES ('Fixture Niche',
        '{"demand":{"score":7,"rationale":"r"},"competition":{"score":5,"rationale":"r"},
          "opportunity":{"score":6,"rationale":"r"},"feasibility":{"score":8,"rationale":"r"},
          "monetization":{"score":6,"rationale":"r"}}',
        6.4, '[{"key":"a","name":"A"},{"key":"b","name":"B"},{"key":"c","name":"C"}]',
        '{one,two,three}', 'fixture-run')
RETURNING id AS niche \gset
INSERT INTO channels (slug, display_name, niche_id, youtube_channel_id, adapter_workflow_id)
VALUES ('fixture-ch', 'Fixture Channel', :niche, 'UCfixture000000000000001', 'FixtureAdapter01')
RETURNING id AS ch \gset
INSERT INTO channels (slug, display_name) VALUES ('other-ch', 'Other Channel') RETURNING id AS other \gset
INSERT INTO daily_plans (plan_date, status, total_slots) VALUES ('2099-01-01', 'planned', 3);
INSERT INTO videos (channel_id, production_date, slot_number, format)
VALUES (:ch, '2099-01-01', 1, 'short') RETURNING id AS vid \gset
INSERT INTO videos (channel_id, production_date, slot_number, format)
VALUES (:other, '2099-01-01', 2, 'long') RETURNING id AS vid2 \gset
"""

HASH_A = "a" * 64
HASH_B = "b" * 64


@pytest.fixture(scope="session")
def db(stack) -> Db:
    d = Db(stack)
    tables = d.run("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename = 'videos'")
    if tables != "1":
        pytest.skip("application schema not migrated")
    return d
