"""Rendering service entry point (contracts/renderer-api.yaml).

Milestone 1: /health. Milestone 2: /workdirs (folder creation under WORK_ROOT, which n8n's file node
cannot do). Milestone 4: /probe, /image-check, /image-fit, /audio/concat, /captions, /thumbnail. Milestone 5: render
jobs (/jobs, one at a time, see jobs.py and render.py) and /scratch/remove. Milestone 7: /disk and
/workdirs/remove. Spec 028: /contact-sheets. The service works only on
files under WORK_ROOT, holds no credentials, and has no internet access. Errors use the contract's
{retryable, code, message}.
"""

from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import audio, captions, common, frames, jobs, probe, render, templates, thumbnail
from .common import RendererError

engine = jobs.JobEngine(render.render)


@asynccontextmanager
async def lifespan(_: FastAPI):
    engine.start()
    yield


app = FastAPI(title="renderer", version="0.4.0", lifespan=lifespan)


@functools.lru_cache(maxsize=1)
def ffmpeg_version() -> str:
    """First line of `ffmpeg -version`, e.g. 'ffmpeg version 5.1.6-0+deb12u1 ...'."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-version"],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    ).stdout
    return out.splitlines()[0].strip()


def error(code: str, message: str, status: int = 422, retryable: bool = False) -> JSONResponse:
    return JSONResponse(status_code=status, content={"retryable": retryable, "code": code, "message": message})


@app.exception_handler(RendererError)
def renderer_error(_: Request, exc: RendererError) -> JSONResponse:
    return error(exc.code, exc.message, exc.status, exc.retryable)


@app.exception_handler(RequestValidationError)
def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(x) for x in first.get("loc", []) if x != "body")
    return error("invalid_spec", f"{where or 'request'}: {first.get('msg', 'invalid request')}")


@app.get("/health")
def health() -> dict:
    """Liveness and readiness: FFmpeg runs and the work volume is writable."""
    return {
        "status": "ok",
        "ffmpeg_version": ffmpeg_version(),
        "work_writable": os.access(common.WORK_ROOT, os.W_OK),
        "running_job": engine.running,
        "render_mode": "stub" if templates.stub_mode() else "real",
    }


class WorkdirRequest(BaseModel):
    path: str


@app.post("/workdirs")
def create_workdir(req: WorkdirRequest):
    """Create a folder (and parents) under WORK_ROOT; idempotent."""
    full = common.resolve_work_path(req.path)
    if full is None:
        return error("invalid_path", f"{req.path!r} is not a folder path under {common.WORK_ROOT}")
    existed = os.path.isdir(full)
    try:
        os.makedirs(full, mode=0o775, exist_ok=True)
    except OSError as exc:
        return error("out_of_resources" if exc.errno == 28 else "invalid_path", str(exc), status=500,
                     retryable=exc.errno == 28)
    return {"path": req.path.rstrip("/"), "created": not existed}


@app.get("/disk")
def disk() -> dict:
    """Free and total bytes of the work volume (housekeeping stops production when it is nearly full)."""
    usage = shutil.disk_usage(common.WORK_ROOT)
    return {"free_bytes": usage.free, "total_bytes": usage.total}


# <WORK_ROOT>/<channel slug>/<YYYY-MM-DD>/video-...: the only folders housekeeping may delete.
VIDEO_FOLDER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/\d{4}-\d{2}-\d{2}/video-[A-Za-z0-9._-]+$")


@app.post("/workdirs/remove")
def remove_workdir(req: WorkdirRequest):
    """Delete one video's working folder; its files are in Drive. Removing a missing folder succeeds."""
    full = common.resolve_work_path(req.path)
    prefix = common.WORK_ROOT.rstrip("/") + "/"
    if full is None or not VIDEO_FOLDER.match(req.path.rstrip("/").removeprefix(prefix)):
        return error("invalid_path", "only a video's working folder can be removed")
    if os.path.islink(full) or not os.path.isdir(full):
        return {"path": req.path.rstrip("/"), "removed": False}
    shutil.rmtree(full)
    return {"path": req.path.rstrip("/"), "removed": True}


class ProbeRequest(BaseModel):
    path: str


@app.post("/probe")
def probe_file(req: ProbeRequest) -> dict:
    return probe.probe(req.path)


class ImageCheckRequest(BaseModel):
    path: str
    expected_width: int = Field(gt=0, le=8192)
    expected_height: int = Field(gt=0, le=8192)


@app.post("/image-check")
def image_check(req: ImageCheckRequest) -> dict:
    return probe.image_check(req.path, req.expected_width, req.expected_height)


class ImageFitRequest(BaseModel):
    path: str
    width: int = Field(gt=0, le=8192)
    height: int = Field(gt=0, le=8192)
    output_path: str | None = None


@app.post("/image-fit")
def image_fit(req: ImageFitRequest) -> dict:
    return probe.image_fit(req.path, req.width, req.height, req.output_path)


class ContactSheetsRequest(BaseModel):
    video_path: str
    output_dir: str
    max_frames: int = Field(default=160, ge=1, le=320)


@app.post("/contact-sheets")
def contact_sheets(req: ContactSheetsRequest) -> dict:
    return frames.contact_sheets(req.video_path, req.output_dir, req.max_frames)


class ConcatRequest(BaseModel):
    inputs: list[str] = Field(min_length=1, max_length=200)
    output_path: str
    target_lufs: float = -14.0


@app.post("/audio/concat")
def audio_concat(req: ConcatRequest) -> dict:
    return audio.concat(req.inputs, req.output_path, req.target_lufs)


class CaptionsRequest(BaseModel):
    alignments: list[str] = Field(min_length=1, max_length=200)
    scene_offsets_ms: list[int]
    output_dir: str
    style: str
    max_chars_per_line: int = 42
    max_cue_ms: int = 7000
    font: str | None = None
    colors: dict[str, str] | None = None
    total_duration_ms: int | None = Field(default=None, ge=0)
    ass_path: str | None = None


@app.post("/captions")
def build_captions(req: CaptionsRequest) -> dict:
    return captions.build(req.alignments, req.scene_offsets_ms, req.output_dir, req.style, req.max_chars_per_line,
                          req.max_cue_ms, req.font, req.colors, req.total_duration_ms, req.ass_path)


class Branding(BaseModel):
    logo_path: str | None = None
    font_path: str | None = None
    primary_color: str | None = None
    accent_color: str | None = None


class ThumbnailRequest(BaseModel):
    background_path: str
    text: str
    output_path: str
    width: int = 1280
    height: int = 720
    branding: Branding | None = None


@app.post("/thumbnail")
def make_thumbnail(req: ThumbnailRequest) -> dict:
    return thumbnail.compose(req.background_path, req.text, req.output_path, req.width, req.height,
                             req.branding.model_dump() if req.branding else None)


# ---- render jobs (Milestone 5) -------------------------------------------------------------------
class SceneSpec(BaseModel):
    scene_no: int = Field(ge=1, le=999)
    visual_type: Literal["image", "clip", "image_motion"]
    visual_path: str
    duration_ms: int = Field(ge=500, le=600_000)
    motion: Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "none"] = "none"
    onscreen_text: str | None = Field(default=None, max_length=120)
    fade_ms: int = Field(default=250, ge=0, le=2000)


class RenderBranding(BaseModel):
    logo_path: str | None = None
    logo_corner: Literal["top_left", "top_right", "bottom_left", "bottom_right"] = "top_right"


class RenderQuality(BaseModel):
    crf: int = Field(default=20, ge=14, le=32)
    preset: Literal["veryfast", "faster", "fast", "medium"] = "medium"
    audio_bitrate_kbps: int = Field(default=192, ge=96, le=320)


class RenderSpec(BaseModel):
    idempotency_key: str = Field(min_length=1, max_length=200)
    format: Literal["short", "long"]
    width: int
    height: int
    fps: int = 30
    scenes: list[SceneSpec] = Field(min_length=1, max_length=200)
    voiceover_path: str
    burn_captions_path: str | None = None
    branding: RenderBranding | None = None
    output_path: str
    quality: RenderQuality | None = None


@app.post("/jobs", status_code=202)
def submit_job(spec: RenderSpec):
    body = spec.model_dump()
    full = common.resolve_work_path(spec.output_path)
    if full is None or not spec.output_path.endswith(".mp4"):
        return error("invalid_path", f"output_path {spec.output_path!r} must be an .mp4 file under {common.WORK_ROOT}")
    job, created = engine.submit(body)
    return JSONResponse(status_code=202 if created else 409, content=job)


@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    job = engine.get(job_id)
    if job is None:
        return error("not_found", f"no job {job_id}", status=404)
    return job


class ScratchRequest(BaseModel):
    path: str


@app.post("/scratch/remove")
def remove_scratch(req: ScratchRequest) -> dict:
    return render.remove_scratch(req.path)
