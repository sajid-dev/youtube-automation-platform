"""POST /contact-sheets: the finished video as a few grids of frames, for the compliance check (spec 028).

Contract: specs/010-rendering-and-quality/contracts/renderer-api.yaml (ContactSheets).
"""

from __future__ import annotations

import glob
import math
import os

from .common import RendererError, ffmpeg_failed, ffprobe, input_file, make_dirs, resolve_work_path, run, seconds_ms

COLUMNS = ROWS = 4
TILE_EDGE = 320  # long edge of one frame: large enough to see what is shown, small enough to send 160 of them


def contact_sheets(video_path: str, output_dir: str, max_frames: int) -> dict:
    """One frame every interval_ms (tile n of the whole series is at n * interval_ms), read left to right, top down."""
    full = input_file(video_path, "video_path")
    folder = resolve_work_path(output_dir)
    if folder is None:
        raise RendererError("invalid_path", f"output_dir {output_dir!r} is not a folder under the work volume")
    duration_ms = seconds_ms(ffprobe(full).get("format", {}).get("duration")) or 0
    if duration_ms <= 0:
        raise RendererError("ffmpeg_failed", f"{video_path!r} has no duration")
    interval_ms = max(1000, math.ceil(duration_ms / max_frames))
    frames = math.ceil(duration_ms / interval_ms)
    make_dirs(folder)
    for old in glob.glob(os.path.join(folder, "sheet_*.jpg")):  # an earlier, longer version of the video
        os.remove(old)
    scale = f"scale='if(gt(iw,ih),{TILE_EDGE},-2)':'if(gt(iw,ih),-2,{TILE_EDGE})'"
    count = math.ceil(frames / (COLUMNS * ROWS))
    proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", full, "-map", "0:v:0",
                "-vf", f"fps=1000/{interval_ms}:start_time=0:round=up,{scale},tile={COLUMNS}x{ROWS}",
                "-frames:v", str(count), "-q:v", "4", os.path.join(folder, "sheet_%03d.jpg")])
    sheets = sorted(os.path.basename(p) for p in glob.glob(os.path.join(folder, "sheet_*.jpg")))
    if proc.returncode != 0 or not sheets:
        raise ffmpeg_failed(proc, "contact sheets")
    return {"interval_ms": interval_ms, "frames": frames, "sheets": [f"{output_dir.rstrip('/')}/{s}" for s in sheets]}
