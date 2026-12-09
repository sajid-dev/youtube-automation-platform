"""T067-T077: the production stages from script to metadata in the test stack (mock providers; spec
US3, quickstart Milestone 4 checkpoint).

Checkpoint: one Short and one long-form video complete every stage up to and including metadata, with
every intermediate artifact stored in (mock) Drive. The runner stops at render: this module removes the
Milestone 5 stage workflows from settings.stage_workflows while it runs. Failure paths run either through the stage runner (send-backs and attempt limits) or by
calling one stage workflow directly on an already produced video (resume, fallbacks, length control).
Mock failure variants are chosen with settings.mock_llm (per prompt) and settings.mock_media (per media
capability).
"""

from __future__ import annotations

import json

import pytest

from tests.e2e.test_scheduling import advance, due_video, food_channel, runs

STAGES = ["topic_select", "research", "script_write", "script_check", "storyboard", "images", "video_clips",
          "voiceover", "captions", "thumbnail", "metadata"]
STAGE_WF = {"script_write": "StageScriptWrite", "script_check": "StageScriptCheck", "storyboard": "StageStoryboard1",
            "images": "StageImages00001", "video_clips": "StageVideoClips1", "voiceover": "StageVoiceover01",
            "captions": "StageCaptions001", "thumbnail": "StageThumbnail01", "metadata": "StageMetadata001"}


def produce(h, video: int) -> dict:
    """Advance until the runner stops for good; a waiting clip stage is made due at once and resumed."""
    for _ in range(8):
        out = advance(h, video)
        if out.get("status") == "story_review":  # the Operator's approval (FR-1722)
            h.exec(f"SELECT story_action(jsonb_build_object('action', 'approve_story', 'video_id', {video}));")
            continue
        if out["stopped_because"] != "stage_waiting":
            return out
        h.exec(f"UPDATE stage_runs SET poll_after = now() - interval '1 second' WHERE video_id = {video} AND status = 'waiting';"
               f"UPDATE videos SET next_attempt_at = now() - interval '1 second' WHERE id = {video};")
    raise AssertionError(f"video {video} kept waiting: {out}")


def call_stage(h, video: int, stage: str, **extra) -> dict:
    """Runs one stage workflow directly with the stage contract input (no stage_runs row is changed)."""
    row = h.q(f"""SELECT v.channel_id, v.format::text AS format, v.work_dir,
                         (SELECT max(id) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = '{stage}') AS run
                    FROM videos v WHERE v.id = {video}""")[0]
    return h.one(STAGE_WF[stage], {"video_id": video, "channel_id": row["channel_id"], "stage": stage, "stage_run_id": row["run"],
                                   "attempt": 1, "format": row["format"], "work_dir": row["work_dir"], "external_job_id": None,
                                   "feedback": None, "dry_run": False, **extra})


def assets(h, video: int) -> dict[str, int]:
    return {r["asset_type"]: r["n"] for r in h.q(
        f"SELECT asset_type, count(*)::int AS n FROM assets WHERE video_id = {video} AND stored_at IS NOT NULL GROUP BY 1")}


def outputs(h, video: int, stage: str) -> dict:
    return h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {video} AND stage = '{stage}' AND status = 'succeeded' "
               f"ORDER BY attempt DESC LIMIT 1")[0]["outputs"]


@pytest.fixture(scope="module", autouse=True)
def m4_stages_only(h):
    """Milestone 4 scope: the runner stops at render (Milestone 5 stages are tested in test_production_m5.py)."""
    with h.stages(until="metadata"):
        yield


@pytest.fixture(scope="module")
def ch(h) -> dict:
    return food_channel(h)


@pytest.fixture(scope="module")
def short_video(h, ch) -> int:
    v = due_video(h, ch, "short")
    out = produce(h, v)
    assert out["stopped_because"] == "stage_not_available" and out["stage"] == "render", out
    return v


@pytest.fixture(scope="module")
def long_video(h, ch) -> int:
    v = due_video(h, ch, "long")
    out = produce(h, v)
    assert out["stopped_because"] == "stage_not_available" and out["stage"] == "render", out
    return v


# ---- checkpoint: both formats ------------------------------------------------------------------
def check_complete(h, v: int, *, scenes: int, clips: int, size: tuple[int, int], thumbnails: int, ass: int) -> None:
    assert [r for r in runs(h, v) if not r.endswith(":succeeded")] == [], runs(h, v)
    assert [r.split(":")[0] for r in runs(h, v)] == STAGES, runs(h, v)
    assert h.q(f"SELECT status::text, current_stage::text FROM videos WHERE id = {v}") == [
        {"status": "producing", "current_stage": "render"}]
    want = {"research_sources": 1, "script": 1, "storyboard": 1, "image": scenes, "clip": clips, "scene_audio": scenes,
            "alignment": scenes, "voiceover": 1, "captions_srt": 1, "captions_vtt": 1, "captions_json": 1,
            "thumbnail": thumbnails, "metadata": 1}
    if ass:
        want["captions_ass"] = 1
    assert assets(h, v) == want
    assert h.val(f"SELECT count(*) FROM assets WHERE video_id = {v} AND (drive_file_id IS NULL OR sha256 IS NULL)") == 0
    assert h.q(f"SELECT DISTINCT width, height FROM assets WHERE video_id = {v} AND asset_type = 'image'") == [
        {"width": size[0], "height": size[1]}]
    work = h.val(f"SELECT work_dir FROM videos WHERE id = {v}")
    script = h.read_work_file(f"{work}/script.md").decode()
    assert "check_status: passed" in script and "[s1]" in script
    board = json.loads(h.read_work_file(f"{work}/storyboard.json"))
    assert board["schema_version"] == 1 and len(board["scenes"]) == scenes
    assert h.val(f"SELECT count(*) FROM scenes WHERE video_id = {v} AND audio_duration_ms IS NULL") == 0
    vo, cap = outputs(h, v, "voiceover"), outputs(h, v, "captions")
    lo, hi = h.val("SELECT value FROM settings WHERE key = 'duration_range_s'")[h.val(f"SELECT format::text FROM videos WHERE id = {v}")]
    assert lo * 1000 <= vo["duration_ms"] <= hi * 1000, vo
    assert cap["max_offset_error_ms"] <= h.val("SELECT value FROM settings WHERE key = 'caption_tolerance_ms'") and cap["cue_count"] > 0
    meta = json.loads(h.read_work_file(f"{work}/metadata.json"))
    assert h.val(f"SELECT title FROM videos WHERE id = {v}") == meta["title"]
    assert meta["contains_synthetic_media"] is True and meta["made_for_kids"] is False and "Sources:" in meta["description"]


def test_short_completes_every_stage_up_to_metadata(h, short_video):
    check_complete(h, short_video, scenes=5, clips=2, size=(1080, 1920), thumbnails=2, ass=1)
    meta = json.loads(h.read_work_file(f"{h.val(f'SELECT work_dir FROM videos WHERE id = {short_video}')}/metadata.json"))
    assert "#Shorts" in meta["hashtags"]


def test_long_form_completes_every_stage_up_to_metadata(h, long_video):
    check_complete(h, long_video, scenes=17, clips=4, size=(1920, 1080), thumbnails=1, ass=0)
    assert outputs(h, long_video, "script_write")["word_count"] >= 750


# ---- script check: send-back and limit ---------------------------------------------------------
def test_failed_check_sends_the_script_back_with_feedback(h, ch):
    v = due_video(h, ch)
    with h.stages(until="script_write"):
        advance(h, v)
    with h.stages(without=("script_write",)), h.setting("mock_llm", {"script/check": "fail"}):
        out = advance(h, v)
    assert out["stopped_because"] == "stage_not_available" and out["stage"] == "script_write", out
    with h.stages(until="script_check"):
        out = advance(h, v)
    assert out["stage"] == "storyboard", out
    assert runs(h, v) == ["topic_select:succeeded", "research:succeeded", "script_write:succeeded", "script_check:succeeded",
                          "script_write:succeeded", "script_check:succeeded"]
    first, second = h.q(f"SELECT outputs, feedback FROM stage_runs WHERE video_id = {v} AND stage IN ('script_check', 'script_write') "
                        f"AND attempt = 2 ORDER BY id")[0], outputs(h, v, "script_check")
    assert first["feedback"]["unsupported_claims"] and {i["kind"] for i in first["feedback"]["issues"]} >= {"hook"}, first
    assert second["passed"] is True and second["writes"] == 2
    assert h.val(f"SELECT version FROM assets WHERE video_id = {v} AND asset_type = 'script'") == 4  # 2 writes, 2 checks


def test_script_failing_every_check_fails_the_video(h, ch):
    v = due_video(h, ch)
    with h.stages(until="script_check"), h.setting("mock_llm", {"script/check": "fail"}):
        advance(h, v)
    assert runs(h, v)[2:] == ["script_write:succeeded", "script_check:succeeded"] * 2 + ["script_write:succeeded", "script_check:failed"]
    last = h.q(f"SELECT error_code, retryable FROM stage_runs WHERE video_id = {v} AND stage = 'script_check' ORDER BY id DESC LIMIT 1")
    assert last == [{"error_code": "script_check_failed", "retryable": False}]
    assert h.val(f"SELECT status::text FROM videos WHERE id = {v}") == "failed"


# ---- direct stage calls on the produced Short --------------------------------------------------
def test_storyboard_that_changes_the_words_is_rejected(h, short_video):
    with h.setting("mock_llm", {"storyboard/plan": "long"}):
        out = call_stage(h, short_video, "storyboard")
    assert out["outcome"] == "failed" and out["error"]["code"] == "storyboard_mismatch" and out["error"]["retryable"] is True


def test_images_resume_only_regenerates_changed_scenes(h, short_video):
    out = call_stage(h, short_video, "images")
    assert out["outcome"] == "succeeded" and out["outputs"]["generated"] == 0 and out["outputs"]["reused"] == 5, out
    h.exec(f"UPDATE scenes SET content_updated_at = now() WHERE video_id = {short_video} AND scene_no = 2;")
    out = call_stage(h, short_video, "images")
    assert out["outputs"]["generated"] == 1 and out["outputs"]["reused"] == 4, out
    assert [a["relative_path"] for a in out["assets"]] == ["images/scene-02.png"]
    assert h.val(f"SELECT version FROM assets WHERE video_id = {short_video} AND relative_path = 'images/scene-02.png'") == 2


def test_unusable_images_are_regenerated_then_fail_retryably(h, short_video):
    h.exec(f"UPDATE scenes SET content_updated_at = now() WHERE video_id = {short_video} AND scene_no = 3;")
    before = h.val(f"SELECT count(*) FROM cost_entries WHERE video_id = {short_video} AND capability = 'image'")
    with h.setting("mock_media", {"image": "blank"}):
        out = call_stage(h, short_video, "images")
    assert out["outcome"] == "failed" and out["error"]["code"] == "image_unusable" and out["error"]["retryable"] is True, out
    limit = h.val("SELECT value FROM settings WHERE key = 'image_regenerate_limit'")
    assert h.val(f"SELECT count(*) FROM cost_entries WHERE video_id = {short_video} AND capability = 'image'") == before + 1 + limit
    assert call_stage(h, short_video, "images")["outputs"]["generated"] == 1  # the next try succeeds


def test_failed_or_refused_clips_fall_back_to_animated_images(h, short_video):
    v = short_video
    clip_scenes = [r["scene_no"] for r in h.q(f"SELECT scene_no FROM scenes WHERE video_id = {v} AND visual_type = 'clip' ORDER BY 1")]
    assert clip_scenes == [1, 4]
    h.exec(f"UPDATE scenes SET content_updated_at = now() WHERE video_id = {v} AND scene_no IN (1, 4);")
    with h.setting("mock_media", {"video_clip": "fail_scene_04"}):
        out = call_stage(h, v, "video_clips")
    assert out["outcome"] == "waiting" and json.loads(out["external_job_id"])["jobs"].keys() == {"1", "4"}, out
    out = call_stage(h, v, "video_clips", external_job_id=out["external_job_id"])
    assert out["outcome"] == "succeeded" and out["outputs"]["stored"] == [1], out
    assert out["outputs"]["fallback"] == [{"scene_no": 4, "reason": "provider_failed"}]
    assert h.val(f"SELECT visual_type::text FROM scenes WHERE video_id = {v} AND scene_no = 4") == "image_motion"

    h.exec(f"UPDATE scenes SET visual_type = 'clip', content_updated_at = now() WHERE video_id = {v} AND scene_no IN (1, 4);")
    with h.setting("mock_media", {"video_clip": "refuse"}):
        out = call_stage(h, v, "video_clips")
    assert out["outcome"] == "succeeded" and [f["scene_no"] for f in out["outputs"]["fallback"]] == [1, 4], out
    h.exec(f"UPDATE scenes SET visual_type = 'clip' WHERE video_id = {v} AND scene_no IN (1, 4);")


def test_slightly_long_voiceover_is_sped_up_once(h, short_video):
    with h.setting("mock_media", {"tts": "slow"}):
        out = call_stage(h, short_video, "voiceover")
    assert out["outcome"] == "succeeded" and out["outputs"]["passes"] == 2, out
    o = out["outputs"]
    assert 1 < o["speed"] <= 1.2 and 30000 <= o["duration_ms"] <= 60000, o
    restored = call_stage(h, short_video, "voiceover")["outputs"]  # back to normal speed for later tests
    assert restored["passes"] == 1 and restored["speed"] == 1


def test_far_too_long_voiceover_sends_the_script_back(h, short_video):
    with h.setting("mock_media", {"tts": "very_slow"}):
        out = call_stage(h, short_video, "voiceover")
    assert out["outcome"] == "send_back" and out["send_back_to"] == "script_write", out
    words = outputs(h, short_video, "script_write")["word_count"]
    fb = out["feedback"]
    assert fb["issues"][0]["kind"] == "length" and 0 < fb["word_target"] < words, fb


def test_metadata_over_youtube_limits_is_trimmed(h, short_video):
    with h.setting("mock_llm", {"metadata/write": "too_long"}):
        out = call_stage(h, short_video, "metadata")
    assert out["outcome"] == "succeeded" and {"title", "description"} <= set(out["outputs"]["trimmed"]), out
    meta = json.loads(h.read_work_file(f"{h.val(f'SELECT work_dir FROM videos WHERE id = {short_video}')}/metadata.json"))
    tag_chars = sum(len(t) + (2 if " " in t else 0) for t in meta["tags"]) + max(len(meta["tags"]) - 1, 0)
    assert len(meta["title"]) <= 100 and len(meta["description"]) <= 5000 and tag_chars <= 500, meta
    assert meta["description"].rstrip().endswith(tuple(s["url"] for s in outputs(h, short_video, "research")["sources"]))
    assert "#Shorts" in meta["hashtags"]
    assert call_stage(h, short_video, "metadata")["outputs"]["trimmed"] == []
