"""T079: per-scene segments - every motion at the exact length and size, clips trimmed and looped, caching."""

from __future__ import annotations

import json
import subprocess

import pytest

from app import segments, templates
from app.common import RendererError
from app.probe import probe
from tests.conftest import clip, picture

QUALITY = {"crf": 28, "preset": "veryfast"}


def frames_of(path: str) -> tuple[int, int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                          "stream=nb_read_frames,width,height", "-of", "json", path], capture_output=True, text=True, check=True)
    s = json.loads(out.stdout)["streams"][0]
    return int(s["nb_read_frames"]), s["width"], s["height"]


def scene(**kw) -> dict:
    s = {"scene_no": 1, "visual_type": "image_motion", "motion": "none", "fade_ms": 250, "onscreen_text": None}
    s.update(kw)
    s["_visual_full"] = s.pop("full")
    return s


@pytest.mark.parametrize("fmt", ["short", "long"])
@pytest.mark.parametrize("motion", templates.MOTIONS)
def test_each_motion_renders_exact_frames_and_size(work, fmt, motion):
    t = templates.template(fmt)
    img = picture(work / "img.png", t["width"], t["height"])
    s = scene(full=img, motion=motion, onscreen_text="Heat makes the crust" if motion == "zoom_in" else None)
    out, reused = segments.render_segment(s, 37, fmt, t["width"], t["height"], str(work / "render"), None, QUALITY, lambda _: None)
    assert not reused
    assert frames_of(out) == (37, t["width"], t["height"])
    assert not probe(out)["has_audio"]  # segments carry no sound


def test_clips_are_trimmed_or_looped_to_length_and_scaled(work):
    src = clip(work / "c.mp4", 2, 640, 360, audio=True)
    t = templates.template("short")
    s = scene(full=src, visual_type="clip")
    out, _ = segments.render_segment(s, 75, "short", t["width"], t["height"], str(work / "render"), None, QUALITY, lambda _: None)
    assert frames_of(out) == (75, 1080, 1920)  # 2.5 s from a 2 s clip: looped
    s2 = scene(full=src, visual_type="clip", scene_no=2)
    out2, _ = segments.render_segment(s2, 30, "short", t["width"], t["height"], str(work / "render"), None, QUALITY, lambda _: None)
    assert frames_of(out2) == (30, 1080, 1920)  # 1 s: trimmed


def test_logo_and_text_change_the_cache_key_and_unchanged_scenes_are_reused(work):
    t = templates.template("long")
    img = picture(work / "img.png", 1920, 1080)
    logo = picture(work / "logo.png", 200, 200)
    logs = []
    s = scene(full=img, motion="pan_left")
    a, reused_a = segments.render_segment(s, 30, "long", 1920, 1080, str(work / "render"), None, QUALITY, logs.append)
    b, reused_b = segments.render_segment(dict(s), 30, "long", 1920, 1080, str(work / "render"), None, QUALITY, logs.append)
    assert a == b and not reused_a and reused_b
    with_logo = {"full": logo, "sha": "x" * 64, "corner": "bottom_left"}
    c, reused_c = segments.render_segment(dict(s), 30, "long", 1920, 1080, str(work / "render"), with_logo, QUALITY, logs.append)
    d, _ = segments.render_segment({**s, "onscreen_text": "New"}, 30, "long", 1920, 1080, str(work / "render"), None, QUALITY, logs.append)
    assert len({a, c, d}) == 3 and not reused_c and frames_of(c) == (30, 1920, 1080)


def test_frame_counts_follow_cumulative_boundaries():
    assert segments.frame_counts([1000, 1000, 1000]) == [30, 30, 30]
    counts = segments.frame_counts([1017, 1017, 1017])  # 30.51 frames each
    assert sum(counts) == round(3051 * 30 / 1000) and max(counts) - min(counts) <= 1
    with pytest.raises(RendererError):
        segments.frame_counts([10])
