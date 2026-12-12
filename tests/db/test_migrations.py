"""T016/T022/T023: every migration applies to an empty database, rolls back cleanly, and re-applies;
the seed migration is idempotent."""

from __future__ import annotations

import re

from tests.conftest import ROOT

MIGRATIONS = sorted((ROOT / "db" / "migrations").glob("*.sql"))
SCRATCH_DB = "ytauto_migtest"


def test_migration_files_have_up_and_down():
    assert len(MIGRATIONS) >= 8
    for path in MIGRATIONS:
        text = path.read_text()
        assert re.match(r"^\d{14}_[a-z0-9_]+\.sql$", path.name), path.name
        assert "-- migrate:up" in text and "-- migrate:down" in text, path.name


def _dbmate(stack, *commands: str):
    env = stack.env
    url = (f"postgres://{env['YTAUTO_DB_USER']}:{env['YTAUTO_DB_PASSWORD']}"
           f"@postgres:5432/{SCRATCH_DB}?sslmode=disable")
    script = " && ".join(f"dbmate --no-dump-schema {c}" for c in commands)
    return stack.compose("run", "--rm", "--no-deps", "-e", f"DATABASE_URL={url}",
                         "--entrypoint", "sh", "migrate", "-c", script, check=False, timeout=300)


def test_all_migrations_up_down_up_on_empty_database(stack, db):
    owner = stack.env["YTAUTO_DB_USER"]
    db.run(f"DROP DATABASE IF EXISTS {SCRATCH_DB}", user="postgres", db="postgres")
    db.run(f"CREATE DATABASE {SCRATCH_DB} OWNER {owner}", user="postgres", db="postgres")
    db.run("CREATE EXTENSION vector", user="postgres", db=SCRATCH_DB)  # as on a new volume (db/init)
    try:
        up = _dbmate(stack, "migrate")
        assert up.returncode == 0, up.stderr + up.stdout
        applied = db.run("SELECT count(*) FROM schema_migrations", db=SCRATCH_DB)
        assert int(applied) == len(MIGRATIONS)

        down = _dbmate(stack, *(["rollback"] * len(MIGRATIONS)))
        assert down.returncode == 0, down.stderr + down.stdout
        left = db.run("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' "
                      "AND tablename <> 'schema_migrations'", db=SCRATCH_DB)
        assert left == "0"
        types = db.run("SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
                       "WHERE n.nspname = 'public' AND t.typtype = 'e'", db=SCRATCH_DB)
        assert types == "0"

        again = _dbmate(stack, "migrate")
        assert again.returncode == 0, again.stderr + again.stdout
        assert db.run("SELECT slug FROM channels WHERE status = 'system'", db=SCRATCH_DB) == "_global"
    finally:
        db.run(f"DROP DATABASE IF EXISTS {SCRATCH_DB}", user="postgres", db="postgres")


def test_seed_migration_is_idempotent(db):
    seed = next(p for p in MIGRATIONS if p.name.endswith("_seed_defaults.sql")).read_text()
    up = seed.split("-- migrate:up", 1)[1].split("-- migrate:down", 1)[0]
    counts = ("SELECT (SELECT count(*) FROM settings) || ',' || (SELECT count(*) FROM provider_configs)"
              " || ',' || (SELECT count(*) FROM provider_pricing) || ',' || (SELECT count(*) FROM provider_quotas)")
    before = db.run(counts)
    out = db.run(f"BEGIN;\n{up}\n{counts};\nROLLBACK;")
    assert out.splitlines()[-1] == before


def test_seeded_defaults(db):
    assert db.run("SELECT value FROM settings WHERE key = 'cap_per_video_usd'") == '{"long": 10, "short": 5}'
    assert db.run("SELECT value FROM settings WHERE key = 'daily_cap_usd'") == "30"
    assert db.run("SELECT value FROM settings WHERE key = 'daily_mix'") == '{"long": 1, "short": 2}'
    # Seeded prices: the mock provider, and the Anthropic list prices of the cheaper routes (migration
    # 20261207000023); every other real price is entered by the Operator.
    assert db.run("SELECT string_agg(DISTINCT provider || '/' || model, ',' ORDER BY provider || '/' || model) "
                  "FROM provider_pricing") == "anthropic/claude-haiku-5-5,anthropic/claude-sonnet-5-5,mock/mock"
    # Uploads and searches have quota buckets of their own (migration 20261206000019).
    assert db.run("SELECT string_agg(method || '=' || bucket, ',' ORDER BY method) FROM provider_quotas "
                  "WHERE method IN ('search.list', 'videos.insert')") == \
        "search.list=youtube_search,videos.insert=youtube_upload"
    # Unconfirmed YouTube quota numbers are flagged for the onboarding runbook.
    assert db.run("SELECT bool_or(confirmed) FROM provider_quotas WHERE provider = 'youtube'") == "f"
