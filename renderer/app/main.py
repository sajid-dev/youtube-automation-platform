"""Rendering service entry point (contracts/renderer-api.yaml).

Milestone 1: /health. Milestone 2: /workdirs (folder creation under WORK_ROOT, which n8n's file node
cannot do). Milestone 4: /probe, /image-check, /audio/concat, /captions, /thumbnail. Render jobs
(/jobs) arrive with Milestone 5. The service works only on files under WORK_ROOT, holds no
credentials, and has no internet access. Errors use the contract's {retryable, code, message}.
"""

from __future__ import annotations

import functools
import os
import subprocess

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import audio, captions, common, probe, thumbnail
from .common import RendererError

app = FastAPI(title="renderer", version="0.2.0")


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
        "running_job": None,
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
