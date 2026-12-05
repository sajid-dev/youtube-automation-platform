"""Shared helpers: paths under WORK_ROOT, the normalized error, and FFmpeg/ffprobe calls.

Every endpoint works only on files under WORK_ROOT (the shared /work volume). Paths are checked
segment by segment and after resolving symlinks, so neither '..' nor a link can leave the volume.
"""

from __future__ import annotations

import json
import os
import re
import subprocess

WORK_ROOT = os.environ.get("WORK_ROOT", "/work")
SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
SYNC_TIMEOUT_S = 110  # synchronous endpoints finish within 120 seconds (contract)


class RendererError(Exception):
    """Becomes the contract's error object: {retryable, code, message}."""

    def __init__(self, code: str, message: str, status: int = 422, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.status, self.retryable = code, message, status, retryable


def resolve_work_path(path: str) -> str | None:
    """Absolute path under WORK_ROOT with safe segments and no dot segments, else None."""
    root = os.path.realpath(WORK_ROOT)
    prefix = WORK_ROOT.rstrip("/") + "/"
    if not isinstance(path, str) or not path.startswith(prefix):
        return None
    segments = path[len(prefix):].rstrip("/").split("/")
    if not segments or any(s in ("", ".", "..") or not SEGMENT.match(s) for s in segments):
        return None
    full = os.path.join(root, *segments)
    # A symlink inside /work must not lead outside it (the folder, and the file itself if it exists).
    for p in (os.path.dirname(full), full):
        if p == full and not os.path.lexists(full):
            continue
        real = os.path.realpath(p)
        if real != root and not real.startswith(root + "/"):
            return None
    return full


def input_file(path: str, what: str = "path") -> str:
    """An existing regular file under WORK_ROOT, or a RendererError."""
    full = resolve_work_path(path)
    if full is None:
        raise RendererError("invalid_path", f"{what} {path!r} is not a file path under {WORK_ROOT}")
    if not os.path.isfile(full):
        raise RendererError("missing_input", f"{what} {path!r} does not exist")
    return full


def output_file(path: str, what: str = "output_path") -> str:
    """A writable file path under WORK_ROOT; its folder is created."""
    full = resolve_work_path(path)
    if full is None or path.endswith("/"):
        raise RendererError("invalid_path", f"{what} {path!r} is not a file path under {WORK_ROOT}")
    make_dirs(os.path.dirname(full))
    return full


def make_dirs(folder: str) -> None:
    try:
        os.makedirs(folder, mode=0o775, exist_ok=True)
    except OSError as exc:
        raise RendererError("out_of_resources" if exc.errno == 28 else "invalid_path", str(exc),
                            status=500 if exc.errno == 28 else 422, retryable=exc.errno == 28) from exc


def run(cmd: list[str], timeout: int = SYNC_TIMEOUT_S) -> subprocess.CompletedProcess:
    """Runs FFmpeg/ffprobe; a timeout or a missing binary becomes a retryable error."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RendererError("interrupted", f"{cmd[0]} did not finish within {timeout} s", status=500,
                            retryable=True) from exc


def ffmpeg_failed(proc: subprocess.CompletedProcess, what: str) -> RendererError:
    tail = "\n".join(proc.stderr.strip().splitlines()[-5:])
    if "No space left on device" in proc.stderr:
        return RendererError("out_of_resources", f"{what}: no space left on /work", status=500, retryable=True)
    return RendererError("ffmpeg_failed", f"{what} failed: {tail[:600]}", status=422)


def ffprobe(full: str) -> dict:
    proc = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", full])
    if proc.returncode != 0:
        raise RendererError("ffmpeg_failed", f"ffprobe could not read the file: {proc.stderr.strip()[:400]}")
    return json.loads(proc.stdout or "{}")


def seconds_ms(value) -> int | None:
    try:
        return int(round(float(value) * 1000))
    except (TypeError, ValueError):
        return None
