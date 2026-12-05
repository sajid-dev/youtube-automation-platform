"""T129: web integration - database role, orchestrator write path and outage, channel isolation, approval
enforcement, status updates and unchanged workflows (AC-1701-AC-1704)."""

from __future__ import annotations

import contextlib
import json
import subprocess
import time
import uuid

import pytest

from tests.conftest import ROOT, TEST_COMPOSE
from tests.db.conftest import DbError
from tests.e2e.conftest import Harness
from tests.e2e.test_publishing import hashes, reviewable, status
from tests.e2e.test_scheduling import advance, food_channel
from tests.web.conftest import wait_web_healthy


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


@contextlib.contextmanager
def stopped(service: str):
    subprocess.run([*TEST_COMPOSE, "stop", service], check=True, capture_output=True, timeout=120)
    try:
        yield
    finally:
        subprocess.run([*TEST_COMPOSE, "up", "-d", "--wait", "--no-deps", service], check=True, capture_output=True, timeout=300)


def test_web_reads_as_the_read_only_role(h, client):
    assert client.get("/").status == 200
    users = h.q("SELECT DISTINCT usename::text AS u FROM pg_stat_activity WHERE application_name = 'ytauto-web'")
    assert [r["u"] for r in users] == [h.db.env["WEB_DB_USER"]]


@pytest.mark.parametrize("table", ["approvals", "videos", "publications"])
def test_web_role_cannot_write_decisions_or_videos(db, table):
    with pytest.raises(DbError) as err:
        db.run(f"BEGIN READ WRITE; DELETE FROM {table} WHERE false; ROLLBACK;",
               user=db.env["WEB_DB_USER"], password=db.env["WEB_DB_PASSWORD"])
    assert "permission denied" in str(err.value)


def test_channel_pages_show_only_their_own_videos(h, client):
    a, b = h.active_channel(), h.active_channel()
    va, vb = reviewable(h, a), reviewable(h, b)
    page = client.get(f"/channels/{a['id']}").text
    assert f"/videos/{va}" in page and f"/videos/{vb}" not in page
    review = client.get(f"/review/videos/{va}").text
    assert a["display_name"] in review and b["display_name"] not in review


def test_produce_now_creates_a_video_only_on_that_channel(h, client):
    a, b = food_channel(h), food_channel(h)
    before = h.val(f"SELECT count(*) FROM videos WHERE channel_id = {b['id']}")
    r = client.post("/api/actions", {"action": "produce_now", "subject_id": a["id"], "format": "short"})
    assert r.status in (202, 409), r.text  # 409 when today's mix is already full
    if r.status == 202:
        assert h.val(f"SELECT channel_id FROM videos WHERE id = {r.json()['video_id']}") == a["id"]
    assert h.val(f"SELECT count(*) FROM videos WHERE channel_id = {b['id']}") == before


def test_decision_on_an_undecidable_video_changes_nothing(h, client):
    v = reviewable(h)
    shown = hashes(h, v)
    h.exec(f"UPDATE videos SET status = 'rejected' WHERE id = {v};")
    r = client.post("/api/decisions", {"subject_type": "video", "subject_id": v, "decision": "approve_publish_now",
                                       "contains_synthetic_media": True, **shown})
    assert r.status == 409 and r.json()["code"] == "not_pending", r.text
    assert h.val(f"SELECT count(*) FROM approvals WHERE video_id = {v}") == 0


def test_voided_approval_is_still_refused_by_publishing(h, client):
    v = reviewable(h)
    r = client.post("/api/decisions", {"subject_type": "video", "subject_id": v, "decision": "approve_publish_now",
                                       "contains_synthetic_media": True, **hashes(h, v)})
    assert r.status == 200, r.text
    with h.setting("mock_youtube", {"processing": "pending"}):
        advance(h, v)
    h.exec(f"UPDATE approvals SET is_void = true WHERE video_id = {v};"
           f"UPDATE stage_runs SET poll_after = now() - interval '1 second' WHERE video_id = {v} AND status = 'waiting';")
    advance(h, v)
    assert status(h, v) == "failed"
    assert h.val(f"SELECT privacy FROM publications WHERE video_id = {v}") == "private"


def test_every_write_route_reaches_n8n_and_leaves_an_event(h, client):
    """Decisions, actions and settings each go through their ui- webhook and record data.source = web."""
    v = reviewable(h)
    ch = h.active_channel()
    before = int(h.val("SELECT coalesce(max(id), 0) FROM events"))
    calls = [("/api/decisions", {"subject_type": "video", "subject_id": v, "decision": "approve_keep_private",
                                 "contains_synthetic_media": True, **hashes(h, v)}),
             ("/api/actions", {"action": "pause_channel", "subject_id": ch["id"]}),
             ("/api/settings", {"kind": "settings", "changes": {"daily_total": 3}})]
    for path, body in calls:
        r = client.post(path, body)
        assert r.status == 200, (path, r.text)
    kinds = h.q(f"SELECT type FROM events WHERE id > {before} AND data ->> 'source' = 'web' ORDER BY id")
    assert [k["type"] for k in kinds] == ["operator_action", "operator_action", "settings_changed"]


def test_imported_workflows_match_the_repository(stack, tmp_path):
    """Regression: what runs in n8n has the repository's nodes and wiring (templates and test helpers aside)."""
    subprocess.run(["sh", str(ROOT / "scripts" / "export-workflows.sh"), "--test", "--dest", str(tmp_path)],
                   check=True, capture_output=True, timeout=600)

    def shape(path):
        w = json.loads(path.read_text())
        return sorted((n["name"], n["type"]) for n in w["nodes"]), w["connections"]

    for layer in ("main", "stage", "cap", "int", "ops", "ui"):
        for source in sorted((ROOT / "workflows" / layer).glob("*.json")):
            exported = tmp_path / layer / source.name
            assert exported.is_file(), f"{layer}/{source.name} is not in n8n"
            assert shape(exported) == shape(source), f"{layer}/{source.name} differs"


def test_stage_outcomes_show_on_the_next_request(h, client):
    v = reviewable(h)
    marker = f"probe-{uuid.uuid4().hex[:8]}"
    h.exec(f"SELECT log_event('info', 'operator_action', (SELECT channel_id FROM videos WHERE id = {v}), {v}, NULL, '{marker}', '{{}}');")
    assert marker in client.get(f"/videos/{v}").text


def test_orchestrator_outage_changes_nothing(h, client):
    v = reviewable(h)
    shown = hashes(h, v)
    with stopped("n8n"):
        r = client.post("/api/decisions", {"subject_type": "video", "subject_id": v, "decision": "approve_publish_now",
                                           "contains_synthetic_media": True, **shown})
        assert r.status == 503 and r.json()["code"] == "orchestrator_unavailable", r.text
    assert status(h, v) == "ready_for_review"


def test_database_outage_gives_a_generic_error_and_recovers(client):
    with stopped("postgres"):
        r = client.get("/videos")
        assert r.status >= 500 or "error" in r.text.lower()
        assert "ECONNREFUSED" not in r.text and "password" not in r.text.lower()
        assert client.get("/api/health").status == 200
    wait_web_healthy()
    for _ in range(30):
        if client.get("/videos").status == 200:
            return
        time.sleep(2)
    pytest.fail("pages did not recover after the database came back")
