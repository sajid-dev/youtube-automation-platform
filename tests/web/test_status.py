"""T128: one source of workflow status, read through the read-only role, never cached."""

from __future__ import annotations

import time

from tests.e2e.conftest import Harness


def test_queries_run_as_the_read_only_role(client, db, fixture, stack):
    assert client.get(f"/videos/{fixture['video']}").status == 200
    users = db.run("SELECT DISTINCT usename FROM pg_stat_activity WHERE application_name = 'ytauto-web'", user="postgres")
    assert users.splitlines() == [stack.env["WEB_DB_USER"]]


def test_a_change_made_through_n8n_shows_on_the_next_request(client, fixture):
    """int-event-log, run by n8n through the test harness, writes an event; the page shows it."""
    marker = f"logged through n8n {time.time_ns()}"
    assert marker not in client.get(f"/videos/{fixture['video']}").text
    out = Harness(None).one("event_log", {"level": "info", "type": "web_probe", "video_id": fixture["video"],
                                          "message": marker})
    assert out["ok"] is True
    assert marker in client.get(f"/videos/{fixture['video']}").text


def test_a_status_change_shows_on_the_next_request(client, db, fixture):
    vid = fixture["video3"]
    marker = f"render failed again {time.time_ns()}"
    db.run(f"UPDATE videos SET failure_reason = '{marker}' WHERE id = {vid}")
    assert marker in client.get(f"/videos/{vid}").text
    assert "no-store" in client.get(f"/videos/{vid}").headers.get("cache-control", "")
