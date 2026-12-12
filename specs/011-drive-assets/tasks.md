# Tasks: Google Drive assets

**Feature ID**: 011 · **Original IDs**: F11 · **Status**: 5 of 5 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 2: Milestone 2 — Channel and storage setup

- [X] T029 Build Drive folder resolution with cache and mock mode in workflows/int/int-drive-folder.json
  - Depends: T020, T027
  - Files: `workflows/int/int-drive-folder.json`
  - Do: input `{channel_id, path}`; per segment: `drive_folders` cache → Drive search by name and parent → create; rejects paths outside the channel's own tree (`Daily-Summaries/` only for `_global`) with `invalid_path` (constitution IV); Google Drive OAuth2 credential `drive-main` (scope `drive.file`, research R4); mock mode writes under `/work/_mock_drive/` with deterministic IDs; normalized errors (rate limit retryable).
  - Verify: covered by T031.
  - Done: idempotent folder paths (FR-1101, FR-204).
  - Implemented (Milestone 2): paths computed and checked by SQL functions in migration `20261202000009_drive_paths.sql`; mock / `mock_unavailable` modes from `settings.integration_modes.drive`; `operation: check` for `ops-auth-health`. Live Drive not verified (needs the Operator's Google sign-in).
- [X] T030 Build Drive file store/replace/download with asset recording and SHA-256 in workflows/int/int-drive-file.json
  - Depends: T029
  - Files: `workflows/int/int-drive-file.json`
  - Do: operations `store` (by `video_id, asset_type, relative_path`: update in place when `drive_file_id` exists, else create; increments `assets.version`; sets `assets.stored_at`, size, hash, mime) and `download` (to `/work/...`); the target is always the video's own folder and `relative_path` must stay inside it (no `..` or absolute paths), else `invalid_path`; mock mode as in T029.
  - Verify: covered by T031.
  - Done: FR-1103, FR-1105, FR-1106 behavior available.
  - Implemented (Milestone 2): n8n's file node cannot create folders, so the renderer gained `POST /workdirs` (contracts/renderer-api.yaml) used before writing into `/work`; also `store_channel_file` for channel Brand/Content-Calendar files. Live Drive upload/download not verified.
- [X] T031 Add Drive integration tests (success and failure paths) in workflows/test/test-int-drive.json and tests/e2e/test_int_drive.py
  - Depends: T030, T013
  - Files: `workflows/test/test-int-drive.json`, `tests/e2e/test_int_drive.py`
  - Do: ensure the same path twice → one folder; store twice → one asset row, version 2, same Drive ID; download restores a deleted `/work` file; simulated Drive error → normalized error, no `stored_at`; a path into another channel's tree → `invalid_path`.
  - Verify: passes in the test stack.
  - Done: constitution XI success + failure test for Drive.
  - Implemented (Milestone 2): tests in `tests/e2e/test_int_drive.py` driven through `test-harness` (no `test-int-drive.json`).

## Phase 5: Milestone 5 — Rendering and archival

- [X] T084 [US2] Build packaging: remaining uploads, reconciled cost report, manifest update, and scratch cleanup in workflows/stage/stage-package.json
  - Depends: T083, T030, T021
  - Files: `workflows/stage/stage-package.json`
  - Do: ensure every FR-1101 file is stored; build `cost_report.json` from `cost_entries` and fail if totals differ by ≥ $0.01 (AC-1402); rewrite the channel `manifest.json` for the date; delete the video's renderer scratch (`intermediate/render/`) once everything is stored (FR-906, constitution IV); FR-1102–1105, FR-1408. Status stays `producing`; `stage-review-request` sets `ready_for_review`.
  - Verify: covered by T087.
  - Done: complete Drive folder per video.
  - Implemented (Milestone 5): `stage-package` with `int-manifest`. Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.
- [X] T085 [US2] Build the daily summary and manifest finalization with 7-day cost warning and approval rate in workflows/ops/ops-daily-summary.json
  - Depends: T084
  - Files: `workflows/ops/ops-daily-summary.json`
  - Do: schedule 23:55 local; write `Daily-Summaries/YYYY-MM-DD.json` per contract (planned, produced, skipped with reasons, failed, awaiting review, published, spend by provider/model/channel/video vs caps); warn when the 7-day average cost per video exceeds the format target (FR-1409); include approval rate (SC-012); finalize manifests (FR-1104).
  - Verify: covered by T087.
  - Done: AC-1102 satisfied.
  - Implemented (Milestone 5): `ops-daily-summary`. Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.
