"""T093: the approval gate and publishing in the test stack with the mock channel adapter (US3 acceptance
scenarios 1-4, quickstart V5-V7, the Milestone 6 checkpoint).

Most cases start from a video made reviewable directly (small stand-in files stored in mock Drive), so each
takes seconds; one case produces a real Short first. The mock adapter keeps what was uploaded in
settings.mock_youtube_state, and settings.mock_youtube selects failures.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid

from tests.conftest import compliance_pass_sql
from tests.e2e.conftest import N8N
from tests.e2e.test_production_m5 import produce
from tests.e2e.test_scheduling import advance, due_video, food_channel, runs

DECISION_URL = N8N + "/webhook/ui/decision"
FILES = [("final_video", "final_video.mp4"), ("metadata", "metadata.json"), ("captions_srt", "captions.srt"),
         ("thumbnail", "thumbnail-9x16.png")]


def reviewable(h, ch: dict | None = None) -> int:
    """A Short in ready_for_review with the files the upload needs, stored in mock Drive."""
    ch = ch or h.active_channel()
    title = f"Why bread browns {uuid.uuid4().hex[:6]}"
    v = h.video(ch["id"], title)
    work = h.val(f"SELECT video_work_dir({v})")
    meta = {"schema_version": 1, "title": title, "description": "About the Maillard reaction.", "tags": ["bread"],
            "hashtags": ["#Shorts"], "category_id": "27", "default_language": "en", "made_for_kids": False,
            "contains_synthetic_media": True}
    content = {"final_video.mp4": f"stand-in video {title}".encode(), "metadata.json": json.dumps(meta).encode(),
               "captions.srt": b"1\n00:00:00,000 --> 00:00:01,000\nBread\n", "thumbnail-9x16.png": b"\x89PNG stand-in"}
    for asset_type, rel in FILES:
        h.work_file(f"{work}/{rel}", content[rel])
        out = h.one("drive_file", {"operation": "store", "channel_id": ch["id"], "video_id": v, "asset_type": asset_type,
                                   "relative_path": rel})
        assert out["ok"] is True, out
    h.exec(f"UPDATE assets SET duration_ms = 48000 WHERE video_id = {v} AND relative_path = 'final_video.mp4';"
           f"UPDATE videos SET status = 'producing', title = '{title}' WHERE id = {v};"
           f"UPDATE videos SET status = 'ready_for_review', current_stage = 'upload' WHERE id = {v};"
           + compliance_pass_sql(v))
    return v


def hashes(h, v: int) -> dict:
    return h.q(f"SELECT video_sha256, metadata_sha256 FROM video_review_hashes({v})")[0]


def decide(stack, h, v: int, decision: str, **extra) -> tuple[int, dict]:
    body = {"subject_type": "video", "subject_id": v, "decision": decision, **hashes(h, v), **extra}
    if decision != "reject":
        body.setdefault("contains_synthetic_media", True)
    req = urllib.request.Request(DECISION_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Ytauto-Key": stack.env["WEB_N8N_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode())


def publication(h, v: int) -> dict | None:
    rows = h.q(f"""SELECT status::text AS status, privacy, youtube_video_id, youtube_url, publish_at, captions_uploaded,
                          thumbnail_applied, last_error FROM publications WHERE video_id = {v}""")
    return rows[0] if rows else None


def uploads(h, v: int) -> list[dict]:
    """The mock channel's uploads carrying this video's title."""
    return [r["video"] for r in h.q(f"""
        SELECT x.value AS video FROM settings s, jsonb_each(s.value -> 'videos') x
         WHERE s.key = 'mock_youtube_state' AND x.value ->> 'title' = (SELECT title FROM videos WHERE id = {v})""")]


def status(h, v: int) -> str:
    return h.val(f"SELECT status::text FROM videos WHERE id = {v}")


def outputs(h, v: int, stage: str) -> dict:
    return h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {v} AND stage = '{stage}' ORDER BY id DESC LIMIT 1")[0]["outputs"]


def resume(h, v: int) -> dict:
    h.exec(f"UPDATE stage_runs SET poll_after = now() - interval '1 second' WHERE video_id = {v} AND status = 'waiting';"
           f"UPDATE videos SET next_attempt_at = NULL WHERE id = {v};")
    return advance(h, v)


# ---- checkpoint --------------------------------------------------------------------------------
def test_produced_short_is_published_to_its_own_channel(h, stack):
    ch = food_channel(h)
    v = due_video(h, ch, "short")
    assert produce(h, v)["status"] == "ready_for_review", runs(h, v)
    assert decide(stack, h, v, "approve_publish_now")[0] == 200
    out = advance(h, v)
    assert out["status"] == "published", (out, runs(h, v))
    assert runs(h, v)[-2:] == ["upload:succeeded", "publish:succeeded"]
    p = publication(h, v)
    assert p["status"] == "public" and p["captions_uploaded"] and p["thumbnail_applied"] and p["youtube_url"]
    [video] = uploads(h, v)
    assert video["channel"] == ch["youtube_channel_id"] and video["id"] == p["youtube_video_id"]


# ---- the three choices and rejection -----------------------------------------------------------
def test_publish_now_uploads_private_then_makes_public(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_publish_now")[0] == 200
    assert advance(h, v)["status"] == "published", runs(h, v)
    [video] = uploads(h, v)
    assert video["sent_status"]["privacyStatus"] == "private" and "publishAt" not in video["sent_status"]
    assert video["sent_status"]["containsSyntheticMedia"] is True and video["sent_status"]["selfDeclaredMadeForKids"] is False
    assert [u["privacyStatus"] for u in video["updates"]] == ["public"]
    history = h.q(f"SELECT data ->> 'status' AS s FROM events WHERE video_id = {v} AND type = 'publication_status' ORDER BY id")
    assert [r["s"] for r in history] == ["uploading", "processing", "public"]
    assert outputs(h, v, "publish")["publication_status"] == "public"


def test_scheduled_publishing_sets_the_time_only_after_processing(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_publish_at", publish_at="2099-06-01T10:00")[0] == 200
    assert advance(h, v)["status"] == "published", runs(h, v)
    [video] = uploads(h, v)
    assert "publishAt" not in video["sent_status"]
    assert video["updates"][-1]["privacyStatus"] == "private" and video["updates"][-1]["publishAt"].startswith("2099-0")
    p = publication(h, v)
    assert p["status"] == "scheduled" and p["privacy"] == "private" and p["publish_at"]


def test_keep_private_changes_nothing_on_youtube(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    assert advance(h, v)["status"] == "published", runs(h, v)
    assert uploads(h, v)[0]["updates"] == [] and publication(h, v)["status"] == "private"


def test_rejected_video_is_never_uploaded(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "reject", reason="The picture does not match")[0] == 200
    assert advance(h, v)["stopped_because"] == "not_runnable"
    assert status(h, v) == "rejected" and publication(h, v) is None and uploads(h, v) == []
    assert h.val(f"SELECT t.rejection_reason FROM videos v JOIN topics t ON t.id = v.topic_id WHERE v.id = {v}") == "The picture does not match"


# ---- the approval gate -------------------------------------------------------------------------
def test_no_upload_without_approval(h):
    v = reviewable(h)
    assert advance(h, v)["stopped_because"] == "not_runnable"  # SC-002
    assert publication(h, v) is None and uploads(h, v) == []


def test_stale_hash_records_nothing(h, stack):
    v = reviewable(h)
    code, body = decide(stack, h, v, "approve_publish_now", video_sha256="0" * 64)
    assert code == 409 and body["code"] == "hash_mismatch", body
    assert h.val(f"SELECT count(*) FROM approvals WHERE video_id = {v}") == 0 and status(h, v) == "ready_for_review"


def test_metadata_changed_after_approval_returns_the_video_to_review(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_publish_now")[0] == 200
    work = h.val(f"SELECT video_work_dir({v})")
    h.work_file(f"{work}/metadata.json", b'{"title": "changed"}')
    assert h.one("drive_file", {"operation": "store", "video_id": v, "asset_type": "metadata", "relative_path": "metadata.json"})["ok"]
    assert status(h, v) == "ready_for_review"  # quickstart V5
    assert h.val(f"SELECT bool_and(is_void) FROM approvals WHERE video_id = {v}") is True
    assert advance(h, v)["stopped_because"] == "not_runnable" and uploads(h, v) == []


def test_change_during_processing_blocks_the_privacy_change(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_publish_now")[0] == 200
    with h.setting("mock_youtube", {"processing": "pending"}):
        assert advance(h, v)["stopped_because"] == "stage_waiting", runs(h, v)
    h.exec(f"UPDATE assets SET sha256 = repeat('2', 64), version = version + 1 WHERE video_id = {v} AND asset_type = 'metadata';")
    resume(h, v)
    assert status(h, v) == "failed" and uploads(h, v)[0]["updates"] == []  # BR-1302
    p = publication(h, v)
    assert p["status"] == "failed" and "approval_invalid" in p["last_error"]


def test_working_copy_that_differs_is_restored_from_drive(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    work = h.val(f"SELECT video_work_dir({v})")
    h.remove_work_file(f"{work}/final_video.mp4")
    assert advance(h, v)["status"] == "published", runs(h, v)


# ---- channel and duplicate protection ----------------------------------------------------------
def test_wrong_channel_uploads_nothing(h, stack):
    ch = h.active_channel()
    v = reviewable(h, ch)
    assert decide(stack, h, v, "approve_publish_now")[0] == 200
    with h.setting("mock_youtube", {"authenticated_channel_ids": {ch["youtube_channel_id"]: "UCsomeoneelse0000000000"}}):
        advance(h, v)
    assert status(h, v) == "failed" and uploads(h, v) == [] and publication(h, v) is None  # quickstart V6, AC-202
    assert h.val(f"SELECT error_code FROM stage_runs WHERE video_id = {v} AND stage = 'upload'") == "channel_mismatch"


def test_lost_upload_answer_adopts_the_existing_upload(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_publish_now")[0] == 200
    with h.setting("mock_youtube", {"upload": "crash_after_create"}):
        advance(h, v)
    assert len(uploads(h, v)) == 1 and publication(h, v)["youtube_video_id"] is None
    h.exec(f"UPDATE videos SET next_attempt_at = NULL WHERE id = {v};")
    assert advance(h, v)["status"] == "published", runs(h, v)  # quickstart V7
    assert len(uploads(h, v)) == 1 and outputs(h, v, "upload")["adopted"] is True


def test_short_thumbnail_refusal_is_tolerated(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    with h.setting("mock_youtube", {"thumbnail": "fail"}):
        assert advance(h, v)["status"] == "published", runs(h, v)
    p = publication(h, v)
    assert p["captions_uploaded"] is True and p["thumbnail_applied"] is False
    assert outputs(h, v, "upload")["thumbnail_error"]


def test_used_up_upload_quota_waits_instead_of_failing(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    cost = h.val("SELECT unit_cost FROM provider_quotas WHERE provider = 'youtube' AND method = 'videos.insert'")
    h.exec("UPDATE provider_quotas SET unit_cost = daily_limit + 1 WHERE provider = 'youtube' AND method = 'videos.insert';")
    try:
        assert advance(h, v)["stopped_because"] == "stage_waiting", runs(h, v)
    finally:
        h.exec(f"UPDATE provider_quotas SET unit_cost = {cost} WHERE provider = 'youtube' AND method = 'videos.insert';")
    assert status(h, v) == "publishing" and uploads(h, v) == []
    assert resume(h, v)["status"] == "published", runs(h, v)
