"""T081: full renders for both formats - size, A/V length, audio, Shorts-only burn-in, repeatability, scratch."""

from __future__ import annotations

import subprocess

import pytest
from PIL import Image, ImageChops, ImageStat

from app import render
from app.common import RendererError
from tests.conftest import clip, picture, tone

ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: Default,DejaVu Sans,110,&H00FFFFFF,&H00000000,&H00000000,1,0,1,6,0,2,60,60,300

[Events]
Format: Layer, Start, End, Style, Text
Dialogue: 0,0:00:00.00,0:00:04.00,Default,BREAD BROWNS
"""


def build(work, fmt: str, captions: bool = False, key: str = "v1/1/x", logo: bool = False) -> dict:
    w, h = (1080, 1920) if fmt == "short" else (1920, 1080)
    (work / "v" / "images").mkdir(parents=True, exist_ok=True)
    picture(work / "v" / "images" / "scene-01.png", w, h)
    picture(work / "v" / "images" / "scene-03.png", w, h)
    clip(work / "v" / "clip-02.mp4", 1.5, w // 2, h // 2, audio=False)
    tone(work / "v" / "voiceover.mp3", 4.2)
    spec = {
        "idempotency_key": key, "format": fmt, "width": w, "height": h, "fps": 30,
        "scenes": [
            {"scene_no": 1, "visual_type": "image_motion", "visual_path": str(work / "v/images/scene-01.png"), "duration_ms": 1400,
             "motion": "zoom_in", "onscreen_text": "Why bread browns", "fade_ms": 200},
            {"scene_no": 2, "visual_type": "clip", "visual_path": str(work / "v/clip-02.mp4"), "duration_ms": 1400, "motion": "none"},
            {"scene_no": 3, "visual_type": "image", "visual_path": str(work / "v/images/scene-03.png"), "duration_ms": 1400,
             "motion": "pan_right"},
        ],
        "voiceover_path": str(work / "v/voiceover.mp3"),
        "output_path": str(work / "v/final_video.mp4"),
        "quality": {"crf": 28, "preset": "veryfast"},
    }
    if captions:
        (work / "v" / "intermediate").mkdir(exist_ok=True)
        (work / "v" / "intermediate" / "captions.ass").write_text(ASS)
        spec["burn_captions_path"] = str(work / "v/intermediate/captions.ass")
    if logo:
        picture(work / "v" / "logo.png", 300, 300)
        spec["branding"] = {"logo_path": str(work / "v/logo.png"), "logo_corner": "top_right"}
    return spec


def frame(path: str, at: float, out) -> Image.Image:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(at), "-i", path, "-frames:v", "1", str(out)], check=True, timeout=60)
    return Image.open(out).convert("RGB")


@pytest.mark.parametrize("fmt", ["short", "long"])
def test_render_has_the_format_size_and_the_voiceover_length(work, fmt):
    spec = build(work, fmt, captions=fmt == "short", logo=True)
    out = render.render(spec, lambda _: None, lambda _: None)
    p = out["probe"]
    w, h = (1080, 1920) if fmt == "short" else (1920, 1080)
    assert (p["width"], p["height"], p["fps"], p["video_codec"]) == (w, h, 30.0, "h264")
    assert p["has_audio"] and p["decodes_fully"]
    assert abs(p["duration_ms"] - 4200) <= 500 and abs(p["audio_duration_ms"] - 4200) <= 500  # AC-901
    assert out["stats"] == {"segments": 3, "segments_reused": 0, "frames": 126}
    with open(spec["output_path"], "rb") as f:
        head = f.read(64)
    assert b"moov" in head or head[4:8] == b"ftyp"  # +faststart puts moov before mdat
    assert (work / "v" / "intermediate" / "render" / "segments").is_dir()


def test_captions_are_burned_only_when_given(work):
    spec = build(work, "short", captions=True)
    plain = dict(spec, burn_captions_path=None, output_path=str(work / "v/plain.mp4"), idempotency_key="p")
    render.render(spec, lambda _: None, lambda _: None)
    render.render(plain, lambda _: None, lambda _: None)
    a = frame(spec["output_path"], 2.0, work / "a.png")
    b = frame(plain["output_path"], 2.0, work / "b.png")
    box = (100, 1300, 980, 1650)  # where the bottom-aligned caption sits
    diff = ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box)).convert("L")).mean[0]
    top = ImageStat.Stat(ImageChops.difference(a.crop((0, 400, 1080, 700)), b.crop((0, 400, 1080, 700))).convert("L")).mean[0]
    assert diff > 8 and top < 2, (diff, top)


def test_long_form_refuses_burned_captions(work):
    spec = build(work, "long", captions=True)
    with pytest.raises(RendererError) as exc:
        render.render(spec, lambda _: None, lambda _: None)
    assert exc.value.code == "invalid_spec"


def test_second_render_reuses_segments_and_matches(work):
    spec = build(work, "long")
    first = render.render(spec, lambda _: None, lambda _: None)
    again = render.render(dict(spec, idempotency_key="v1/2/x"), lambda _: None, lambda _: None)
    assert again["stats"]["segments_reused"] == 3
    a, b = first["probe"], again["probe"]
    assert (a["width"], a["height"], a["duration_ms"]) == (b["width"], b["height"], b["duration_ms"])  # FR-905
    changed = dict(spec, idempotency_key="v1/3/x")
    changed["scenes"] = [dict(s) for s in spec["scenes"]]
    changed["scenes"][2]["motion"] = "zoom_out"
    assert render.render(changed, lambda _: None, lambda _: None)["stats"]["segments_reused"] == 2


def test_missing_input_and_wrong_size_are_named(work):
    spec = build(work, "short")
    spec["scenes"][1]["visual_path"] = str(work / "v/missing.mp4")
    with pytest.raises(RendererError) as exc:
        render.render(spec, lambda _: None, lambda _: None)
    assert exc.value.code == "missing_input" and "scene 2" in exc.value.message
    with pytest.raises(RendererError) as exc:
        render.render(dict(build(work, "short"), width=1920, height=1080), lambda _: None, lambda _: None)
    assert exc.value.code == "invalid_spec"


def test_scratch_removal_is_limited_to_render_folders(work, client):
    spec = build(work, "short")
    render.render(spec, lambda _: None, lambda _: None)
    assert client.post("/scratch/remove", json={"path": str(work / "v")}).json()["code"] == "invalid_path"
    r = client.post("/scratch/remove", json={"path": str(work / "v/intermediate/render")}).json()
    assert r["removed"] is True and r["files"] >= 3 and not (work / "v" / "intermediate" / "render").exists()
    assert (work / "v" / "final_video.mp4").exists()
    assert client.post("/scratch/remove", json={"path": str(work / "v/intermediate/render")}).json()["removed"] is False


def test_job_api_renders_end_to_end(work):
    from fastapi.testclient import TestClient

    from app import main
    spec = build(work, "short", key="api/1")
    with TestClient(main.app) as c:
        sub = c.post("/jobs", json=spec)
        assert sub.status_code == 202 and sub.json()["status"] in ("queued", "running")
        assert c.post("/jobs", json=spec).status_code == 409
        main.engine.wait_idle(120)
        job = c.get(f"/jobs/{sub.json()['job_id']}").json()
    assert job["status"] == "succeeded" and job["output_path"] == spec["output_path"] and job["probe"]["has_audio"], job
