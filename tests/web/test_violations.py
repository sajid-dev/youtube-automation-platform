"""Spec 029: violation reports through the web application."""

from __future__ import annotations

import pytest

from tests.e2e.conftest import Harness
from tests.e2e.test_publishing import reviewable


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


def uploaded(h) -> int:
    v = reviewable(h)
    h.exec(f"""INSERT INTO publications (video_id, channel_id, youtube_video_id)
               SELECT id, channel_id, 'yt-web-{v}' FROM videos WHERE id = {v};""")
    return v


def body(v: int) -> dict:
    return {"action": "report", "video_id": v, "violation_type": "strike", "notice": "Your video broke a rule."}


def count(h, v: int) -> int:
    return int(h.val(f"SELECT count(*) FROM violation_reports WHERE video_id = {v}"))


def test_reporting_needs_a_session_and_the_app_origin(h, anon, client):
    v = uploaded(h)
    assert anon.post("/api/violations", body(v)).status == 401
    assert client.post("/api/violations", body(v), origin="http://evil.example.org").status == 403
    assert count(h, v) == 0
    r = client.post("/api/violations", body(v))
    assert r.status == 202 and r.json()["report_id"], r.text
    assert count(h, v) == 1


def test_a_report_is_shown_as_text(h, client):
    v = uploaded(h)
    h.exec(f"""INSERT INTO violation_reports (video_id, channel_id, violation_type, notice, status, report, reported_by)
               SELECT id, channel_id, 'strike', 'A <b>bold</b> notice.', 'ready', '{{"issue": "<i>Issue</i>", "reasons": [],
                 "policies": [], "corrections": [], "similar": []}}', 'operator' FROM videos WHERE id = {v};""")
    page = client.get(f"/videos/{v}").text
    assert 'data-testid="violations"' in page and "&lt;i&gt;Issue&lt;/i&gt;" in page and "<b>bold</b>" not in page


def test_a_lesson_is_approved_edited_and_turned_off(h, client):
    v = uploaded(h)
    h.exec(f"""WITH r AS (INSERT INTO violation_reports (video_id, channel_id, violation_type, notice, status, report, reported_by)
                  SELECT id, channel_id, 'strike', 'A notice long enough.', 'ready', '{{"issue": "i", "reasons": [], "policies": [],
                  "corrections": [], "similar": []}}', 'operator' FROM videos WHERE id = {v} RETURNING id, channel_id)
              INSERT INTO violation_lessons (report_id, channel_id, text) SELECT id, channel_id, 'A proposed lesson text.' FROM r;""")
    lesson = h.val(f"""SELECT l.id FROM violation_lessons l JOIN violation_reports r ON r.id = l.report_id WHERE r.video_id = {v}""")
    state = f"SELECT status, text, channel_id IS NULL AS everywhere, decided_by FROM violation_lessons WHERE id = {lesson}"
    base = {"action": "decide_lesson", "lesson_id": lesson}
    r = client.post("/api/violations", {**base, "decision": "approve", "text": "An edited lesson text.", "scope": "all"})
    assert r.status == 200, r.text
    assert h.q(state)[0] == {"status": "approved", "text": "An edited lesson text.", "everywhere": True, "decided_by": "operator"}
    assert client.post("/api/violations", {**base, "decision": "reject"}).status == 200
    assert h.q(state)[0]["status"] == "rejected"
