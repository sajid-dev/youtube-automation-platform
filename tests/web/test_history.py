"""T120: production history and workflow monitoring match the database (FR-1607, FR-1709, AC-1704)."""

from __future__ import annotations

import re

from tests.web.conftest import sql_json


def _ids(html: str, attr: str) -> set[int]:
    return {int(x) for x in re.findall(rf'{attr}="(\d+)"', html)}


def test_video_page_matches_its_records(client, db, fixture):
    vid = fixture["video"]
    html = client.get(f"/videos/{vid}").text
    runs = sql_json(db, f"SELECT id, stage, attempt, status, error_code, n8n_execution_id FROM stage_runs WHERE video_id = {vid}")
    assert _ids(html, "data-stage-run-id") == {r["id"] for r in runs} == set(fixture["runs"])
    assert "llm_timeout" in html and "Provider timed out" in html and "9102" in html and "9103" in html
    costs = sql_json(db, f"SELECT id FROM cost_entries WHERE video_id = {vid}")
    assert _ids(html, "data-cost-entry-id") == {c["id"] for c in costs}
    assert "$0.08" in html and "$0.10" in html
    events = sql_json(db, f"SELECT id FROM events WHERE video_id = {vid}")
    assert _ids(html, "data-event-id") == {e["id"] for e in events}
    assert 'data-testid="publication"' in html and "queued" in html
    assert f"exec-{fixture['tag']}" in html  # lease holder


def test_void_approvals_are_marked(client, db, fixture):
    html = client.get(f"/videos/{fixture['video2']}").text
    rows = sql_json(db, f"SELECT id, is_void FROM approvals WHERE video_id = {fixture['video2']} ORDER BY id")
    assert _ids(html, "data-approval-id") == {r["id"] for r in rows}
    void_id = next(r["id"] for r in rows if r["is_void"])
    assert re.search(rf'<tr class="void" data-approval-id="{void_id}"', html)
    assert "void (content changed)" in html and "approve keep private" in html


def test_retry_and_abandon_only_for_recoverable_statuses(client, fixture):
    assert "Retry" in client.get(f"/videos/{fixture['video3']}").text
    assert "Abandon" in client.get(f"/videos/{fixture['video3']}").text
    for vid in (fixture["video"], fixture["video2"]):
        html = client.get(f"/videos/{vid}").text
        assert ">Retry<" not in html and ">Abandon<" not in html


def test_execution_links_use_stage_workflows(client, db, fixture):
    old = db.run("SELECT value FROM settings WHERE key = 'stage_workflows'")
    db.run("UPDATE settings SET value = '{\"script_write\": \"StageScriptW0001\"}' WHERE key = 'stage_workflows'")
    try:
        html = client.get(f"/videos/{fixture['video']}").text
        assert 'href="http://localhost:5679/workflow/StageScriptW0001/executions/9102"' in html
        assert 'href="http://localhost:5679/workflow/StageScriptW0001/executions/9103"' in html
        assert "/executions/9101" not in html  # research has no known workflow: ID shown without a link
    finally:
        db.run(f"UPDATE settings SET value = '{old}' WHERE key = 'stage_workflows'")


def test_video_list_filters_stay_inside_one_channel(client, db, fixture):
    mine = _ids(client.get(f"/videos?channel={fixture['channel']}").text, "data-video-id")
    expected = {r["id"] for r in sql_json(db, f"SELECT id FROM videos WHERE channel_id = {fixture['channel']}")}
    assert mine == expected and {fixture["video"], fixture["video2"], fixture["video3"]} <= mine
    assert _ids(client.get(f"/videos?channel={fixture['other']}").text, "data-video-id") == set()
    failed = _ids(client.get(f"/videos?channel={fixture['channel']}&status=failed").text, "data-video-id")
    assert failed == {fixture["video3"]}
    shorts = _ids(client.get(f"/videos?channel={fixture['channel']}&format=long").text, "data-video-id")
    assert shorts == {fixture["video2"]}
    # Malformed filters are ignored, never passed on.
    assert client.get("/videos?channel=1%20OR%201=1&status=x'--&date=nope").status == 200


def test_video_pages_have_no_inline_styles(client, fixture):
    for path in ("/videos", f"/videos/{fixture['video']}"):
        assert "style=" not in client.get(path).text  # the CSP drops them


def test_status_chips_keep_the_other_filters(client, fixture):
    html = client.get(f"/videos?channel={fixture['channel']}&format=short&q=a&stopped=1&page=2").text
    chip = f'href="/videos?q=a&amp;channel={fixture["channel"]}&amp;status=failed&amp;format=short&amp;stopped=1"'
    assert chip in html


def test_story_state_filters_match_story_state(client, fixture):
    def rows(query):
        html = client.get(f"/stories?channel={fixture['channel']}{query}").text
        return re.findall(r'data-video-id="(\d+)" data-state="(\w+)"', html)

    everything, filtered = rows(""), []
    for state in ("waiting_approval", "writing", "stopped", "approved", "rejected"):
        found = rows(f"&state={state}")
        assert {s for _, s in found} <= {state}  # data-state is storyState()
        filtered += found
    assert sorted(filtered) == sorted(everything)


def test_monitor_shows_running_leases_and_failures(client, fixture):
    html = client.get("/monitor").text
    running, failed = fixture["runs"][2], fixture["runs"][1]
    assert f'data-stage-run-id="{running}"' in html and f'data-stage-run-id="{failed}"' in html
    assert f'data-video-id="{fixture["video"]}"' in html and f"exec-{fixture['tag']}" in html


def test_unknown_videos_are_404(client):
    assert client.get("/videos/999999999").status == 404
    assert client.get("/videos/abc").status == 404
    assert client.get("/videos/999999999/content").status == 404
