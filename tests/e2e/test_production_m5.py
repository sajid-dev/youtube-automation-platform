"""T082-T087: render, validation, packaging, review request, manifests and the daily summary in the test stack
(mock providers, the real renderer; spec US2, quickstart Milestone 5 checkpoint and V7b).

Checkpoint: one Short and one long-form video go from planning to ready_for_review with a passing quality
report, every FR-1101 file stored in (mock) Drive, a cost report that matches the ledger, an updated channel
manifest, and a recorded review notification. The channel's voiceover is priced (a second mock TTS provider)
so the cost report and the daily summary carry real numbers.

Rendering is real FFmpeg work: the long-form video (about 5.7 minutes) takes a few minutes.
"""

from __future__ import annotations

import json
import time
import uuid

import pytest

from tests.e2e.test_scheduling import advance, due_video, food_channel, runs

DATE = "2001-01-01"  # due_video's production date
SUMMARY = "OpsDailySummary1"
MANIFEST = "IntManifest00001"
STAGE_WF = {"render": "StageRender00001", "validate": "StageValidate001", "package": "StagePackage0001",
            "compliance": "StageCompliance1",
            "review_request": "StageReviewReq01"}


def produce(h, video: int, max_s: int = 1200) -> dict:
    """Advances until the runner stops for a reason other than waiting; waiting stages are polled every few seconds."""
    end = time.time() + max_s
    while True:
        out = advance(h, video)
        if out.get("status") == "story_review":  # the Operator's approval (FR-1722)
            h.exec(f"SELECT story_action(jsonb_build_object('action', 'approve_story', 'video_id', {video}));")
            continue
        if out["stopped_because"] != "stage_waiting":
            return out
        assert time.time() < end, f"video {video} still waiting: {out}"
        time.sleep(4)
        h.exec(f"UPDATE stage_runs SET poll_after = now() - interval '1 second' WHERE video_id = {video} AND status = 'waiting';"
               f"UPDATE videos SET next_attempt_at = now() - interval '1 second' WHERE id = {video};")


def outputs(h, video: int, stage: str) -> dict:
    return h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {video} AND stage = '{stage}' AND status = 'succeeded' "
               f"ORDER BY id DESC LIMIT 1")[0]["outputs"]


def work_json(h, video: int, relative: str) -> dict:
    path = h.val(f"SELECT video_work_dir({video})") + "/" + relative
    return json.loads(h.read_work_file(path))


def call_stage(h, video: int, stage: str, **extra) -> dict:
    row = h.q(f"""SELECT v.channel_id, v.format::text AS format, v.work_dir,
                         (SELECT max(id) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = '{stage}') AS run
                    FROM videos v WHERE v.id = {video}""")[0]
    return h.one(STAGE_WF[stage], {"video_id": video, "channel_id": row["channel_id"], "stage": stage, "stage_run_id": row["run"],
                                   "attempt": 1, "format": row["format"], "work_dir": row["work_dir"], "external_job_id": None,
                                   "feedback": None, "dry_run": False, **extra})


@pytest.fixture(scope="module")
def ch(h) -> dict:
    """A channel whose voiceover costs money: mock_alt TTS at 0.5 USD per 1,000 characters."""
    c = food_channel(h)
    model = f"mock-voice-{uuid.uuid4().hex[:6]}"
    h.exec(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
               VALUES ('tts', 'default', {c['id']}, 'mock_alt', '{model}', '{{}}', true);
               INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
               VALUES ('mock_alt', '{model}', 'tts_1k_chars', 0.5, '2026-01-01');""")
    return c


@pytest.fixture(scope="module")
def short_video(h, ch) -> int:
    v = due_video(h, ch, "short")
    out = produce(h, v)
    assert out["status"] == "ready_for_review" and out["stopped_because"] == "stage_ready_for_review", (out, runs(h, v))
    return v


@pytest.fixture(scope="module")
def long_video(h, ch) -> int:
    v = due_video(h, ch, "long")
    out = produce(h, v)
    assert out["status"] == "ready_for_review", (out, runs(h, v))
    return v


# ---- checkpoint: both formats ------------------------------------------------------------------
@pytest.mark.parametrize("fixture,size,burn", [("short_video", (1080, 1920), True), ("long_video", (1920, 1080), False)])
def test_video_reaches_review_with_every_file_and_a_passing_report(h, request, fixture, size, burn):
    v = request.getfixturevalue(fixture)
    assert runs(h, v)[-5:] == ["render:succeeded", "validate:succeeded", "compliance:succeeded", "package:succeeded",
                              "review_request:succeeded"]
    assert h.val(f"SELECT to_jsonb(video_missing_files({v}))") == []  # AC-1101: every FR-1101 file has a Drive ID
    render = outputs(h, v, "render")
    voice = outputs(h, v, "voiceover")["duration_ms"]
    assert (render["width"], render["height"], render["fps"]) == (*size, 30)
    assert abs(render["duration_ms"] - voice) <= 500 and abs(render["audio_duration_ms"] - voice) <= 500  # AC-901
    final = h.q(f"SELECT sha256, duration_ms, width, height FROM assets WHERE video_id = {v} AND asset_type = 'final_video'")[0]
    assert final["sha256"] == render["sha256"] and (final["width"], final["height"]) == size
    spec = work_json(h, v, "intermediate/render_spec.json")
    assert bool(spec["burn_captions_path"]) is burn and len(spec["scenes"]) == h.val(f"SELECT count(*) FROM scenes WHERE video_id = {v}")
    report = work_json(h, v, "quality_report.json")
    assert report["passed"] is True and report["auto_fix_attempted"] is False and len(report["checks"]) == 13
    assert all(c["passed"] for c in report["checks"]) and report["final_video_sha256"] == render["sha256"]
    assert outputs(h, v, "package")["scratch_files_removed"] >= 2  # FR-906: segments and job files gone


def test_cost_report_matches_the_ledger(h, short_video, long_video):
    for v in (short_video, long_video):
        rep = work_json(h, v, "cost_report.json")
        spent = float(h.val(f"SELECT spent_usd FROM videos WHERE id = {v}"))
        assert rep["total_usd"] > 0 and abs(rep["total_usd"] - spent) < 0.01, (rep["total_usd"], spent)  # AC-1402
        assert abs(sum(e["usd"] for e in rep["entries"]) - rep["total_usd"]) < 0.0001
        assert rep["by_provider"]["mock_alt"] > 0 and "voiceover" in rep["by_stage"] and "ledger_usd" not in rep
        assert rep["cap_usd"] == (5 if v == short_video else 10)


def test_review_notification_links_the_web_review_page(h, short_video):
    ev = h.q(f"""SELECT message, data FROM events WHERE video_id = {short_video} AND type = 'notification_sent'
                  AND data ->> 'kind' = 'review_request'""")
    assert len(ev) == 1 and ev[0]["message"].startswith("Ready for review: ")
    assert outputs(h, short_video, "review_request") == {"notified": True, "notification_error": None,
                                                        "review_url": f"http://localhost:3000/review/videos/{short_video}"}
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {short_video} AND type = 'video_ready_for_review'") == 1


def test_channel_manifest_lists_the_videos_and_is_replaced_in_place(h, ch, short_video, long_video):
    folder = h.val(f"SELECT drive_name(display_name) FROM channels WHERE id = {ch['id']}")
    path = f"Channels/{folder}/Daily-Production/{DATE}/manifest.json"
    first = h.q(f"SELECT drive_file_id, stored_at FROM channel_files WHERE path = '{path}'")
    assert len(first) == 1, path
    again = h.one(MANIFEST, {"channel_id": ch["id"], "date": DATE})
    assert again["ok"] is True and again["drive_file_id"] == first[0]["drive_file_id"]
    assert h.val(f"SELECT count(*) FROM channel_files WHERE path = '{path}'") == 1
    man = json.loads(h.read_work_file(f"/work/{ch['slug']}/{DATE}/manifest.json"))
    rows = {r["video_id"]: r for r in man["videos"]}
    assert rows[short_video]["status"] == "ready_for_review" and rows[long_video]["format"] == "long"
    assert rows[short_video]["drive_folder_id"] and rows[short_video]["cost_usd"] > 0
    assert h.one(MANIFEST, {"channel_id": h.val("SELECT id FROM channels WHERE slug = '_global'"), "date": DATE})["error"]["code"] == "invalid_input"


def test_daily_summary_counts_videos_and_warns_about_cost(h, short_video, long_video):
    with h.setting("estimated_cost_usd", {"short": 0.0001, "long": 0.0001}):
        out = h.one(SUMMARY, {"date": DATE})
    assert out["ok"] is True and out["date"] == DATE and all(m["ok"] for m in out["manifests"]), out
    assert any("7-day average cost per short video" in w for w in out["warnings"])
    summary = json.loads(h.read_work_file(f"/work/_summaries/{DATE}.json"))
    assert summary["planned"] >= 2 and summary["produced"] >= 2 and summary["awaiting_review"] >= 2
    assert summary["avg_cost_7d_usd"]["short"] > 0 and summary["warnings"]
    assert h.val(f"SELECT count(*) FROM channel_files WHERE path = 'Daily-Summaries/{DATE}.json' AND stored_at IS NOT NULL") == 1
    assert h.val("SELECT count(*) FROM events WHERE type = 'notification_sent' AND data ->> 'kind' = 'cost_warning'") >= 1
    today = h.val("SELECT to_char(budget_today(), 'YYYY-MM-DD')")
    now = h.one(SUMMARY, {})  # default: today; spend is booked on the budget day
    assert now["ok"] is True and now["date"] == today
    spend = json.loads(h.read_work_file(f"/work/_summaries/{today}.json"))["spend_usd"]
    assert spend["total"] > 0 and str(short_video) in spend["by_video"] and spend["by_provider"]["mock_alt"] > 0


# ---- failure paths -----------------------------------------------------------------------------
def test_too_long_short_is_rerendered_once_then_quality_failed(h, ch):
    """Quickstart V7b: a Short whose picture runs 70 s fails validation, is re-rendered once (segments reused),
    fails again and ends quality_failed with a notification; it is never sent for review."""
    v = due_video(h, ch, "short")
    with h.stages(until="metadata"):
        out = produce(h, v)
    assert out["stage"] == "render", out
    h.exec(f"""UPDATE scenes SET audio_duration_ms = audio_duration_ms + 22000
                WHERE video_id = {v} AND scene_no = (SELECT max(scene_no) FROM scenes WHERE video_id = {v});""")
    out = produce(h, v)
    assert out["status"] == "quality_failed", (out, runs(h, v))
    assert runs(h, v)[-4:] == ["render:succeeded", "validate:succeeded", "render:succeeded", "validate:failed"]
    send_back = h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {v} AND stage = 'validate' ORDER BY id")
    assert send_back[0]["outputs"]["send_back_to"] == "render" and "duration" in send_back[0]["outputs"]["failed_checks"]
    second = h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {v} AND stage = 'render' ORDER BY id DESC LIMIT 1")[0]["outputs"]
    assert second["segments_reused"] == second["segments"]  # FR-905: nothing changed, nothing re-rendered
    failed = h.q(f"SELECT error_code, retryable FROM stage_runs WHERE video_id = {v} AND stage = 'validate' ORDER BY id DESC LIMIT 1")[0]
    assert failed == {"error_code": "quality_failed", "retryable": False}
    report = work_json(h, v, "quality_report.json")
    assert report["passed"] is False and report["auto_fix_attempted"] is True
    assert h.val(f"SELECT failure_reason FROM videos WHERE id = {v}").startswith("validate: quality_failed")
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {v} AND type = 'video_quality_failed'") == 1
    assert h.val(f"SELECT count(*) FROM stage_runs WHERE video_id = {v} AND stage = 'review_request'") == 0  # BR-1001


def test_missing_file_fails_validation_without_a_rerender(h, short_video):
    """A content failure (here a file whose Drive record is gone) is not fixed by rendering again."""
    h.exec(f"UPDATE assets SET stored_at = NULL WHERE video_id = {short_video} AND relative_path = 'thumbnail-9x16.png';")
    try:
        out = call_stage(h, short_video, "validate")
    finally:
        h.exec(f"UPDATE assets SET stored_at = now() WHERE video_id = {short_video} AND relative_path = 'thumbnail-9x16.png';")
    assert out["outcome"] == "failed" and out["error"]["code"] == "quality_failed" and out["error"]["retryable"] is False, out
    assert "artifacts_complete" in out["outputs"]["failed_checks"] and out["outputs"]["auto_fix_attempted"] is False
    assert call_stage(h, short_video, "validate")["outcome"] == "succeeded"  # restores the passing report


def test_package_refuses_a_cost_report_that_does_not_match_the_ledger(h, short_video):
    h.exec(f"UPDATE videos SET spent_usd = spent_usd + 0.05 WHERE id = {short_video};")
    try:
        out = call_stage(h, short_video, "package")
    finally:
        h.exec(f"UPDATE videos SET spent_usd = spent_usd - 0.05 WHERE id = {short_video};")
    assert out["outcome"] == "failed" and out["error"]["code"] == "cost_mismatch", out


def test_review_request_succeeds_when_the_email_fails(h, short_video):
    with h.setting("integration_modes", {"drive": "mock", "youtube": "mock", "notify": "email"}):
        out = call_stage(h, short_video, "review_request")
    assert out["outcome"] == "succeeded" and out["outputs"]["notified"] is False and out["outputs"]["notification_error"], out
    ev = h.q(f"SELECT data FROM events WHERE video_id = {short_video} AND type = 'notification_failed' ORDER BY id DESC LIMIT 1")
    assert ev and ev[0]["data"]["kind"] == "review_request"


def test_render_reports_missing_inputs(h, short_video):
    ms = h.val(f"SELECT audio_duration_ms FROM scenes WHERE video_id = {short_video} AND scene_no = 2")
    h.exec(f"UPDATE scenes SET audio_duration_ms = NULL WHERE video_id = {short_video} AND scene_no = 2;")
    try:
        out = call_stage(h, short_video, "render")
    finally:
        h.exec(f"UPDATE scenes SET audio_duration_ms = {ms} WHERE video_id = {short_video} AND scene_no = 2;")
    assert out["outcome"] == "failed" and out["error"]["code"] == "missing_input" and "scene 2 audio length" in out["error"]["message"]
