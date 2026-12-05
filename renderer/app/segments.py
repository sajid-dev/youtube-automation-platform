"""Per-scene segment rendering (plan.md §8; T079).

A segment is one scene's picture for exactly its number of frames: a still image with a camera motion, a
still without motion, or a clip trimmed or looped to length. Fades, on-screen text and the channel logo
are applied here too. Segments carry no audio (the voiceover is added at assembly).

Each segment is cached under <render_dir>/segments/<key>.mp4 where the key hashes everything that
affects its pixels (input file contents, frames, motion, text, fade, logo, encoder settings, template
version). A retry or re-render therefore only renders scenes whose inputs changed (FR-905).
"""

from __future__ import annotations

import hashlib
import json
import os

from . import templates
from .common import RendererError, ffmpeg_failed, make_dirs, run
from .probe import sha256

SEGMENT_TIMEOUT_S = 900


def cache_key(scene: dict, frames: int, fmt: str, width: int, height: int, visual_sha: str,
              logo: dict | None, quality: dict) -> str:
    parts = {
        "v": templates.TEMPLATE_VERSION, "fmt": fmt, "w": width, "h": height, "fps": templates.FPS, "frames": frames,
        "type": scene["visual_type"], "visual": visual_sha, "motion": scene.get("motion") or "none",
        "text": scene.get("onscreen_text") or "", "fade": scene.get("fade_ms", 250),
        "logo": logo and {"sha": logo["sha"], "corner": logo["corner"]},
        "crf": quality["crf"], "preset": quality["preset"],
    }
    if templates.stub_mode():
        parts["stub"] = True  # a stub segment is never reused by a real render
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:32]


def video_chain(scene: dict, frames: int, fmt: str, width: int, height: int, textfile: str | None) -> tuple[list[str], str]:
    """Input arguments and the filter chain for the scene's picture (input 0)."""
    motion = scene.get("motion") or "none"
    if scene["visual_type"] == "clip":
        inputs = ["-stream_loop", "-1", "-i", scene["_visual_full"]]
        chain = f"fps={templates.FPS},{templates.cover(width, height)}"
    elif motion == "none":
        inputs = ["-loop", "1", "-framerate", str(templates.FPS), "-i", scene["_visual_full"]]
        chain = templates.cover(width, height)
    else:
        inputs = ["-i", scene["_visual_full"]]
        chain = templates.camera(motion, width, height, frames)
    chain += ",format=yuv420p"
    fade_s = max(int(scene.get("fade_ms", 250)), 0) / 1000
    length_s = frames / templates.FPS
    if fade_s > 0 and 2 * fade_s < length_s:
        chain += f",fade=t=in:st=0:d={fade_s:.3f},fade=t=out:st={length_s - fade_s:.3f}:d={fade_s:.3f}"
    if textfile:
        chain += "," + templates.text_filter(textfile, fmt, width, height)
    return inputs, chain


def render_segment(scene: dict, frames: int, fmt: str, width: int, height: int, render_dir: str,
                   logo: dict | None, quality: dict, log) -> tuple[str, bool]:
    """Returns (segment path, reused). `scene["_visual_full"]` is the checked absolute input path."""
    folder = os.path.join(render_dir, "segments")
    make_dirs(folder)
    key = cache_key(scene, frames, fmt, width, height, sha256(scene["_visual_full"]), logo, quality)
    out = os.path.join(folder, f"{key}.mp4")
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        log(f"scene {scene['scene_no']}: reusing segment {key}")
        return out, True

    if templates.stub_mode():
        log(f"scene {scene['scene_no']}: stub segment {key} ({frames} frames)")
        _encode(["-f", "lavfi", "-i", f"color=c=0x{key[:6]}:s={width}x{height}:r={templates.FPS}"], "[0:v]format=yuv420p[out]",
                frames, "ultrafast", quality["crf"], out, scene, log)
        return out, False

    textfile = None
    if scene.get("onscreen_text"):
        textfile = os.path.join(folder, f"{key}.txt")
        with open(textfile, "w", encoding="utf-8") as f:
            f.write(templates.wrap_text(scene["onscreen_text"], fmt))
    inputs, chain = video_chain(scene, frames, fmt, width, height, textfile)
    if logo:
        inputs += ["-i", logo["full"]]
        lw = int(width * templates.LOGO_WIDTH)
        graph = (f"[0:v]{chain}[base];[1:v]scale={lw}:-1,format=rgba[logo];"
                 f"[base][logo]overlay={templates.logo_position(logo['corner'], width)}:format=auto,format=yuv420p[out]")
    else:
        graph = f"[0:v]{chain}[out]"
    log(f"scene {scene['scene_no']}: rendering segment {key} ({frames} frames, {scene['visual_type']}, "
        f"{scene.get('motion') or 'none'})")
    _encode(inputs, graph, frames, quality["preset"], quality["crf"], out, scene, log)
    return out, False


def _encode(inputs: list[str], graph: str, frames: int, preset: str, crf: int, out: str, scene: dict, log) -> None:
    tmp = out + ".part.mp4"
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", *inputs, "-filter_complex", graph,
           "-map", "[out]", "-frames:v", str(frames), "-r", str(templates.FPS), "-an",
           "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
           "-video_track_timescale", "15360", tmp]
    proc = run(cmd, timeout=SEGMENT_TIMEOUT_S)
    if proc.returncode != 0:
        if os.path.exists(tmp):
            os.remove(tmp)
        log(proc.stderr[-2000:])
        raise ffmpeg_failed(proc, f"scene {scene['scene_no']} segment")
    os.replace(tmp, out)


def frame_counts(durations_ms: list[int], fps: int = templates.FPS) -> list[int]:
    """Frames per scene from cumulative boundaries, so rounding never drifts across scenes."""
    counts, prev, total = [], 0, 0
    for d in durations_ms:
        total += d
        end = round(total * fps / 1000)
        counts.append(end - prev)
        prev = end
    if any(c < 1 for c in counts):
        raise RendererError("invalid_spec", "a scene is shorter than one frame")
    return counts
