"""Migration 20261206000022: settings.timezone is the one time zone; daily jobs claim their local day once."""

from __future__ import annotations


def one(db, body: str, query: str):
    rows = db.tx_json(body, query)
    assert len(rows) == 1, rows
    return rows[0]


def zone_at(hour_offset: str) -> str:
    """A zone whose local time is now + offset hours ('Etc/GMT-14' is UTC+14: POSIX signs are reversed)."""
    return f"UPDATE settings SET value = '\"{hour_offset}\"' WHERE key = 'timezone';"


def test_local_now_follows_the_setting(db):
    out = one(db, zone_at("Etc/GMT-14"), "SELECT round(extract(epoch FROM local_now() - (now() AT TIME ZONE 'UTC')) / 3600) AS h")
    assert out == {"h": 14}
    db.expect_error("UPDATE settings SET value = 'null' WHERE key = 'timezone'; SELECT local_now();", "timezone_missing")


def test_a_daily_job_is_claimed_once_after_its_local_time(db):
    out = one(db, zone_at("UTC"), """SELECT claim_daily_run('t_job', '00:00') AS first, claim_daily_run('t_job', '00:00') AS second,
        claim_daily_run('t_other', '00:00') AS other, claim_daily_run('t_late', '23:59:59.999') AS too_early,
        (SELECT count(*) FROM schedule_runs WHERE job LIKE 't\\_%') AS rows""")
    assert out == {"first": True, "second": False, "other": True, "too_early": False, "rows": 2}


def test_no_claim_while_the_time_zone_is_unset(db):
    out = one(db, "UPDATE settings SET value = 'null' WHERE key = 'timezone';",
              "SELECT claim_daily_run('t_job', '00:00') AS claimed, (SELECT count(*) FROM schedule_runs WHERE job = 't_job') AS rows")
    assert out == {"claimed": False, "rows": 0}
