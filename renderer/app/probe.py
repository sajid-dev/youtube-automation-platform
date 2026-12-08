"""POST /probe (media facts and technical checks), POST /image-check (generated image usability) and
POST /image-fit (a generated image brought to the size a scene needs).

Contract: specs/001-youtube-automation-pipeline/contracts/renderer-api.yaml (ProbeResult).
"""

from __future__ import annotations

import hashlib
import os
import re

from PIL import Image, ImageStat, UnidentifiedImageError

from .common import RendererError, ffprobe, input_file, output_file, run, seconds_ms

# A frame counts as silent below -50 dBFS for at least 300 ms (same thresholds as validation, M5).
SILENCE = "silencedetect=noise=-50dB:duration=0.3"
DECODE_ERROR = re.compile(r"(error while decoding|invalid data|corrupt|truncat|non-existing|concealing)", re.I)
UNIFORM_STDDEV = 4.0  # grey-level standard deviation below which an image is treated as blank


def sha256(full: str) -> str:
    h = hashlib.sha256()
    with open(full, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fps(stream: dict) -> float | None:
    rate = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/0"
    try:
        num, den = (float(x) for x in rate.split("/"))
        return round(num / den, 3) if den and num else None
    except ValueError:
        return None


def audio_measures(full: str, duration_ms: int | None) -> tuple[float | None, int | None, bool, str]:
    """One decoding pass: integrated loudness (EBU R128), longest silence, and whether it decodes cleanly."""
    proc = run(["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-i", full, "-map", "0:a:0",
                "-af", f"{SILENCE},ebur128=framelog=verbose", "-f", "null", "-"])
    err = proc.stderr
    lufs = None
    m = re.findall(r"^\s*I:\s+(-?[\d.]+|-inf) LUFS", err, re.M)
    if m and m[-1] != "-inf":
        lufs = float(m[-1])
    silences = [seconds_ms(x) or 0 for x in re.findall(r"silence_duration:\s*([\d.]+)", err)]
    starts = re.findall(r"silence_start:\s*(-?[\d.]+)", err)
    ends = re.findall(r"silence_end:", err)
    if len(starts) > len(ends) and duration_ms is not None:  # silence that runs to the end of the file
        silences.append(max(duration_ms - (seconds_ms(starts[-1]) or 0), 0))
    clean = proc.returncode == 0 and not DECODE_ERROR.search(err)
    return lufs, (max(silences) if silences else 0), clean, err


def decodes(full: str) -> bool:
    proc = run(["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-i", full, "-f", "null", "-"])
    return proc.returncode == 0 and not DECODE_ERROR.search(proc.stderr) and not proc.stderr.strip()


def probe(path: str) -> dict:
    full = input_file(path)
    info = ffprobe(full)
    streams = info.get("streams", [])
    if not streams:
        raise RendererError("ffmpeg_failed", f"{path!r} has no media streams")
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = info.get("format", {})
    duration_ms = seconds_ms(fmt.get("duration")) or 0
    still = video is not None and audio is None and (video.get("codec_name") in ("png", "mjpeg", "webp", "bmp")
                                                     or fmt.get("format_name", "").endswith("_pipe"))
    result = {
        "duration_ms": 0 if still else duration_ms,
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "fps": None if still or not video else fps(video),
        "video_codec": video.get("codec_name") if video else None,
        "has_audio": audio is not None,
        "audio_duration_ms": None,
        "integrated_lufs": None,
        "max_silence_ms": None,
        "decodes_fully": False,
        "bytes": os.path.getsize(full),
        "sha256": sha256(full),
    }
    if audio is not None:
        result["audio_duration_ms"] = seconds_ms(audio.get("duration")) or duration_ms
        lufs, silence, clean, _ = audio_measures(full, result["audio_duration_ms"])
        result["integrated_lufs"], result["max_silence_ms"] = lufs, silence
        result["decodes_fully"] = clean and (video is None or decodes(full))
    else:
        result["decodes_fully"] = decodes(full)
    return result


def image_check(path: str, expected_width: int, expected_height: int) -> dict:
    full = input_file(path)
    issues: list[str] = []
    try:
        with Image.open(full) as img:
            img.verify()
        with Image.open(full) as img:
            img.load()
            width, height = img.size
            grey = img.convert("L")
            stddev = ImageStat.Stat(grey).stddev[0]
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        return {"ok": False, "issues": [f"the file is not a readable image ({exc.__class__.__name__})"]}
    if (width, height) != (expected_width, expected_height):
        issues.append(f"size {width}x{height}, expected {expected_width}x{expected_height}")
    if stddev < UNIFORM_STDDEV:
        issues.append(f"the image is blank or nearly uniform (grey-level deviation {stddev:.1f})")
    return {"ok": not issues, "issues": issues}


def image_fit(path: str, width: int, height: int, output_path: str | None = None) -> dict:
    """Scale an image to cover width x height, centre-crop the rest and write it as PNG.

    Providers that take an aspect ratio instead of a size (ElevenLabs, Nano Banana Pro) return pictures of
    their own size and format (JPEG, WebP, PNG); the scene and thumbnail stages need exact sizes in PNG.
    An image already at the size and in PNG is left as it is.
    """
    full = input_file(path)
    target = output_file(output_path) if output_path else full
    try:
        with Image.open(full) as img:
            img.load()
            src_w, src_h = img.size
            fmt = img.format
            if (src_w, src_h) == (width, height) and fmt == "PNG" and target == full:
                return {"path": path, "width": width, "height": height, "source_width": src_w,
                        "source_height": src_h, "source_format": fmt, "changed": False}
            rgb = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise RendererError("invalid_input", f"{path!r} is not a readable image ({exc.__class__.__name__})") from exc
    scale = max(width / src_w, height / src_h)
    cover_w, cover_h = max(width, round(src_w * scale)), max(height, round(src_h * scale))
    resized = rgb.resize((cover_w, cover_h), Image.Resampling.LANCZOS)
    left, top = (cover_w - width) // 2, (cover_h - height) // 2
    fitted = resized.crop((left, top, left + width, top + height))
    tmp = target + ".fit.tmp"
    try:
        fitted.save(tmp, format="PNG")
        os.replace(tmp, target)
    except OSError as exc:
        raise RendererError("write_failed", f"could not write {output_path or path!r}: {exc}", retryable=True) from exc
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"path": output_path or path, "width": width, "height": height, "source_width": src_w,
            "source_height": src_h, "source_format": fmt, "changed": True}
