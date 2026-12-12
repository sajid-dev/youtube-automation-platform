"""Render job engine (contracts/renderer-api.yaml /jobs; plan.md §8; T078).

One worker thread renders one job at a time. Each job's state is a JSON file in WORK_ROOT/jobs/<id>.json
(written atomically) and its FFmpeg log is WORK_ROOT/jobs/<id>.log, so state survives a restart of the
service. The job ID is derived from the idempotency key: submitting the same key again returns the existing
job (409) instead of rendering twice. On startup a job left `running` is marked `failed` with the retryable
`interrupted` error (its process died with the service), and `queued` jobs are queued again.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import threading
import time
import traceback
from datetime import datetime, timezone
from typing import Callable

from . import common
from .common import RendererError

JOB_ID = "job-"


def jobs_dir() -> str:
    return os.path.join(os.path.realpath(common.WORK_ROOT), "jobs")


def job_id_for(key: str) -> str:
    return JOB_ID + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def valid_id(job_id: str) -> bool:
    return job_id.startswith(JOB_ID) and len(job_id) == len(JOB_ID) + 24 and all(c in "0123456789abcdef" for c in job_id[len(JOB_ID):])


class JobEngine:
    """File-backed queue with a single worker. `runner(spec, log, progress)` returns {output_path, probe}."""

    def __init__(self, runner: Callable[[dict, Callable[[str], None], Callable[[float], None]], dict]):
        self.runner = runner
        self.queue: queue.Queue[str] = queue.Queue()
        self.lock = threading.Lock()
        self.running: str | None = None
        self.thread: threading.Thread | None = None

    # ---- state files ---------------------------------------------------------------------------
    def path(self, job_id: str, ext: str = "json") -> str:
        return os.path.join(jobs_dir(), f"{job_id}.{ext}")

    def public_log_path(self, job_id: str) -> str:
        return common.WORK_ROOT.rstrip("/") + f"/jobs/{job_id}.log"

    def read(self, job_id: str) -> dict | None:
        try:
            with open(self.path(job_id), encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def write(self, job: dict) -> None:
        common.make_dirs(jobs_dir())
        tmp = self.path(job["job_id"], "json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(job, f)
        os.replace(tmp, self.path(job["job_id"]))

    def update(self, job_id: str, **fields) -> dict:
        with self.lock:
            job = self.read(job_id) or {"job_id": job_id}
            job.update(fields, updated_at=now())
            self.write(job)
            return job

    @staticmethod
    def public(job: dict) -> dict:
        return {k: job.get(k) for k in ("job_id", "status", "progress", "output_path", "probe", "error", "log_path",
                                         "stats", "idempotency_key", "created_at", "started_at", "finished_at")}

    # ---- API -----------------------------------------------------------------------------------
    def submit(self, spec: dict) -> tuple[dict, bool]:
        """Returns (job, created). An existing job with the same idempotency key is returned unchanged."""
        job_id = job_id_for(spec["idempotency_key"])
        with self.lock:
            existing = self.read(job_id)
            if existing is not None:
                return self.public(existing), False
            job = {"job_id": job_id, "idempotency_key": spec["idempotency_key"], "status": "queued", "progress": 0.0,
                   "output_path": None, "probe": None, "stats": None, "error": None, "log_path": self.public_log_path(job_id),
                   "spec": spec, "created_at": now(), "started_at": None, "finished_at": None, "updated_at": now()}
            self.write(job)
        self.queue.put(job_id)
        return self.public(job), True

    def get(self, job_id: str) -> dict | None:
        job = self.read(job_id) if valid_id(job_id) else None
        return self.public(job) if job else None

    # ---- worker --------------------------------------------------------------------------------
    def recover(self) -> None:
        """Startup: running jobs died with the previous process; queued jobs are queued again (oldest first)."""
        folder = jobs_dir()
        if not os.path.isdir(folder):
            return
        queued = []
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            job = self.read(name[:-5])
            if not job:
                continue
            if job.get("status") == "running":
                self.update(job["job_id"], status="failed", finished_at=now(), error={
                    "retryable": True, "code": "interrupted", "message": "the renderer restarted while this job was running"})
            elif job.get("status") == "queued":
                queued.append((job.get("created_at") or "", job["job_id"]))
        for _, job_id in sorted(queued):
            self.queue.put(job_id)

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.recover()
        self.thread = threading.Thread(target=self.loop, name="render-worker", daemon=True)
        self.thread.start()

    def loop(self) -> None:
        while True:
            job_id = self.queue.get()
            try:
                self.run_one(job_id)
            finally:
                self.queue.task_done()

    def run_one(self, job_id: str) -> None:
        job = self.read(job_id)
        if not job or job.get("status") != "queued":
            return
        self.running = job_id
        self.update(job_id, status="running", started_at=now(), progress=0.0)
        common.make_dirs(jobs_dir())
        log_file = self.path(job_id, "log")
        last = [0.0]

        def log(line: str) -> None:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"{now()} {line.rstrip()}\n")

        def progress(value: float) -> None:
            value = round(min(max(value, 0.0), 1.0), 3)
            if value - last[0] >= 0.05 or value >= 1.0:
                last[0] = value
                self.update(job_id, progress=value)

        started = time.monotonic()
        try:
            log(f"job {job_id} started")
            result = self.runner(job["spec"], log, progress)
            log(f"job {job_id} succeeded in {time.monotonic() - started:.1f} s")
            self.update(job_id, status="succeeded", progress=1.0, finished_at=now(), output_path=result["output_path"],
                        probe=result.get("probe"), stats=result.get("stats"), error=None)
        except RendererError as exc:
            log(f"job {job_id} failed: {exc.code}: {exc.message}")
            self.update(job_id, status="failed", finished_at=now(),
                        error={"retryable": exc.retryable, "code": exc.code, "message": exc.message[:1000]})
        except Exception as exc:  # noqa: BLE001 - any crash becomes a failed job, never a stuck one
            log(f"job {job_id} crashed: {traceback.format_exc()}")
            self.update(job_id, status="failed", finished_at=now(),
                        error={"retryable": True, "code": "interrupted", "message": f"render crashed: {exc}"[:1000]})
        finally:
            self.running = None

    def wait_idle(self, timeout: float = 300.0) -> None:
        """Tests: wait until the queue is empty and nothing runs."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.queue.unfinished_tasks == 0 and self.running is None:
                return
            time.sleep(0.05)
        raise TimeoutError("render queue did not drain")
