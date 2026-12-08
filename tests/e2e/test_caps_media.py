"""T062-T066: int-renderer, cap-image, cap-video-clip and cap-tts in the test stack (mock providers).

The mock providers copy the media fixtures (fixtures/image, video_clip, tts; mounted at /data/fixtures)
into /work and go through the same reservation, probe and settlement as a live provider. The live fal.ai
and ElevenLabs requests are not exercised here (no credentials in the test stack); a live provider row is
used only to check the checks that run before any request.
"""

from __future__ import annotations

import json
import time
import uuid

import pytest

from tests.e2e.conftest import assert_error

RENDERER = "IntRenderer00001"
IMAGE = "CapImage00000001"
CLIP = "CapVideoClip0001"
TTS = "CapTts0000000001"
TEXT_20S = ("Bread browns in a hot oven because sugars and proteins react at the surface, building colour and "
            "flavour as the crust dries. A microwave heats the water inside instead, so the surface never gets hot "
            "enough for that reaction to start. That is why toast goes golden while soup stays pale.")[:280]
# 280 characters: about 20 s at the mock's 14 characters per second


@pytest.fixture(scope="module")
def ch(h) -> int:
    return h.active_channel()["id"]


def work(name: str) -> str:
    return f"/work/e2e-media/{uuid.uuid4().hex[:10]}/{name}"


def entry(h, out: dict) -> dict:
    ids = out["cost"]["cost_entry_ids"]
    assert len(ids) == 1, out
    return h.q(f"SELECT capability::text, provider, status::text, actual_usd::float AS actual FROM cost_entries WHERE id = {ids[0]}")[0]


def channel_config(h, c: int, capability: str, provider: str, model: str, price: float | None = None, unit: str = "") -> None:
    h.exec(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
               VALUES ('{capability}', 'default', {c}, '{provider}', '{model}', '{{}}', true);""")
    if price is not None:
        h.exec(f"""INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
                   VALUES ('{provider}', '{model}', '{unit}', {price}, '2026-01-01') ON CONFLICT DO NOTHING;""")


# ---- int-renderer ------------------------------------------------------------------------------
def test_renderer_creates_folders_and_reports_its_errors(h):
    folder = work("a/b")
    assert h.one(RENDERER, {"operation": "workdir", "path": folder})["ok"] is True
    assert_error(h.one(RENDERER, {"operation": "probe", "path": f"{folder}/missing.mp3"}), "missing_input", retryable=False)
    assert_error(h.one(RENDERER, {"operation": "probe", "path": "/etc/passwd"}), "invalid_path", retryable=False)
    assert_error(h.one(RENDERER, {"operation": "transcode", "path": folder}), "invalid_input", retryable=False)
    assert_error(h.one(RENDERER, {"operation": "get_job", "job_id": "../x"}), "invalid_input", retryable=False)


def test_renderer_job_operations_render_and_report_errors(h):
    """submit_job / get_job against the renderer's job engine (Milestone 5): one small render and the error paths."""
    from pathlib import Path
    folder = work("job")
    fixtures = Path(__file__).resolve().parents[2] / "fixtures"
    h.work_file(f"{folder}/images/scene-01.png", (fixtures / "image/9x16.png").read_bytes())
    h.work_file(f"{folder}/voiceover.mp3", (fixtures / "tts/tone-03s.mp3").read_bytes())
    spec = {"operation": "submit_job", "idempotency_key": f"e2e/{uuid.uuid4().hex}", "format": "short", "width": 1080,
            "height": 1920, "fps": 30, "voiceover_path": f"{folder}/voiceover.mp3", "output_path": f"{folder}/final_video.mp4",
            "scenes": [{"scene_no": 1, "visual_type": "image_motion", "visual_path": f"{folder}/images/scene-01.png",
                        "duration_ms": 3000, "motion": "zoom_in"}], "quality": {"crf": 28, "preset": "veryfast"}}
    sub = h.one(RENDERER, spec)
    assert sub["ok"] is True and sub["result"]["status"] in ("queued", "running"), sub
    assert h.one(RENDERER, spec)["result"]["job_id"] == sub["result"]["job_id"]  # same key: the existing job (409)
    job = {}
    for _ in range(600):  # one worker: a production render already queued runs first
        job = h.one(RENDERER, {"operation": "get_job", "job_id": sub["result"]["job_id"]})["result"]
        if job["status"] in ("succeeded", "failed"):
            break
        time.sleep(1)
    assert job["status"] == "succeeded" and (job["probe"]["width"], job["probe"]["height"]) == (1080, 1920), job
    assert abs(job["probe"]["duration_ms"] - 3000) <= 200 and job["probe"]["has_audio"]
    assert_error(h.one(RENDERER, {**spec, "width": 1920, "height": 1080, "idempotency_key": "x", "scenes": []}),
                 "invalid_spec", retryable=False)
    assert_error(h.one(RENDERER, {"operation": "get_job", "job_id": "job-" + "0" * 24}), "not_found", retryable=False)
    missing = h.one(RENDERER, {**spec, "idempotency_key": f"e2e/{uuid.uuid4().hex}", "voiceover_path": f"{folder}/none.mp3"})
    for _ in range(600):
        failed = h.one(RENDERER, {"operation": "get_job", "job_id": missing["result"]["job_id"]})["result"]
        if failed["status"] == "failed":
            break
        time.sleep(1)
    assert failed["error"]["code"] == "missing_input" and failed["error"]["retryable"] is False, failed
    removed = h.one(RENDERER, {"operation": "remove_scratch", "path": f"{folder}/intermediate/render"})
    assert removed["ok"] is True and removed["result"]["removed"] is True
    assert_error(h.one(RENDERER, {"operation": "remove_scratch", "path": folder}), "invalid_path", retryable=False)


# ---- cap-image ---------------------------------------------------------------------------------
def test_image_mock_writes_a_probed_usable_image(h, ch):
    path = work("images/scene-01.png")
    out = h.one(IMAGE, {"channel_id": ch, "prompt": "A loaf of bread in an oven", "aspect_ratio": "9:16",
                        "width": 1080, "height": 1920, "output_path": path})
    assert out["ok"] is True and out["error"] is None, out
    r = out["result"]
    assert r["path"] == path and (r["width"], r["height"]) == (1080, 1920) and r["bytes"] > 0 and len(r["sha256"]) == 64
    assert out["usage"] == {"image": 1} and entry(h, out) == {"capability": "image", "provider": "mock", "status": "settled", "actual": 0}
    check = h.one(RENDERER, {"operation": "image_check", "path": path, "expected_width": 1080, "expected_height": 1920})
    assert check["ok"] is True and check["result"]["ok"] is True, check


def test_blank_mock_image_fails_the_usability_check(h, ch):
    path = work("blank.png")
    out = h.one(IMAGE, {"channel_id": ch, "prompt": "x", "aspect_ratio": "16:9", "width": 1920, "height": 1080,
                        "output_path": path, "mock_variant": "blank"})
    assert out["ok"] is True, out
    check = h.one(RENDERER, {"operation": "image_check", "path": path, "expected_width": 1920, "expected_height": 1080})
    assert check["result"]["ok"] is False and check["result"]["issues"], check


def test_image_refusal_and_bad_input_reserve_nothing(h, ch):
    before = h.val(f"SELECT count(*) FROM cost_entries WHERE channel_id = {ch}")
    base = {"channel_id": ch, "prompt": "x", "aspect_ratio": "9:16", "width": 1080, "height": 1920}
    assert_error(h.one(IMAGE, {**base, "output_path": work("r.png"), "mock_variant": "refuse"}), "provider_refused", retryable=False)
    assert_error(h.one(IMAGE, {**base, "output_path": "/tmp/x.png"}), "invalid_path", retryable=False)
    assert_error(h.one(IMAGE, {**base, "output_path": work("x/../y.png")}), "invalid_path", retryable=False)
    assert_error(h.one(IMAGE, {**base, "aspect_ratio": "4:3", "output_path": work("a.png")}), "invalid_input", retryable=False)
    assert h.val(f"SELECT count(*) FROM cost_entries WHERE channel_id = {ch}") == before


# ---- cap-video-clip ----------------------------------------------------------------------------
def submit(h, ch: int, variant: str | None = None) -> dict:
    img = work("images/scene-01.png")
    assert h.one(IMAGE, {"channel_id": ch, "prompt": "x", "aspect_ratio": "9:16", "width": 1080, "height": 1920,
                         "output_path": img})["ok"] is True
    body = {"operation": "submit", "channel_id": ch, "image_path": img, "prompt": "slow zoom", "duration_s": 5, "aspect_ratio": "9:16"}
    if variant:
        body["mock_variant"] = variant
    return h.one(CLIP, body)


def test_clip_submit_then_poll_stores_the_clip_and_settles(h, ch):
    sub = submit(h, ch)
    assert sub["ok"] is True and sub["result"]["poll_after_seconds"] >= 10, sub
    assert entry(h, sub)["status"] == "reserved"
    path = work("video_clips/scene-01.mp4")
    out = h.one(CLIP, {"operation": "poll", "job_id": sub["result"]["job_id"], "output_path": path})
    assert out["ok"] is True and out["result"]["status"] == "done" and out["result"]["path"] == path, out
    assert abs(out["result"]["duration_ms"] - 5000) <= 100 and (out["result"]["width"], out["result"]["height"]) == (1080, 1920)
    assert entry(h, out) == {"capability": "video_clip", "provider": "mock", "status": "settled", "actual": 0}
    assert out["usage"] == {"video_second": 5}


def test_clip_running_failed_and_refused_jobs(h, ch):
    pending = submit(h, ch, "pending")
    out = h.one(CLIP, {"operation": "poll", "job_id": pending["result"]["job_id"], "output_path": work("p.mp4")})
    assert out["ok"] is True and out["result"]["status"] == "running" and entry(h, out)["status"] == "reserved"

    failing = submit(h, ch, "fail_scene_04")
    ok = h.one(CLIP, {"operation": "poll", "job_id": failing["result"]["job_id"], "output_path": work("video_clips/scene-01.mp4")})
    assert ok["result"]["status"] == "done", ok
    failing = submit(h, ch, "fail_scene_04")
    bad = h.one(CLIP, {"operation": "poll", "job_id": failing["result"]["job_id"], "output_path": work("video_clips/scene-04.mp4")})
    assert bad["ok"] is True and bad["result"]["status"] == "failed" and bad["result"]["error"]["code"] == "provider_failed", bad
    assert entry(h, bad)["status"] == "released"  # nothing delivered, nothing charged

    assert_error(submit(h, ch, "refuse"), "provider_refused", retryable=False)
    assert_error(h.one(CLIP, {"operation": "poll", "job_id": "not-json", "output_path": work("x.mp4")}), "invalid_input", retryable=False)


# ---- cap-tts -----------------------------------------------------------------------------------
def test_tts_mock_returns_audio_and_a_character_alignment(h, ch):
    assert len(TEXT_20S) == 280
    path = work("audio/scene-01.mp3")
    out = h.one(TTS, {"channel_id": ch, "text": TEXT_20S, "voice": {}, "output_path": path, "next_text": "Next scene."})
    assert out["ok"] is True, out
    r = out["result"]
    assert r["path"] == path and r["alignment_path"] == path.replace(".mp3", ".alignment.json") and r["characters"] == 280
    assert abs(r["duration_ms"] - 20000) <= 200, r
    alignment = json.loads(h.read_work_file(r["alignment_path"]))
    assert "".join(alignment["characters"]) == TEXT_20S
    ends = alignment["character_end_times_seconds"]
    assert ends == sorted(ends) and ends[-1] * 1000 <= r["duration_ms"]
    assert out["usage"] == {"tts_1k_chars": 0.28} and entry(h, out)["status"] == "settled"


def test_tts_speed_and_slow_variant_change_the_length(h, ch):
    base = {"channel_id": ch, "text": TEXT_20S, "voice": {}}
    fast = h.one(TTS, {**base, "speed": 1.25, "output_path": work("f.mp3")})["result"]["duration_ms"]
    slow = h.one(TTS, {**base, "mock_variant": "slow", "output_path": work("s.mp3")})["result"]["duration_ms"]
    assert fast < 18000 < 20000 < slow, (fast, slow)


def test_tts_checks_before_any_request(h, ch):
    base = {"channel_id": ch, "voice": {}, "output_path": work("x.mp3")}
    assert_error(h.one(TTS, {**base, "text": "a" * 5001}), "text_too_long", retryable=False)
    assert_error(h.one(TTS, {**base, "text": "hi", "speed": 3}), "invalid_input", retryable=False)
    assert_error(h.one(TTS, {**base, "text": "hi", "output_path": "/work/x.wav"}), "invalid_path", retryable=False)
    # A live provider without the channel's voice ID is refused before anything is reserved or sent.
    c = h.active_channel()["id"]
    channel_config(h, c, "tts", "elevenlabs", "eleven_multilingual_v2")
    assert_error(h.one(TTS, {**base, "channel_id": c, "text": "hi"}), "voice_not_configured", retryable=False)
    assert h.val(f"SELECT count(*) FROM cost_entries WHERE channel_id = {c}") == 0


def test_tts_provider_is_switched_per_channel_and_priced(h):
    """Another provider row for one channel (here a second mock) replaces the default without workflow changes."""
    c = h.active_channel()["id"]
    channel_config(h, c, "tts", "mock_alt", "mock-alt-voice", price=0.5, unit="tts_1k_chars")
    out = h.one(TTS, {"channel_id": c, "text": TEXT_20S, "voice": {}, "output_path": work("alt.mp3")})
    assert out["ok"] is True and out["provider"] == "mock_alt" and out["model"] == "mock-alt-voice", out
    assert entry(h, out) == {"capability": "tts", "provider": "mock_alt", "status": "settled", "actual": 0.14}


def test_tts_over_budget_is_refused_and_writes_nothing(h):
    c = h.active_channel()["id"]
    channel_config(h, c, "tts", "mock_alt", f"mock-dear-{uuid.uuid4().hex[:6]}", price=999999, unit="tts_1k_chars")
    path = work("dear.mp3")
    out = h.one(TTS, {"channel_id": c, "text": TEXT_20S, "voice": {}, "output_path": path})
    assert_error(out, "budget_exceeded_day", retryable=False)
    assert h.read_work_file(path) is None
    assert h.val(f"SELECT count(*) FROM cost_entries WHERE channel_id = {c} AND status IN ('reserved', 'settled')") == 0


# ---- ElevenLabs images and clips (test-elevenlabs-mock stands in for the API) ----------------------
EL_BASE = "http://localhost:5678/webhook/test-elevenlabs"


def el_config(h, c: int, capability: str, model: str, params: dict, price: float, unit: str) -> None:
    """An ElevenLabs configuration for one channel, pointed at the test stack's stand-in API, with a price."""
    h.exec(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
               VALUES ('{capability}', 'default', {c}, 'elevenlabs', '{model}', '{json.dumps({"base_url": EL_BASE, **params})}', true);
               INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
               VALUES ('elevenlabs', '{model}', '{unit}', {price}, '2026-01-01') ON CONFLICT DO NOTHING;""")


def statuses(h, c: int) -> list[str]:
    return [r["s"] for r in h.q(f"SELECT status::text AS s FROM cost_entries WHERE channel_id = {c} ORDER BY id")]


def test_elevenlabs_image_is_fitted_to_the_scene_size_and_settled(h):
    c = h.active_channel()["id"]
    el_config(h, c, "image", "gemini-3-pro-image", {"poll_seconds": 2}, 0.04, "image")
    path = work("images/scene-01.png")
    out = h.one(IMAGE, {"channel_id": c, "prompt": "A loaf of bread in an oven", "negative_prompt": "text",
                        "aspect_ratio": "16:9", "width": 1920, "height": 1080, "output_path": path})
    assert out["ok"] is True and (out["provider"], out["model"]) == ("elevenlabs", "gemini-3-pro-image"), out
    # The stand-in returns a 1376x768 JPEG, as an aspect-ratio provider does; the scene gets a 1920x1080 PNG.
    assert (out["result"]["width"], out["result"]["height"]) == (1920, 1080), out
    check = h.one(RENDERER, {"operation": "image_check", "path": path, "expected_width": 1920, "expected_height": 1080})
    assert check["result"] == {"ok": True, "issues": []}, check
    assert entry(h, out) == {"capability": "image", "provider": "elevenlabs", "status": "settled", "actual": 0.04}


def test_elevenlabs_image_refused_or_never_ready_releases_the_reservation(h):
    c = h.active_channel()["id"]
    el_config(h, c, "image", "gemini-3.1-flash-image", {"poll_seconds": 2, "timeout_ms": 4000}, 0.04, "image")
    base = {"channel_id": c, "aspect_ratio": "9:16", "width": 1080, "height": 1920}
    assert_error(h.one(IMAGE, {**base, "prompt": "bread el:moderated", "output_path": work("m.png")}), "provider_refused", retryable=False)
    assert_error(h.one(IMAGE, {**base, "prompt": "bread el:pending", "output_path": work("p.png")}), "provider_timeout", retryable=True)
    assert_error(h.one(IMAGE, {**base, "prompt": "bread el:error500", "output_path": work("e.png")}), "provider_unavailable", retryable=True)
    assert statuses(h, c) == ["released", "released", "released"]


def el_clip(h, c: int, prompt: str = "slow zoom", duration_s: int = 5) -> dict:
    img = work("images/scene-01.png")
    assert h.one(IMAGE, {"channel_id": c, "prompt": "x", "aspect_ratio": "9:16", "width": 1080, "height": 1920,
                         "output_path": img})["ok"] is True  # the default image provider (mock) for this channel
    return h.one(CLIP, {"operation": "submit", "channel_id": c, "image_path": img, "prompt": prompt,
                        "duration_s": duration_s, "aspect_ratio": "9:16"})


def test_elevenlabs_clip_orders_the_next_model_length_and_settles_it(h):
    c = h.active_channel()["id"]
    el_config(h, c, "video_clip", "veo-3.1-fast-generate-001", {"durations": [4, 6, 8], "poll_after_seconds": 30}, 0.1, "video_second")
    sub = el_clip(h, c)  # the stand-in refuses anything but 4/6/8 s, generate_audio false and an inline start frame
    assert sub["ok"] is True and sub["usage"] == {"video_second": 6} and sub["result"]["poll_after_seconds"] == 30, sub
    assert json.loads(sub["result"]["job_id"])["p"] == "elevenlabs" and entry(h, sub)["status"] == "reserved"
    path = work("video_clips/scene-01.mp4")
    out = h.one(CLIP, {"operation": "poll", "job_id": sub["result"]["job_id"], "output_path": path})
    assert out["ok"] is True and out["result"]["status"] == "done" and out["result"]["path"] == path, out
    assert (out["result"]["width"], out["result"]["height"]) == (1080, 1920)
    assert entry(h, out) == {"capability": "video_clip", "provider": "elevenlabs", "status": "settled", "actual": 0.6}


def test_elevenlabs_clip_running_moderated_and_refused_requests(h):
    c = h.active_channel()["id"]
    el_config(h, c, "video_clip", "veo-3.1-generate-001", {}, 0.1, "video_second")
    pending = el_clip(h, c, "slow zoom el:pending")
    out = h.one(CLIP, {"operation": "poll", "job_id": pending["result"]["job_id"], "output_path": work("p.mp4")})
    assert out["ok"] is True and out["result"]["status"] == "running" and entry(h, out)["status"] == "reserved", out
    moderated = el_clip(h, c, "slow zoom el:moderated")
    bad = h.one(CLIP, {"operation": "poll", "job_id": moderated["result"]["job_id"], "output_path": work("m.mp4")})
    assert bad["ok"] is True and bad["result"]["status"] == "failed" and bad["result"]["error"]["code"] == "provider_refused", bad
    assert entry(h, bad)["status"] == "released"
    # With sound turned on in the params the stand-in answers 422, as the API does for a bad request.
    h.exec(f"UPDATE provider_configs SET params = params || '{{\"request\": {{\"generate_audio\": true}}}}' WHERE channel_id = {c} AND provider = 'elevenlabs';")
    assert_error(el_clip(h, c, duration_s=10), "provider_error", retryable=False)
    assert statuses(h, c)[-1] == "released"
