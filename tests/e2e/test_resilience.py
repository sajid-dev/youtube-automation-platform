"""T101: failures the system must survive in the test stack - n8n killed mid-stage (quickstart V4), the
renderer restarted mid-job, Drive unavailable, repeated triggers, permanent failures, undelivered mail,
retry from the web, and housekeeping (US5, AC-1601, AC-1602, SC-006)."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

from tests.conftest import TEST_COMPOSE, run
from tests.e2e.conftest import N8N
from tests.e2e.test_production_m5 import produce
from tests.e2e.test_scheduling import advance, due_video, food_channel, only_videos, runs

HOUSEKEEPING = "OpsHousekeeping1"
TICK = "MainProdTick0001"


def compose(*args: str, timeout: int = 600) -> None:
    run([*TEST_COMPOSE, *args], timeout=timeout)


def paid(h, v: int, stage: str) -> int:
    return h.val(f"""SELECT count(*) FROM cost_entries c JOIN stage_runs s ON s.id = c.stage_run_id
                      WHERE c.video_id = {v} AND s.stage = '{stage}' AND c.status <> 'released'""")


def test_n8n_killed_mid_stage_resumes_without_paying_twice(h):
    ch = food_channel(h)
    v = due_video(h, ch, "short")
    with h.stages(until="video_clips"):
        produce(h, v)
    images = paid(h, v, "images")

    def doomed():
        try:
            advance(h, v)
        except Exception:  # noqa: BLE001 - the connection dies with n8n
            pass

    with h.setting("mock_media", {"tts": "very_slow"}):
        worker = threading.Thread(target=doomed)
        worker.start()
        h.wait_for(f"SELECT 1 FROM stage_runs WHERE video_id = {v} AND stage = 'voiceover' AND status = 'running'", timeout=60)
        compose("kill", "n8n")
        compose("up", "-d", "--wait", "--no-deps", "n8n")
        worker.join(timeout=120)
    h.exec(f"UPDATE videos SET lease_owner = NULL, lease_expires_at = NULL, next_attempt_at = NULL WHERE id = {v};")
    with h.stages(until="voiceover"):
        advance(h, v)
    states = runs(h, v)
    assert "voiceover:failed" in states and "voiceover:succeeded" in states, states
    assert paid(h, v, "images") == images and states.count("images:succeeded") == 1  # AC-1601


def test_renderer_restart_mid_job_is_retried(h):
    ch = food_channel(h)
    v = due_video(h, ch, "short")
    with h.stages(until="metadata"):
        produce(h, v)
    assert advance(h, v)["stopped_because"] == "stage_waiting", runs(h, v)
    compose("restart", "renderer")
    compose("up", "-d", "--wait", "--no-deps", "renderer")
    h.exec(f"UPDATE stage_runs SET poll_after = now() - interval '1 second' WHERE video_id = {v} AND status = 'waiting';")
    with h.setting("retry_base_seconds", 1):
        assert produce(h, v)["status"] == "ready_for_review", runs(h, v)


def test_drive_outage_is_retried_with_backoff(h):
    ch = food_channel(h)
    v = due_video(h, ch, "short")
    with h.stages(until="storyboard"):
        produce(h, v)
    with h.drive_mode("mock_unavailable"), h.stages(until="images"):
        advance(h, v)
    assert h.val(f"SELECT status::text FROM videos WHERE id = {v}") == "producing"
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {v} AND type = 'stage_retry_scheduled' AND stage = 'images'") == 1
    assert h.val(f"SELECT next_attempt_at > now() FROM videos WHERE id = {v}") is True
    with h.stages(until="images"):
        advance(h, v)
    assert runs(h, v)[-1] == "images:succeeded", runs(h, v)


def test_permanent_failure_is_notified_and_can_be_retried_from_the_web(h, stack):
    ch = food_channel(h)
    v = due_video(h, ch, "short")
    with h.stages(until="storyboard"):
        produce(h, v)
    with h.setting("mock_media", {"image": "refuse"}), h.stages(until="images"):
        advance(h, v)
    assert h.val(f"SELECT status::text FROM videos WHERE id = {v}") == "failed", runs(h, v)
    lag = h.val(f"""SELECT extract(epoch FROM max(n.occurred_at) - max(f.occurred_at)) FROM events f, events n
                     WHERE f.video_id = {v} AND f.type = 'video_failed' AND n.video_id = {v} AND n.type = 'notification_sent'""")
    assert lag is not None and float(lag) < 300  # SC-011
    req = urllib.request.Request(N8N + "/webhook/ui/action", data=json.dumps({"action": "retry_video", "subject_id": v}).encode(),
                                 method="POST", headers={"Content-Type": "application/json", "X-Ytauto-Key": stack.env["WEB_N8N_API_KEY"]})
    with urllib.request.urlopen(req, timeout=60) as resp:
        assert resp.status == 202 and json.loads(resp.read())["status"] == "producing"
    with h.stages(until="images"):
        advance(h, v)
    assert runs(h, v)[-1] == "images:succeeded", runs(h, v)


def test_two_ticks_never_run_a_video_twice(h):
    ch = food_channel(h)
    v = due_video(h, ch, "short")
    with only_videos(h, [v]), h.stages(until="research"):
        out: list = []
        workers = [threading.Thread(target=lambda: out.append(h.one(TICK, {"skip_plan": True, "wait": True}))) for _ in range(2)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(timeout=300)
    assert sum(v in o["claimed"] for o in out) == 1, out  # US5 scenario 3
    assert h.val(f"SELECT count(*) FROM stage_runs WHERE video_id = {v} AND stage = 'topic_select'") == 1


def test_undelivered_mail_is_kept_and_sent_by_housekeeping(h):
    subject = f"probe {time.time_ns()}"
    with h.setting("integration_modes", {"drive": "mock", "youtube": "mock", "notify": "email"}):
        out = h.one("notify", {"subject": subject, "body_text": "b", "kind": "cost_warning"})
    assert out["ok"] is False
    event = h.q(f"SELECT id, notified_at FROM events WHERE type = 'notification_undelivered' AND message = '{subject}'")
    assert len(event) == 1 and event[0]["notified_at"] is None
    assert h.one(HOUSEKEEPING, {})["ok"] is True
    assert h.val(f"SELECT notified_at IS NOT NULL FROM events WHERE id = {event[0]['id']}") is True


def test_repeated_failure_notice_is_suppressed(h):
    subject = f"workflow failure {time.time_ns()}"
    notice = {"subject": subject, "body_text": "b", "kind": "workflow_error"}
    assert h.one("notify", notice).get("suppressed") is None
    assert h.one("notify", notice)["suppressed"] is True


def test_housekeeping_removes_old_work_folders(h):
    ch = h.active_channel()
    v = h.video(ch["id"], f"Old video {time.time_ns()}")
    work = h.val(f"SELECT video_work_dir({v})")
    h.work_file(f"{work}/notes.txt", b"x")
    h.exec(f"UPDATE videos SET status = 'skipped' WHERE id = {v};")
    # Age the video past work_retention_days (the trigger would otherwise reset updated_at).
    h.exec(f"BEGIN; ALTER TABLE videos DISABLE TRIGGER videos_updated_at; "
           f"UPDATE videos SET updated_at = now() - interval '30 days' WHERE id = {v}; "
           f"ALTER TABLE videos ENABLE TRIGGER videos_updated_at; COMMIT;")
    assert h.one(HOUSEKEEPING, {})["ok"] is True
    assert h.read_work_file(f"{work}/notes.txt") is None
    assert h.val(f"SELECT work_cleaned_at IS NOT NULL FROM videos WHERE id = {v}") is True
