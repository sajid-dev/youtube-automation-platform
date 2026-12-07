"""T021/T022: budget_reserve / budget_settle / budget_release / budget_status (data-model.md "Budget
functions"; constitution VII). The full matrix arrives with T096.

Prices used here are test rows created inside the rolled-back transaction ('testprov'), never real
provider prices."""

from __future__ import annotations

PRICES = """
INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
  ('testprov', 'm1', 'image', 1.0000, '2020-01-01'),
  ('testprov', 'm1', 'input_mtok', 4.0000, '2020-01-01'),
  ('testprov', 'm1', 'output_mtok', 20.0000, '2020-01-01');
INSERT INTO stage_runs (video_id, stage, attempt, status, n8n_execution_id) VALUES (:vid, 'images', 1, 'running', 'e1')
RETURNING id AS run \\gset
"""


# Today's budget row is shared with the end-to-end tests, which commit (mock) spending; tests that check
# day totals start from an empty day inside their rolled-back transaction.
EMPTY_DAY = "UPDATE budget_days SET spent_usd = 0, reserved_usd = 0 WHERE budget_date = budget_today();\n"


def reserve(units: str, video=":vid", channel=":ch") -> str:
    return f"SELECT budget_reserve({channel}, {video}, NULL, 'image', 'testprov', 'm1', '{units}') AS e \\gset\n"


def test_reserve_then_settle_moves_amounts(db):
    out = db.tx_json(EMPTY_DAY + PRICES + reserve('{"image": 2}') +
                     "SELECT budget_settle(:e, '{\"image\": 2}', 1.5);",
                     "SELECT (SELECT status FROM cost_entries WHERE id = :e) AS status,"
                     " (SELECT actual_usd FROM cost_entries WHERE id = :e) AS actual,"
                     " (SELECT spent_usd FROM videos WHERE id = :vid) AS video_spent,"
                     " (SELECT reserved_usd FROM budget_days WHERE budget_date = budget_today()) AS day_reserved,"
                     " (SELECT spent_usd FROM budget_days WHERE budget_date = budget_today()) AS day_spent")
    assert out == [{"status": "settled", "actual": 1.5, "video_spent": 1.5, "day_reserved": 0, "day_spent": 1.5}]


def test_reserve_records_estimate_and_reserved_amount(db):
    out = db.tx_json(PRICES + "SELECT budget_reserve(:ch, :vid, :run, 'llm', 'testprov', 'm1',"
                     " '{\"input_mtok\": 0.01, \"output_mtok\": 0.002}') AS e \\gset",
                     "SELECT estimated_usd, status, attempt, stage_run_id = :run AS linked,"
                     " (SELECT reserved_usd FROM budget_days WHERE budget_date = budget_today()) AS day_reserved"
                     " FROM cost_entries WHERE id = :e")
    assert out == [{"estimated_usd": 0.08, "status": "reserved", "attempt": 1, "linked": True, "day_reserved": 0.08}]


def test_settle_without_provider_price_uses_units_and_marks_estimated(db):
    out = db.tx_json(PRICES + reserve('{"image": 2}') + "SELECT budget_settle(:e, '{\"image\": 3}', NULL);",
                     "SELECT actual_usd, is_estimated_actual FROM cost_entries WHERE id = :e")
    assert out == [{"actual_usd": 3.0, "is_estimated_actual": True}]


def test_over_video_cap_reserve_raises(db):
    db.expect_error(PRICES + reserve('{"image": 6}'), "budget_exceeded_video")  # short cap $5


def test_two_open_reservations_on_one_video_count_together(db):
    db.expect_error(PRICES + reserve('{"image": 3}') + reserve('{"image": 3}'), "budget_exceeded_video")


def test_spent_plus_new_reservation_counts_against_video_cap(db):
    db.expect_error(PRICES + reserve('{"image": 4}') + "SELECT budget_settle(:e, NULL, 4);" + reserve('{"image": 2}'),
                    "budget_exceeded_video")


def test_retries_are_separate_ledger_rows(db):
    out = db.tx_json(PRICES + reserve('{"image": 1}') + "SELECT budget_settle(:e, NULL, 1);"
                     + reserve('{"image": 1}') + "SELECT budget_settle(:e, NULL, 1);",
                     "SELECT count(*) AS rows, sum(actual_usd) AS total FROM cost_entries WHERE video_id = :vid")
    assert out == [{"rows": 2, "total": 2.0}]


def test_over_daily_cap_reserve_raises(db):
    db.expect_error(PRICES + "UPDATE settings SET value = '3' WHERE key = 'daily_cap_usd';"
                    + reserve('{"image": 2}') + reserve('{"image": 2}', video=":vid2", channel=":other"),
                    "budget_exceeded_day")


def test_cap_change_applies_to_next_reserve(db):
    db.expect_error(PRICES + reserve('{"image": 1}')
                    + "UPDATE settings SET value = '{\"short\": 1, \"long\": 10}' WHERE key = 'cap_per_video_usd';"
                    + reserve('{"image": 1}'), "budget_exceeded_video")


def test_channel_allocation_enforced(db):
    db.expect_error(PRICES + "UPDATE channels SET budget_usd = 2 WHERE id = :ch;"
                    + reserve('{"image": 1.5}') + reserve('{"image": 1}'), "budget_exceeded_channel")


def charge_on(day_sql: str, usd: float) -> str:
    """A settled channel charge (no video) on another budget day."""
    return (f"INSERT INTO budget_days (budget_date, daily_cap_usd) VALUES ({day_sql}, 30) ON CONFLICT DO NOTHING;\n"
            "INSERT INTO cost_entries (budget_date, channel_id, capability, provider, model, estimated_usd, actual_usd,"
            f" status, settled_at) VALUES ({day_sql}, :ch, 'image', 'testprov', 'm1', {usd}, {usd}, 'settled', now());\n")


MONTH_START = "date_trunc('month', budget_today())::date"


# FR-1411: a month budget counts every charge since the first of the month, and only those.
def test_month_budget_counts_charges_since_the_first(db):
    db.expect_error(PRICES + "UPDATE channels SET budget_usd = 3, budget_period = 'month' WHERE id = :ch;"
                    + charge_on(MONTH_START, 2.5) + reserve('{"image": 1}'), "budget_exceeded_channel")


def test_month_budget_ignores_last_months_charges(db):
    out = db.tx_json(PRICES + "UPDATE channels SET budget_usd = 3, budget_period = 'month' WHERE id = :ch;"
                     + charge_on(f"{MONTH_START} - 1", 2.5) + reserve('{"image": 1}'),
                     "SELECT status FROM cost_entries WHERE id = :e")
    assert out == [{"status": "reserved"}]


def test_status_reports_the_channel_period(db):
    out = db.tx_json(PRICES + "UPDATE channels SET budget_usd = 300, budget_period = 'month' WHERE id = :ch;"
                     + charge_on(MONTH_START, 2.5),
                     f"SELECT s ->> 'channel_budget_period' AS period, (s ->> 'channel_period_start')::date = {MONTH_START} AS starts,"
                     " (s ->> 'channel_charged_usd')::numeric AS charged, (s ->> 'channel_remaining_usd')::numeric AS remaining"
                     " FROM budget_status(:ch, NULL) s")
    assert out == [{"period": "month", "starts": True, "charged": 2.5, "remaining": 297.5}]


def test_missing_price_raises(db):
    db.expect_error(PRICES + reserve('{"video_second": 5}'), "pricing_missing")


def test_real_provider_without_pricing_fails_closed(db):
    db.expect_error("SELECT budget_reserve(:ch, :vid, NULL, 'llm', 'anthropic', 'claude-opus-5-5',"
                    " '{\"input_mtok\": 0.01}');", "pricing_missing")


def test_mock_provider_is_free(db):
    out = db.tx_json("SELECT budget_reserve(:ch, :vid, NULL, 'image', 'mock', 'mock', '{\"image\": 3}') AS e \\gset",
                     "SELECT estimated_usd FROM cost_entries WHERE id = :e")
    assert out == [{"estimated_usd": 0}]


def test_release_zeroes_reservation(db):
    out = db.tx_json(PRICES + reserve('{"image": 2}') + "SELECT budget_release(:e);",
                     "SELECT status, actual_usd,"
                     " (SELECT reserved_usd FROM budget_days WHERE budget_date = budget_today()) AS day_reserved"
                     " FROM cost_entries WHERE id = :e")
    assert out == [{"status": "released", "actual_usd": 0, "day_reserved": 0}]


def test_settle_twice_raises(db):
    db.expect_error(PRICES + reserve('{"image": 1}') + "SELECT budget_settle(:e, NULL, 1); SELECT budget_settle(:e, NULL, 1);",
                    "cost_entry_not_open")


def test_missing_timezone_raises(db):
    db.expect_error(PRICES + "UPDATE settings SET value = 'null' WHERE key = 'timezone';" + reserve('{"image": 1}'),
                    "timezone_missing")


def test_budget_status_reports_remaining(db):
    out = db.tx_json(EMPTY_DAY + PRICES + reserve('{"image": 2}') + "SELECT budget_settle(:e, NULL, 1);" + reserve('{"image": 1}'),
                     "SELECT budget_status(:ch, :vid) AS s")
    s = out[0]["s"]
    assert s["video_cap_usd"] == 5 and s["video_spent_usd"] == 1 and s["video_reserved_usd"] == 1
    assert s["video_remaining_usd"] == 3 and s["day_remaining_usd"] == 28


def test_functions_callable_by_application_role(db):
    owner = db.run("SELECT DISTINCT pg_get_userbyid(proowner) FROM pg_proc WHERE proname LIKE 'budget_%'")
    assert owner == db.env["YTAUTO_DB_USER"]
