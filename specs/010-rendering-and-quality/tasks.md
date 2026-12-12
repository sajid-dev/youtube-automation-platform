# Tasks: Rendering and quality validation

**Feature ID**: 010 · **Original IDs**: F9, F10 · **Status**: 11 of 11 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 1: Milestone 1 — Local foundation

- [X] T006 [P] Create the renderer service skeleton with a `/health` endpoint reporting FFmpeg version in renderer/Dockerfile, renderer/requirements.txt, renderer/app/main.py
  - Depends: T001
  - Files: `renderer/Dockerfile`, `renderer/requirements.txt`, `renderer/app/main.py`, `renderer/tests/test_health.py`
  - Do: `python:3.12-slim` base with Debian `ffmpeg` and an open-licence font package; FastAPI + uvicorn on port 8080; non-root user; `/work` as the only writable data path.
  - Verify: pytest `test_health.py` passes in the container; `/health` returns `status: ok` and an FFmpeg version string ([contracts/renderer-api.yaml](contracts/renderer-api.yaml) `/health`).
  - Done: image builds on arm64 and amd64.
- [X] T007 Add the `renderer` service (backend network only, `work` volume, health check, 3 CPUs / 4 GB limits) in docker-compose.yml
  - Depends: T004, T006
  - Files: `docker-compose.yml`
  - Do: build from `./renderer`; `restart: unless-stopped`; logging anchor; no published ports; no `egress` network.
  - Verify: service healthy; `docker compose exec renderer python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)"` fails (no internet).
  - Done: renderer healthy and isolated.

## Phase 4: Milestone 4 — AI video production

- [X] T058 [P] [US2] Implement renderer `/probe` and `/image-check` with tests in renderer/app/probe.py and renderer/tests/test_probe.py
  - Depends: T006
  - Files: `renderer/app/probe.py`, `renderer/app/main.py`, `renderer/tests/test_probe.py`
  - Do: per [contracts/renderer-api.yaml](contracts/renderer-api.yaml): duration, dimensions, fps, codec, audio presence and duration, integrated loudness, longest silence, full-decode check, size, SHA-256; image-check for size and blank/near-uniform images; reject paths outside `/work`.
  - Verify: tests with fixtures, a corrupt file, and a path outside `/work`.
  - Done: probe matches the contract.
  - Implemented (Milestone 4): `renderer/app/probe.py`, `/probe` and `/image-check`; `renderer/tests/test_probe.py` covers fixtures, a corrupt file and paths outside `/work`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).
- [X] T062 [US2] Build the renderer integration (sync endpoints, job submit and poll, error mapping) in workflows/int/int-renderer.json
  - Depends: T058, T059, T060, T061, T027
  - Files: `workflows/int/int-renderer.json`, `workflows/test/test-int-renderer.json`
  - Do: operations `probe`, `image_check`, `audio_concat`, `captions`, `thumbnail`, `submit_job`, `get_job`; timeouts (120 s sync); renderer errors mapped to the normalized error object (`out_of_resources`, `interrupted` retryable).
  - Verify: test-stack test for one success and one failure per operation group.
  - Done: stages can use the renderer.
  - Milestone 4 state (since completed): `workflows/int/int-renderer.json` has every operation, with a 120 s timeout for sync calls and renderer errors mapped to the normalized error object (no response → retryable `renderer_unavailable`). Tested in `tests/e2e/test_caps_media.py` and through every Milestone 4 stage. Not done: the renderer has no `/jobs` endpoints until Milestone 5 (T078–T080), so `submit_job` / `get_job` are untested and need a success and a failure test then. No separate `workflows/test/test-int-renderer.json` (tests go through `test-harness`).
  - Completed (Milestone 5): `submit_job`, `get_job` and `remove_scratch` have success and failure cases in `tests/e2e/test_caps_media.py` (through `test-harness`, no separate `test-int-renderer.json`). Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.

## Phase 5: Milestone 5 — Rendering and archival

- [X] T078 [US2] Implement the renderer job engine (single worker, file-backed job state, idempotency key, restart handling) in renderer/app/jobs.py and renderer/tests/test_jobs.py
  - Depends: T058
  - Files: `renderer/app/jobs.py`, `renderer/app/main.py`, `renderer/tests/test_jobs.py`
  - Do: `POST /jobs` (202, 409 for an existing `idempotency_key`), `GET /jobs/{id}`; state in `/work/jobs/<id>.json`; on startup mark `running` jobs `failed` with `interrupted` (retryable); logs to `/work/jobs/<id>.log`.
  - Verify: tests for queueing, duplicate key, and restart behavior.
  - Done: async jobs match the contract.
  - Implemented (Milestone 5): `renderer/tests/test_jobs.py`. Renderer image tests passed in step 4 of `scripts/run-tests.sh` (2026-12-05).
- [X] T079 [US2] Implement per-scene segment rendering templates for both formats (image motion, clip trim/loop, scale/pad, fades, on-screen text, logo) in renderer/app/segments.py and renderer/app/templates.py
  - Depends: T078
  - Files: `renderer/app/segments.py`, `renderer/app/templates.py`, `renderer/tests/test_segments.py`
  - Do: templates `short` (1080×1920) and `long` (1920×1080) at 30 fps; motions `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `none`; segments cached by input hash so retries re-render only changed scenes (FR-903, FR-905).
  - Verify: each motion renders a segment of the exact requested duration (± 1 frame) and size.
  - Done: segments reusable across retries.
  - Implemented (Milestone 5): `renderer/tests/test_segments.py` (every motion, both formats, exact frame count). Renderer image tests passed in step 4 of `scripts/run-tests.sh` (2026-12-05).
- [X] T080 [US2] Implement final assembly (concat, voiceover mux, Shorts caption burn-in, encoding, fast start) in renderer/app/render.py
  - Depends: T079, T060
  - Files: `renderer/app/render.py`, `renderer/app/main.py`
  - Do: concat demuxer; mux `voiceover.mp3`; burn `captions.ass` for Shorts only (FR-904); H.264 CRF 20 yuv420p + AAC 192 kbps; `+faststart`; job result includes a probe; segments and temporary files kept under the video's `/work/.../intermediate/render/` and deleted at packaging (FR-906).
  - Verify: covered by T081.
  - Done: full render job works.
  - Implemented (Milestone 5): covered by `renderer/tests/test_render.py`. Renderer image tests passed in step 4 of `scripts/run-tests.sh` (2026-12-05).
- [X] T081 [US2] Add render tests for both formats, A/V sync, and repeatability in renderer/tests/test_render.py
  - Depends: T080
  - Files: `renderer/tests/test_render.py`
  - Do: Short and long fixtures render with correct dimensions; video length equals voiceover within 0.5 s (AC-901); audio present; captions burned only for Shorts (frame sample check); second render of the same spec reuses segments and yields equal duration and dimensions (FR-905).
  - Verify: passes in CI-local run (`scripts/run-tests.sh`).
  - Done: renderer meets the contract.
  - Implemented (Milestone 5): `renderer/tests/test_render.py` passed in step 4 of `scripts/run-tests.sh` (2026-12-05).
- [X] T082 [US2] Build the asynchronous render stage (render spec from scenes and assets, submit, poll, store final video) in workflows/stage/stage-render.json
  - Depends: T080, T062, T077
  - Files: `workflows/stage/stage-render.json`
  - Do: build `RenderSpec` from `scenes`, `assets`, channel branding, and format; `idempotency_key` = video + attempt + input hash; return `waiting`; on poll success store `final_video.mp4` and `intermediate/render_spec.json` via `int-drive-file`; failure mapped to the normalized error (FR-901–902).
  - Verify: covered by T087.
  - Done: final video stored and recorded.
  - Milestone 5 state (since completed): `stage-render` works for both formats and is tested in `tests/e2e/test_production_m5.py`. Not done: the channel logo from `Brand/` is not fetched and passed as `branding.logo_path` (see T075).
  - Completed after Milestone 7: `stage-render` passes the channel logo as `branding.logo_path` and includes its hash in the job key. Test: `tests/e2e/test_branding.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T083 [US2] Build quality validation with one automatic fix and the quality report in workflows/stage/stage-validate.json
  - Depends: T082, T058
  - Files: `workflows/stage/stage-validate.json`
  - Do: checks from [contracts/artifacts.md](../011-drive-assets/contracts/artifacts.md) `quality_report.json`: dimensions and orientation, duration range, audio present and not silent, A/V length within 0.5 s, caption timing within tolerance, artifacts complete in Drive, script check passed, ≥ 2 source domains, metadata limits, duplicate topic, clip limit; first technical failure → `send_back` to `render` (FR-1005); otherwise `quality_failed` with reasons and notification; thresholds from `settings` (FR-1001–1006).
  - Verify: covered by T087.
  - Done: only passing videos continue (BR-1001).
  - Implemented (Milestone 5): `stage-validate`, 13 checks; failure paths in `tests/e2e/test_production_m5.py`. Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.
- [X] T087 [US2] Add end-to-end tests from planning to `ready_for_review` and quality-failure paths in workflows/test/test-production-m5.json and tests/e2e/test_production_m5.py
  - Depends: T082, T083, T084, T085, T086, T013
  - Files: as named
  - Do: Short and long-form complete to `ready_for_review` with a passing quality report, all files, and a recorded review notification (AC-1001, AC-1101); a 70-second Short fixture → one re-render then `quality_failed` (quickstart V7b); cost report matches the ledger; manifest and daily summary written.
  - Verify: passes in the test stack.
  - Done: US2 independently testable end to end (Milestone 5 checkpoint).
  - Implemented (Milestone 5): `tests/e2e/test_production_m5.py` through `test-harness` (no separate `test-production-m5.json`). Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.
