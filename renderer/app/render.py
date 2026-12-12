"""Final assembly of a render job (plan.md §8; T080).

Segments (one per scene, see segments.py) are joined with the concat demuxer, the voiceover is muxed in,
and for Shorts the ASS captions are burned in (FR-904). Long-form keeps the segments' video stream as is;
Shorts are encoded once more because burning captions changes every frame. Output: H.264 yuv420p,
AAC 192 kbps 48 kHz, moov atom at the front (+faststart). Scratch files stay in
<output folder>/intermediate/render/ until packaging removes them (FR-906).
"""

from __future__ import annotations

import os

from . import segments, templates
from .common import RendererError, ffmpeg_failed, input_file, make_dirs, output_file, run, resolve_work_path
from .probe import probe, sha256

ASSEMBLY_TIMEOUT_S = 3600


def render_dir_for(output_full: str) -> str:
    return os.path.join(os.path.dirname(output_full), "intermediate", "render")


def check_spec(spec: dict) -> dict:
    fmt = spec["format"]
    t = templates.template(fmt)
    if (spec["width"], spec["height"]) != (t["width"], t["height"]):
        raise RendererError("invalid_spec", f"{fmt} renders at {t['width']}x{t['height']}, not {spec['width']}x{spec['height']}")
    if spec.get("fps", templates.FPS) != templates.FPS:
        raise RendererError("invalid_spec", f"only {templates.FPS} fps is supported")
    numbers = [s["scene_no"] for s in spec["scenes"]]
    if len(set(numbers)) != len(numbers):
        raise RendererError("invalid_spec", "scene numbers must be unique")
    for s in spec["scenes"]:
        if (s.get("motion") or "none") not in templates.MOTIONS:
            raise RendererError("invalid_spec", f"scene {s['scene_no']}: unknown motion {s.get('motion')}")
        s["_visual_full"] = input_file(s["visual_path"], f"scene {s['scene_no']} visual_path")
    q = spec.get("quality") or {}
    return {"crf": int(q.get("crf", 20)), "preset": q.get("preset", "medium"),
            "audio_bitrate_kbps": int(q.get("audio_bitrate_kbps", 192))}


def render(spec: dict, log, progress) -> dict:
    quality = check_spec(spec)
    fmt, width, height = spec["format"], spec["width"], spec["height"]
    voiceover = input_file(spec["voiceover_path"], "voiceover_path")
    ass = input_file(spec["burn_captions_path"], "burn_captions_path") if spec.get("burn_captions_path") else None
    if ass and fmt != "short":
        raise RendererError("invalid_spec", "captions are burned in for Shorts only (FR-904)")
    branding = spec.get("branding") or {}
    logo = None
    if branding.get("logo_path"):
        full = input_file(branding["logo_path"], "branding.logo_path")
        logo = {"full": full, "sha": sha256(full), "corner": branding.get("logo_corner") or "top_right"}
    output_full = output_file(spec["output_path"])
    render_dir = render_dir_for(output_full)
    make_dirs(render_dir)

    scenes = sorted(spec["scenes"], key=lambda s: s["scene_no"])
    frames = segments.frame_counts([int(s["duration_ms"]) for s in scenes])
    parts, reused = [], 0
    for i, (scene, n) in enumerate(zip(scenes, frames)):
        path, was_reused = segments.render_segment(scene, n, fmt, width, height, render_dir, logo, quality, log)
        parts.append(path)
        reused += was_reused
        progress(0.85 * (i + 1) / len(scenes))

    job_tag = os.path.basename(output_full).rsplit(".", 1)[0]
    listing = os.path.join(render_dir, f"{job_tag}.concat.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    if ass and not templates.stub_mode():
        video = ["-vf", f"ass={ass}", "-c:v", "libx264", "-preset", quality["preset"], "-crf", str(quality["crf"]),
                 "-pix_fmt", "yuv420p"]
    else:
        video = ["-c:v", "copy"]
    tmp = os.path.join(render_dir, f"{job_tag}.part.mp4")
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing,
           "-i", voiceover, "-map", "0:v:0", "-map", "1:a:0", *video,
           "-c:a", "aac", "-b:a", f"{quality['audio_bitrate_kbps']}k", "-ar", "48000",
           "-r", str(templates.FPS), "-movflags", "+faststart", tmp]
    log(f"assembling {len(parts)} segments ({reused} reused){' with burned-in captions' if ass else ''}")
    proc = run(cmd, timeout=ASSEMBLY_TIMEOUT_S)
    if proc.returncode != 0:
        if os.path.exists(tmp):
            os.remove(tmp)
        log(proc.stderr[-2000:])
        raise ffmpeg_failed(proc, "assembly")
    os.replace(tmp, output_full)
    progress(0.95)
    facts = probe(spec["output_path"])
    log(f"output {spec['output_path']}: {facts['width']}x{facts['height']}, {facts['duration_ms']} ms, "
        f"audio {facts.get('audio_duration_ms')} ms")
    return {"output_path": spec["output_path"], "probe": facts,
            "stats": {"segments": len(parts), "segments_reused": reused, "frames": sum(frames)}}


def remove_scratch(path: str) -> dict:
    """Deletes a video's renderer scratch folder (…/intermediate/render) after packaging (FR-906)."""
    full = resolve_work_path(path)
    if full is None or not path.rstrip("/").endswith("/intermediate/render"):
        raise RendererError("invalid_path", "only a video's intermediate/render folder can be removed")
    if not os.path.isdir(full):
        return {"path": path.rstrip("/"), "removed": False, "files": 0}
    files = 0
    for root, dirs, names in os.walk(full, topdown=False):
        for name in names:
            os.remove(os.path.join(root, name))
            files += 1
        for name in dirs:
            os.rmdir(os.path.join(root, name))
    os.rmdir(full)
    return {"path": path.rstrip("/"), "removed": True, "files": files}
