"""Migration 20261206000016: the admin dashboard controls (T131; FR-1712, FR-1715, AC-1705, AC-1706)."""

from __future__ import annotations

import json


def one(db, body: str, query: str):
    rows = db.tx_json(body, query)
    assert len(rows) == 1, rows
    return rows[0]


def op(action: str, ids: list[int] | None = None, var: str = "r") -> str:
    payload = {"action": action, **({"subject_ids": ids} if ids is not None else {})}
    return f"SELECT operator_operation('{json.dumps(payload)}'::jsonb) AS {var} \\gset\n"


def test_pause_and_resume_set_the_scheduler_and_are_logged(db):
    body = "SELECT coalesce(max(id), 0) AS before FROM events \\gset\n" + op("pause_production", var="a") + \
        "SELECT setting('scheduler_enabled') AS paused \\gset\n" + op("resume_production", var="b")
    out = one(db, body, """SELECT (:'paused'::jsonb) AS paused, setting('scheduler_enabled') AS resumed,
        (SELECT string_agg(data ->> 'action', ',' ORDER BY id) FROM events WHERE id > :before AND type = 'operator_action'
            AND data ->> 'source' = 'web') AS logged""")
    assert out == {"paused": False, "resumed": True, "logged": "pause_production,resume_production"}


def test_a_requested_backup_is_recorded(db):
    out = one(db, op("request_backup"), """SELECT (setting('backup_requested_at') #>> '{}')::timestamptz > now() - interval '1 minute' AS set,
        (:'r'::jsonb) ->> 'ok' AS ok""")
    assert out == {"set": True, "ok": "true"}


def test_bulk_retry_handles_each_video_like_the_single_action(db):
    body = """UPDATE videos SET status = 'producing' WHERE id IN (:vid, :vid2);
    UPDATE videos SET status = 'failed', current_stage = 'images' WHERE id = :vid;
    """ + "SELECT operator_operation(jsonb_build_object('action', 'retry_videos', 'subject_ids', jsonb_build_array(:vid, :vid2))) AS r \\gset\n"
    out = one(db, body, """SELECT (:'r'::jsonb) -> 'ok' AS ok,
        (SELECT jsonb_agg(jsonb_build_object('id', x ->> 'video_id', 'ok', x -> 'ok', 'code', x ->> 'code') ORDER BY (x ->> 'video_id')::bigint)
           FROM jsonb_array_elements((:'r'::jsonb) -> 'results') x) AS results,
        (SELECT status::text FROM videos WHERE id = :vid) AS retried, (SELECT status::text FROM videos WHERE id = :vid2) AS untouched""")
    assert out["ok"] is False and out["retried"] == "producing" and out["untouched"] == "producing"
    by_ok = {r["ok"]: r["code"] for r in out["results"]}
    assert by_ok == {True: None, False: "invalid_video_transition"}  # AC-1706: one refused, the other proceeds


def test_bulk_abandon(db):
    body = """UPDATE videos SET status = 'producing' WHERE id = :vid;
    UPDATE videos SET status = 'budget_blocked' WHERE id = :vid;
    """ + "SELECT operator_operation(jsonb_build_object('action', 'abandon_videos', 'subject_ids', jsonb_build_array(:vid))) AS r \\gset\n"
    assert one(db, body, "SELECT status::text AS s FROM videos WHERE id = :vid") == {"s": "abandoned"}


def test_bulk_limits_and_unknown_actions(db):
    many = list(range(1, 52))
    assert one(db, op("retry_videos", many), "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS code") == {"code": "invalid_input"}
    assert one(db, op("retry_videos", []), "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS code") == {"code": "invalid_input"}
    assert one(db, op("approve_videos", [1]), "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS code") == {"code": "invalid_input"}
