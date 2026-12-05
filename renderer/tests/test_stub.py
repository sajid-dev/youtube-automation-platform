"""The test stack's stub rendering keeps everything the workflows rely on: size, frame count, duration,
audio, jobs and segment reuse. Real pictures are covered by test_render.py and test_segments.py."""

from __future__ import annotations

import pytest

from app import render
from tests.test_render import build


@pytest.mark.parametrize("fmt", ["short", "long"])
def test_stub_render_keeps_size_length_and_audio(work, fmt, monkeypatch):
    monkeypatch.setenv("RENDER_STUB", "1")
    spec = build(work, fmt, captions=fmt == "short", logo=True)
    out = render.render(spec, lambda _: None, lambda _: None)
    p = out["probe"]
    assert (p["width"], p["height"], p["fps"]) == ((1080, 1920, 30.0) if fmt == "short" else (1920, 1080, 30.0))
    assert p["has_audio"] and p["decodes_fully"] and abs(p["duration_ms"] - 4200) <= 500
    assert out["stats"] == {"segments": 3, "segments_reused": 0, "frames": 126}
    assert render.render(dict(spec, idempotency_key="v1/2/x"), lambda _: None, lambda _: None)["stats"]["segments_reused"] == 3


def test_stub_segments_are_never_reused_by_a_real_render(work, monkeypatch):
    monkeypatch.setenv("RENDER_STUB", "1")
    spec = build(work, "long")
    render.render(spec, lambda _: None, lambda _: None)
    monkeypatch.delenv("RENDER_STUB")
    assert render.render(dict(spec, idempotency_key="v1/2/x"), lambda _: None, lambda _: None)["stats"]["segments_reused"] == 0
