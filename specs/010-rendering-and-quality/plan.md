# Implementation Plan: Rendering and quality validation

**Feature ID**: 010 · **Original IDs**: F9, F10 · **Status**: 11 of 11 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 8. FFmpeg rendering process

- `stage-render` builds a render spec ([contracts/renderer-api.yaml](contracts/renderer-api.yaml))
  with format, fps 30, resolution, scenes (visual path, motion, duration from audio, on-screen
  text), voiceover, optional burned captions, branding (logo corner mark), and output path; it
  submits a job and returns `waiting`.
- The renderer runs one job at a time: per-scene segments (cached by input hash in the video's
  `intermediate/render/` folder) → concat → mux
  voiceover → burn captions (Shorts) → H.264 (CRF 20, yuv420p) + AAC 192 kbps, `+faststart`.
  Progress and logs go to `/work/jobs/<job_id>.json`.
- The tick polls `GET /jobs/{id}`; on success the stage stores `final_video.mp4` in Drive. A
  renderer restart marks running jobs failed (retryable); the retry reuses cached segments.
- Status: implemented as above. The channel logo from `Brand/` is fetched by `int-brand-file` and
  passed as `branding.logo_path`.
