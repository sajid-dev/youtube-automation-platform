"""T130-T137: the admin dashboard on the test stack - operations controls, service health, bulk recovery,
trends that match the records, the event log, search and paging, and the layout (FR-1712-FR-1716,
AC-1705-AC-1707)."""

from __future__ import annotations

import re
import time

import pytest

from tests.e2e.conftest import Harness


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


def ops(client, body):
    r = client.post("/api/operations", body)
    return r.status, r.json()


def test_layout_has_grouped_navigation_and_no_inline_styles(client):
    html = client.get("/").text
    for href in ("/operations", "/trends", "/events", "/settings"):
        assert f'href="{href}"' in html, href
    assert 'class="sidebar"' in html and "Production" in html and "Insights" in html
    assert ' style="' not in html  # the CSP forbids inline styles; motion must not render any


def test_operations_page_shows_health(client):
    html = client.get("/operations").text
    for service in ("Database", "n8n", "Renderer", "Backups"):
        assert f'data-service="{service}"' in html, service
    assert re.search(r'data-service="Database" data-ok="true"', html)
    assert re.search(r'data-service="n8n" data-ok="true"', html)
    assert re.search(r'data-service="Renderer" data-ok="true"', html)


def test_pause_and_resume_production(h, client):
    before = h.val("SELECT value FROM settings WHERE key = 'scheduler_enabled'")
    try:
        assert ops(client, {"action": "pause_production"}) == (200, {"ok": True, "scheduler_enabled": False, "message": "Production paused."})
        assert h.val("SELECT value FROM settings WHERE key = 'scheduler_enabled'") is False
        assert 'data-testid="paused-notice"' in client.get("/").text
        assert ops(client, {"action": "resume_production"})[1]["scheduler_enabled"] is True
    finally:
        h.exec(f"UPDATE settings SET value = '{str(before).lower()}' WHERE key = 'scheduler_enabled';")
    actions = h.q("SELECT data ->> 'action' AS a FROM events WHERE type = 'operator_action' AND data ->> 'source' = 'web' ORDER BY id DESC LIMIT 2")
    assert [r["a"] for r in actions] == ["resume_production", "pause_production"]  # AC-1705


def test_run_todays_plan_twice_adds_nothing_the_second_time(client):
    status, first = ops(client, {"action": "run_daily_plan"})
    assert status in (200, 422), first  # 422 when the stack has no eligible channel for today's plan
    if status == 200:
        again = ops(client, {"action": "run_daily_plan"})[1]
        assert again["plan"]["created"] == 0


def test_background_controls_answer_at_once(client):
    for action in ("run_housekeeping", "check_all_channels"):
        status, body = ops(client, {"action": action})
        assert status == 202 and body["ok"] is True, (action, body)


def test_requested_backup_is_taken(h, client):
    before = h.val("SELECT count(*) FROM events WHERE type = 'backup_done'")
    assert ops(client, {"action": "request_backup"})[0] == 202
    end = time.time() + 150
    while time.time() < end and h.val("SELECT count(*) FROM events WHERE type = 'backup_done'") == before:
        time.sleep(5)
    assert h.val("SELECT count(*) FROM events WHERE type = 'backup_done'") > before


def test_bulk_retry_reports_each_video(h, client):
    ch = h.active_channel()
    failed = [h.video(ch["id"], f"Bulk {i} {time.time_ns()}") for i in range(2)]
    other = h.video(ch["id"], f"Bulk other {time.time_ns()}")
    for v in failed:
        h.exec(f"UPDATE videos SET status = 'producing', current_stage = 'images' WHERE id = {v};"
               f"UPDATE videos SET status = 'failed', failure_reason = 'images: test' WHERE id = {v};")
    status, body = ops(client, {"action": "retry_videos", "subject_ids": [*failed, other]})
    assert status == 200 and body["ok"] is False, body
    by_id = {r["video_id"]: r for r in body["results"]}
    assert all(by_id[v]["ok"] and by_id[v]["status"] == "producing" for v in failed)  # AC-1706
    assert by_id[other]["ok"] is False and by_id[other]["code"] == "invalid_video_transition"
    assert [h.val(f"SELECT status::text FROM videos WHERE id = {v}") for v in failed] == ["producing", "producing"]


def test_bulk_limits_are_enforced_before_n8n(client):
    assert ops(client, {"action": "retry_videos", "subject_ids": list(range(1, 52))})[0] == 400
    assert ops(client, {"action": "approve_videos", "subject_ids": [1]})[0] == 400


def test_trends_match_the_records(h, client):
    html = client.get("/trends?days=30&by=provider").text
    for chart in ("chart-spend", "chart-output", "chart-channel-spend"):
        assert f'data-testid="{chart}"' in html, chart
    total = h.val("""SELECT coalesce(sum(coalesce(actual_usd, estimated_usd)), 0) FROM cost_entries
                      WHERE budget_date BETWEEN budget_today() - 29 AND budget_today() AND status <> 'released'""")
    shown = re.search(r'data-testid="total-spend">\$([0-9,.]+)<', html).group(1)
    assert abs(float(shown.replace(",", "")) - float(total)) < 0.01  # AC-1707
    assert client.get("/trends?days=7&by=channel").status == 200


def test_event_log_filters_and_pages(h, client):
    marker = f"admin-probe-{time.time_ns()}"
    h.exec(f"SELECT log_event('warning', 'admin_probe', NULL, NULL, NULL, '{marker}', '{{}}');")
    html = client.get(f"/events?q={marker}&level=warning").text
    assert marker in html and html.count("data-event-id=") == 1
    assert client.get("/events?page=2").status == 200


def test_video_search_and_stopped_filter(h, client):
    ch = h.active_channel()
    title = f"Searchable {time.time_ns()}"
    v = h.video(ch["id"], title)
    html = client.get(f"/videos?q={title.split()[1]}").text
    assert f'data-video-id="{v}"' in html
    h.exec(f"UPDATE videos SET status = 'producing' WHERE id = {v}; UPDATE videos SET status = 'failed' WHERE id = {v};")
    stopped = client.get("/videos?stopped=1").text
    assert f'data-video-id="{v}"' in stopped and 'aria-label="Select video' in stopped
