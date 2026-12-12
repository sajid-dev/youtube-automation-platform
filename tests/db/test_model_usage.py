"""T155: model usage per run (FR-1412). budget_call() records the run key, route and step of a reservation;
the model_usage view gives one row per paid call with whole tokens and other units, grouped by run.

Prices are test rows inside the rolled-back transaction ('testprov')."""

from __future__ import annotations

PRICES = """
INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
  ('testprov', 'm1', 'input_mtok', 1.0000, '2020-01-01'), ('testprov', 'm1', 'output_mtok', 5.0000, '2020-01-01'),
  ('testprov', 'm1', 'web_search_1k', 10.0000, '2020-01-01');
"""


def test_a_reservation_records_its_run_route_and_step(db):
    body = PRICES + "SELECT budget_call(jsonb_build_object('operation', 'reserve', 'channel_id', :glob, 'capability', 'llm',"
    body += " 'provider', 'testprov', 'model', 'm1', 'units', '{\"input_mtok\": 0.002, \"output_mtok\": 0.001}'::jsonb,"
    body += " 'run_key', 'nd-test-run', 'route', 'extract', 'step', 'research/notes')) ->> 'entry_id' AS e \\gset\n"
    out = db.tx_json(body, "SELECT run_id, run_kind, route, step, status, units_estimated, input_tokens, output_tokens"
                           " FROM model_usage WHERE id = :e")
    assert out == [{"run_id": "nd-test-run", "run_kind": "niche_discovery", "route": "extract", "step": "research/notes",
                    "status": "reserved", "units_estimated": True, "input_tokens": 2000, "output_tokens": 1000}]


def test_settled_calls_show_the_reported_units(db):
    body = PRICES + "SELECT budget_call(jsonb_build_object('operation', 'reserve', 'channel_id', :glob, 'capability', 'web_research',"
    body += " 'provider', 'testprov', 'model', 'm1', 'units', '{\"input_mtok\": 0.05, \"output_mtok\": 0.01, \"web_search_1k\": 0.003}'::jsonb,"
    body += " 'run_key', 'cn-1-test')) ->> 'entry_id' AS e \\gset\n"
    body += "SELECT budget_call(jsonb_build_object('operation', 'settle', 'entry_id', :e,"
    body += " 'units', '{\"input_mtok\": 0.115417, \"output_mtok\": 0.005465, \"web_search_1k\": 0.005}'::jsonb));\n"
    out = db.tx_json(body, "SELECT run_kind, status, units_estimated, input_tokens, output_tokens, web_searches FROM model_usage WHERE id = :e")
    assert out == [{"run_kind": "channel_names", "status": "settled", "units_estimated": False,
                    "input_tokens": 115417, "output_tokens": 5465, "web_searches": 5}]


def test_video_calls_belong_to_the_video_with_their_stage(db):
    body = PRICES + """
INSERT INTO stage_runs (video_id, stage, attempt, status, n8n_execution_id) VALUES (:vid, 'script_write', 1, 'running', 'e1')
RETURNING id AS run \\gset
SELECT budget_call(jsonb_build_object('operation', 'reserve', 'channel_id', :ch, 'video_id', :vid, 'stage_run_id', :run,
  'capability', 'llm', 'provider', 'testprov', 'model', 'm1', 'units', '{"input_mtok": 0.001, "output_mtok": 0.001}'::jsonb,
  'route', 'script_write')) ->> 'entry_id' AS e \\gset
"""
    out = db.tx_json(body, "SELECT run_id = 'video-' || :vid AS by_video, run_kind, stage, step, route FROM model_usage WHERE id = :e")
    assert out == [{"by_video": True, "run_kind": "video", "stage": "script_write", "step": "script_write", "route": "script_write"}]


def test_released_calls_used_nothing(db):
    body = PRICES + "SELECT budget_call(jsonb_build_object('operation', 'reserve', 'channel_id', :glob, 'capability', 'llm',"
    body += " 'provider', 'testprov', 'model', 'm1', 'units', '{\"input_mtok\": 0.002, \"output_mtok\": 0.001}'::jsonb)) ->> 'entry_id' AS e \\gset\n"
    body += "SELECT budget_call(jsonb_build_object('operation', 'release', 'entry_id', :e));\n"
    out = db.tx_json(body, "SELECT run_id LIKE 'day-%' AS by_day, run_kind, status, input_tokens, output_tokens, charged_usd FROM model_usage WHERE id = :e")
    assert out == [{"by_day": True, "run_kind": "unlinked", "status": "released", "input_tokens": 0, "output_tokens": 0, "charged_usd": 0}]
