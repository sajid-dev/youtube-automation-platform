"""Shared test helpers: a temporary WORK_ROOT and small generated media (FFmpeg and Pillow in the image)."""

from __future__ import annotations

import json
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app import common, main


@pytest.fixture()
def work(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK_ROOT", str(tmp_path))
    return tmp_path


@pytest.fixture()
def client(work):
    return TestClient(main.app)


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", *args], check=True, timeout=60)


def tone(path, seconds: float, freq: int = 440, volume_db: float = -20.0, fmt: str = "mp3") -> str:
    """A sine tone; MP3 at 64 kbps or WAV."""
    codec = ["-c:a", "libmp3lame", "-b:a", "64k"] if fmt == "mp3" else ["-c:a", "pcm_s16le"]
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=44100:duration={seconds}",
           "-af", f"volume={volume_db}dB", "-ac", "1", *codec, str(path))
    return str(path)


def clip(path, seconds: float, width: int, height: int, audio: bool = True) -> str:
    args = ["-f", "lavfi", "-i", f"testsrc2=size={width}x{height}:rate=30:duration={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-c:a", "aac", "-shortest"]
    ffmpeg(*args, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path))
    return str(path)


def picture(path, width: int, height: int, blank: bool = False) -> str:
    img = Image.new("RGB", (width, height), (40, 90, 160))
    if not blank:
        d = ImageDraw.Draw(img)
        for i in range(0, width, max(width // 8, 1)):
            d.rectangle([i, 0, i + width // 16, height], fill=(230, 180, 60))
        d.ellipse([width // 4, height // 4, width * 3 // 4, height * 3 // 4], fill=(200, 40, 60))
    img.save(str(path))
    return str(path)


def alignment(path, text: str, seconds: float, lead: float = 0.05, tail: float = 0.15) -> str:
    """ElevenLabs-style character alignment spread evenly over the speech part of `seconds`."""
    n = len(text)
    span = (seconds - lead - tail) / n
    data = {"characters": list(text),
            "character_start_times_seconds": [round(lead + i * span, 3) for i in range(n)],
            "character_end_times_seconds": [round(lead + (i + 1) * span, 3) for i in range(n)]}
    path.write_text(json.dumps(data))
    return str(path)
