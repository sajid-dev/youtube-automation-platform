"""Regenerates the mock media fixtures (T057). Needs FFmpeg and Pillow: run it in the renderer image.

    docker build --target base -t ytauto-renderer:fixtures renderer/
    docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo" -w /repo ytauto-renderer:fixtures \
        python scripts/make-media-fixtures.py

Writes fixtures/image/, fixtures/video_clip/, fixtures/tts/ (with tts/index.json of exact decoded
durations). The output is deterministic apart from encoder metadata; fixtures/README.md documents it.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1] / "fixtures"
SIZES = {"9x16": (1080, 1920), "16x9": (1920, 1080)}
# What an aspect-ratio provider (ElevenLabs, Nano Banana Pro at 1K) returns: its own size, JPEG. The mock
# ElevenLabs API of the test stack serves these, so cap-image must fit them to the scene size.
PROVIDER_SIZES = {"9x16": (768, 1376), "16x9": (1376, 768)}
TTS_SECONDS = list(range(1, 21)) + list(range(22, 61, 2))


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", *args], check=True)


def image(path: Path, size: tuple[int, int], blank: bool) -> None:
    w, h = size
    img = Image.new("RGB", size, (28, 64, 120))
    if not blank:
        d = ImageDraw.Draw(img)
        for y in range(h):  # vertical gradient
            d.line([(0, y), (w, y)], fill=(28 + y * 120 // h, 64 + y * 60 // h, 120))
        d.ellipse([w // 5, h // 3, w * 4 // 5, h // 3 + w * 3 // 5], fill=(232, 176, 64))
        d.rectangle([w // 10, h * 3 // 4, w * 9 // 10, h * 3 // 4 + h // 20], fill=(210, 60, 70))
    img.save(path, optimize=True)


def clip(path: Path, size: tuple[int, int]) -> None:
    w, h = size
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=size={w // 2}x{h // 2}:rate=30:duration=5", "-vf", f"scale={w}:{h}",
           "-c:v", "libx264", "-preset", "veryslow", "-crf", "38", "-pix_fmt", "yuv420p", "-an",
           "-movflags", "+faststart", str(path))


def decoded_ms(path: Path) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "x.wav"
        ffmpeg("-i", str(path), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(wav))
        with wave.open(str(wav)) as fh:
            return round(fh.getnframes() * 1000 / fh.getframerate())


def tone(path: Path, seconds: int) -> None:
    # A 220 Hz tone with a slow tremolo, about -26 LUFS: loud enough for loudness normalization, no silences.
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency=220:sample_rate=16000:duration={seconds}",
           "-af", "volume=-8dB,tremolo=f=3:d=0.4", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "16k", str(path))


def main() -> None:
    for kind in ("image", "video_clip", "tts"):
        (ROOT / kind).mkdir(parents=True, exist_ok=True)
    for name, size in SIZES.items():
        image(ROOT / "image" / f"{name}.png", size, blank=False)
        image(ROOT / "image" / f"{name}--blank.png", size, blank=True)
        clip(ROOT / "video_clip" / f"{name}.mp4", size)
    for name, size in PROVIDER_SIZES.items():
        image(ROOT / "image" / f"provider-{name}.jpg", size, blank=False)
    index = []
    for s in TTS_SECONDS:
        p = ROOT / "tts" / f"tone-{s:02d}s.mp3"
        tone(p, s)
        index.append({"file": p.name, "duration_ms": decoded_ms(p)})
    (ROOT / "tts" / "index.json").write_text(json.dumps({"schema_version": 1, "files": index}, indent=1) + "\n")
    for p in sorted(ROOT.rglob("*")):
        if p.is_file() and p.parent.name in ("image", "video_clip", "tts"):
            assert p.stat().st_size < 2 * 1024 * 1024, p
    print("fixtures written:", sum(1 for _ in ROOT.rglob("*.*")), "files;",
          round(sum(f.stat().st_size for f in ROOT.rglob("*") if f.is_file()) / 1e6, 2), "MB in fixtures/")


if __name__ == "__main__":
    os.umask(0o022)
    main()
