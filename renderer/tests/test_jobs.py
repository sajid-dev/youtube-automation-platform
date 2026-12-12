"""T078: render job engine - queueing, idempotency key, restart handling, error mapping."""

from __future__ import annotations

import json
import threading

from app import jobs
from app.common import RendererError


def spec(key: str = "video-1/attempt-1/abc") -> dict:
    return {"idempotency_key": key, "output_path": "/work/x/final_video.mp4"}


def test_jobs_run_one_at_a_time_in_order_and_report_progress(work):
    order, active, overlap = [], [0], [False]
    gate = threading.Event()

    def runner(s, log, progress):
        active[0] += 1
        overlap[0] |= active[0] > 1
        gate.wait(5)
        log("working")
        progress(0.5)
        order.append(s["idempotency_key"])
        active[0] -= 1
        return {"output_path": s["output_path"], "probe": {"duration_ms": 1000, "has_audio": True}}

    engine = jobs.JobEngine(runner)
    engine.start()
    a, created_a = engine.submit(spec("a"))
    b, created_b = engine.submit(spec("b"))
    assert created_a and created_b and a["status"] == "queued" and a["job_id"] != b["job_id"]
    gate.set()
    engine.wait_idle(10)
    assert order == ["a", "b"] and not overlap[0]
    done = engine.get(a["job_id"])
    assert done["status"] == "succeeded" and done["progress"] == 1.0 and done["probe"]["duration_ms"] == 1000
    assert done["log_path"] == f"{jobs.common.WORK_ROOT}/jobs/{a['job_id']}.log"
    assert "working" in (work / "jobs" / f"{a['job_id']}.log").read_text()


def test_same_idempotency_key_returns_the_existing_job(work):
    calls = []
    engine = jobs.JobEngine(lambda s, log, p: calls.append(1) or {"output_path": s["output_path"], "probe": None})
    engine.start()
    first, created = engine.submit(spec())
    engine.wait_idle(10)
    again, created_again = engine.submit(spec())
    assert created and not created_again and again["job_id"] == first["job_id"] and again["status"] == "succeeded"
    assert len(calls) == 1


def test_render_errors_and_crashes_become_failed_jobs(work):
    def runner(s, log, progress):
        if s["idempotency_key"] == "bad":
            raise RendererError("missing_input", "scene 2 visual_path '/work/x.png' does not exist")
        raise ValueError("boom")

    engine = jobs.JobEngine(runner)
    engine.start()
    bad, _ = engine.submit(spec("bad"))
    crash, _ = engine.submit(spec("crash"))
    engine.wait_idle(10)
    assert engine.get(bad["job_id"])["error"] == {"retryable": False, "code": "missing_input",
                                                   "message": "scene 2 visual_path '/work/x.png' does not exist"}
    err = engine.get(crash["job_id"])["error"]
    assert engine.get(crash["job_id"])["status"] == "failed" and err["code"] == "interrupted" and err["retryable"] is True


def test_restart_fails_running_jobs_and_requeues_queued_ones(work):
    folder = work / "jobs"
    folder.mkdir()
    running_id, queued_id = jobs.job_id_for("running"), jobs.job_id_for("queued")
    base = {"progress": 0.4, "output_path": None, "probe": None, "error": None, "log_path": "x", "created_at": "2026-12-05T10:00:00+00:00"}
    (folder / f"{running_id}.json").write_text(json.dumps({**base, "job_id": running_id, "status": "running", "spec": spec("running")}))
    (folder / f"{queued_id}.json").write_text(json.dumps({**base, "job_id": queued_id, "status": "queued", "spec": spec("queued")}))
    ran = []
    engine = jobs.JobEngine(lambda s, log, p: ran.append(s["idempotency_key"]) or {"output_path": s["output_path"], "probe": None})
    engine.start()
    engine.wait_idle(10)
    interrupted = engine.get(running_id)
    assert interrupted["status"] == "failed" and interrupted["error"]["code"] == "interrupted" and interrupted["error"]["retryable"]
    assert ran == ["queued"] and engine.get(queued_id)["status"] == "succeeded"


def test_job_api_validates_and_maps_ids(client, work):
    assert client.get("/jobs/job-nothing").status_code == 404
    assert client.get("/jobs/" + jobs.job_id_for("x")).json()["code"] == "not_found"
    bad = client.post("/jobs", json={"idempotency_key": "k", "format": "short", "width": 1080, "height": 1920,
                                     "scenes": [{"scene_no": 1, "visual_type": "image", "visual_path": "/work/a.png", "duration_ms": 100}],
                                     "voiceover_path": "/work/v.mp3", "output_path": "/work/out.mp4"})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_spec"
    outside = client.post("/jobs", json={"idempotency_key": "k", "format": "short", "width": 1080, "height": 1920,
                                         "scenes": [{"scene_no": 1, "visual_type": "image", "visual_path": "/work/a.png", "duration_ms": 1000}],
                                         "voiceover_path": "/work/v.mp3", "output_path": "/tmp/out.mp4"})
    assert outside.status_code == 422 and outside.json()["code"] == "invalid_path"
