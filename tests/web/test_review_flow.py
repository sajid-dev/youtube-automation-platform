"""T124: the review path through the web application against the mock adapter (US8 scenarios 1-3, AC-1702)."""

from __future__ import annotations

import pytest

from tests.e2e.conftest import Harness
from tests.e2e.test_publishing import decide, hashes, publication, reviewable, status
from tests.e2e.test_scheduling import advance


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


def web_body(h, v: int, decision: str, **extra) -> dict:
    body = {"subject_type": "video", "subject_id": v, "decision": decision, "contains_synthetic_media": True, **hashes(h, v)}
    body.update(extra)
    return body


def approval(h, v: int) -> list[dict]:
    return h.q(f"""SELECT decision::text AS decision, reviewer, contains_synthetic_media AS synthetic, is_void
                     FROM approvals WHERE video_id = {v} ORDER BY id""")


def test_review_page_shows_the_package_and_the_hashes(h, client):
    v = reviewable(h)
    page = client.get(f"/review/videos/{v}")
    assert page.status == 200
    shown = hashes(h, v)
    for text in (shown["video_sha256"], shown["metadata_sha256"], 'data-testid="preview"', 'data-testid="review-metadata"',
                 "About the Maillard reaction."):
        assert text in page.text, text
    assert f"/review/videos/{v}" in client.get("/review").text


def test_web_decision_matches_the_webhook_and_leads_to_a_private_upload(h, client, stack):
    a, b = reviewable(h), reviewable(h)
    via_web = client.post("/api/decisions", web_body(h, a, "approve_keep_private"))
    direct = decide(stack, h, b, "approve_keep_private")
    assert via_web.status == direct[0] == 200, (via_web.text, direct)
    assert via_web.json()["status"] == direct[1]["status"] == "approved"
    assert approval(h, a) == approval(h, b) and len(approval(h, a)) == 1
    assert advance(h, a)["status"] == "published"
    assert publication(h, a)["status"] == "private"
    video_page = client.get(f"/videos/{a}").text
    assert publication(h, a)["youtube_url"] in video_page
    assert f'data-video-id="{a}"' in client.get("/").text  # recent publications


def test_stale_hashes_are_refused(h, client):
    v = reviewable(h)
    r = client.post("/api/decisions", web_body(h, v, "approve_publish_now", video_sha256="0" * 64))
    assert r.status == 409 and r.json()["code"] == "hash_mismatch", r.text
    assert approval(h, v) == [] and status(h, v) == "ready_for_review"


def test_rejection_is_stored_on_the_topic(h, client):
    v = reviewable(h)
    r = client.post("/api/decisions", web_body(h, v, "reject", reason="Sources are too thin"))
    assert r.status == 200, r.text
    assert h.val(f"SELECT t.rejection_reason FROM videos v JOIN topics t ON t.id = v.topic_id WHERE v.id = {v}") == "Sources are too thin"


def test_decisions_need_a_session_and_the_app_origin(h, anon, client):
    v = reviewable(h)
    assert anon.post("/api/decisions", web_body(h, v, "approve_publish_now")).status == 401
    foreign = client.post("/api/decisions", web_body(h, v, "approve_publish_now"), origin="http://evil.example.org")
    assert foreign.status == 403
    assert approval(h, v) == [] and status(h, v) == "ready_for_review"


def test_content_check_is_shown_as_text_and_blocks_approval(h, client, anon):
    v = reviewable(h)
    h.exec(f"""WITH r AS (INSERT INTO stage_runs (video_id, stage, attempt, status) VALUES ({v}, 'compliance', 2, 'succeeded') RETURNING id)
        INSERT INTO compliance_checks (video_id, channel_id, stage_run_id, verdict, round, findings, video_sha256, metadata_sha256,
                                       thumbnail_sha256s, prompt_version, model)
        SELECT v.id, v.channel_id, r.id, 'fail', 1, '[{{"category": "link", "target": "description", "detail": "<b>Blocked</b> link.",
               "fix": "Remove it.", "url": "https://bit.ly/abc"}}]', h.video_sha256, h.metadata_sha256, compliance_thumbnails(v.id), '1', 'mock'
          FROM r, videos v, video_review_hashes(v.id) h WHERE v.id = {v};""")
    page = client.get(f"/review/videos/{v}").text
    assert "Did not pass" in page and "&lt;b&gt;Blocked&lt;/b&gt; link." in page and "https://bit.ly/abc" in page
    assert 'href="https://bit.ly' not in page
    r = client.post("/api/decisions", web_body(h, v, "approve_publish_now"))
    assert r.status == 422 and r.json()["code"] == "compliance_missing", r.text
    assert approval(h, v) == [] and status(h, v) == "ready_for_review"
    assert "bit.ly" not in anon.get(f"/review/videos/{v}").text
