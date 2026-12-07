"""T102: a video is uploaded once - re-running a published video does nothing, an exhausted quota defers and
notifies, and repeated retries after a lost answer keep one upload (BR-1301, AC-1301). The adoption of a
lost upload and the wrong-channel refusal are in test_publishing.py."""

from __future__ import annotations

from tests.e2e.test_publishing import decide, publication, resume, reviewable, status, uploads
from tests.e2e.test_scheduling import advance, runs


def test_published_video_is_never_uploaded_again(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    advance(h, v)
    assert status(h, v) == "published", runs(h, v)
    assert advance(h, v)["stopped_because"] == "not_runnable"
    assert len(uploads(h, v)) == 1


def test_exhausted_quota_defers_and_notifies(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    cost = h.val("SELECT unit_cost FROM provider_quotas WHERE provider = 'youtube' AND method = 'videos.insert'")
    h.exec("UPDATE provider_quotas SET unit_cost = daily_limit + 1 WHERE provider = 'youtube' AND method = 'videos.insert';")
    try:
        assert advance(h, v)["stopped_because"] == "stage_waiting", runs(h, v)
    finally:
        h.exec(f"UPDATE provider_quotas SET unit_cost = {cost} WHERE provider = 'youtube' AND method = 'videos.insert';")
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {v} AND type = 'notification_sent' AND data ->> 'kind' = 'upload_deferred'") == 1
    assert uploads(h, v) == []
    resume(h, v)
    assert status(h, v) == "published" and len(uploads(h, v)) == 1


def test_several_lost_answers_still_leave_one_upload(h, stack):
    v = reviewable(h)
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    with h.setting("mock_youtube", {"upload": "crash_after_create"}):
        advance(h, v)
        h.exec(f"UPDATE videos SET next_attempt_at = NULL WHERE id = {v};")
        advance(h, v)  # finds the earlier upload instead of sending again
    assert status(h, v) == "published", runs(h, v)
    assert len(uploads(h, v)) == 1 and publication(h, v)["youtube_video_id"] == uploads(h, v)[0]["id"]
