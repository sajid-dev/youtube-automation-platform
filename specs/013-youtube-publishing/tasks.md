# Tasks: YouTube publishing

**Feature ID**: 013 · **Original IDs**: F13 · **Status**: 5 of 5 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 2: Milestone 2 — Channel and storage setup

- [X] T033 [US6] Build the YouTube router with quota accounting and error normalization in workflows/int/int-youtube.json
  - Depends: T032, T017
  - Files: `workflows/int/int-youtube.json`
  - Do: look up `channels.adapter_workflow_id` and `youtube_channel_id`; check and increment `quota_usage` against `provider_quotas` in one transaction (defer with `quota_exhausted`, retryable after reset, FR-1306); call the adapter by ID; map HTTP errors (401/403 auth → not retryable, 5xx/429 → retryable).
  - Verify: test-stack test with the mock adapter: quota exhausted path; mismatch path.
  - Done: all YouTube calls go through this workflow.
  - Implemented (Milestone 2): tested in `tests/e2e/test_channels.py` (mock adapter): quota exhausted, mismatch, unknown method, unknown adapter. Live YouTube not verified.

## Phase 6: Milestone 6 — Approval and publishing

- [X] T090 [US3] Build the private upload stage with channel verification, upload intent, adopt-existing guard, captions, and thumbnail in workflows/stage/stage-upload.json
  - Depends: T089, T033
  - Files: `workflows/stage/stage-upload.json`
  - Do: per plan.md section 5 and research R5: quota check; adapter channel check (FR-1302); create `publications` with `upload_intent_at`; if a prior intent has no video ID, list the channel's uploads since that intent and adopt a private video with the same title and a duration within 1 second of the final video; else `upload_video` (re-downloading `final_video.mp4` from Drive if the working copy is gone) with `privacyStatus=private` always explicit and never `publishAt`, `selfDeclaredMadeForKids`, `containsSyntheticMedia` from the approval; store `youtube_video_id` and URL immediately (FR-1304); `captions.insert`; `thumbnails.set` (Shorts failure tolerated); status `publishing` (FR-1301).
  - Verify: covered by T093 and T102.
  - Done: one private upload per approved video.
  - Implemented (Milestone 6): `stage-upload` with `int-local-asset`, `int-youtube-find-upload`, `int-youtube-extras`; adapter template extended with captions and thumbnail uploads; live YouTube calls never made.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T091 [US3] Build the publish stage (poll processing, re-check approval and hashes, apply the choice, notify) in workflows/stage/stage-publish.json
  - Depends: T090
  - Files: `workflows/stage/stage-publish.json`
  - Do: `waiting` until processing succeeds or fails; re-validate the approval and hashes immediately before any privacy change (BR-1302); on mismatch make no change, keep the video private, set the publication `failed` with `approval_invalid`, and notify; `approve_publish_now` → public; `approve_publish_at` → set `publishAt` (privacy stays private; publish now if the time has passed), status `scheduled`; `approve_keep_private` → status `private`; set `published_at`, video `published`; notify (FR-1303, FR-1307); processing failure → `failed` + notification.
  - Verify: covered by T093.
  - Done: AC-1201 enforced at publish time.
  - Implemented (Milestone 6): `stage-publish`; live YouTube calls never made.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T092 [US3] Add publication status tracking to manifests, the daily summary, the web history, and the status history in workflows/stage/stage-publish.json, workflows/ops/ops-daily-summary.json, web/src/app/videos/[id]/page.tsx
  - Depends: T091, T085, T120
  - Files: as named
  - Do: every `publications.status` change logs an event with timestamp (FR-1305); manifests show YouTube URL and status; daily summary counts published, scheduled, private; the web video page (T120) shows publication status, scheduled time, and the YouTube link, and the overview lists recent publications.
  - Verify: covered by T093.
  - Done: AC-1302 visible to the Operator.
  - Implemented (Milestone 6): `publication_status` events, `publications` counts in the daily summary, manifest rewrite, recent publications on the overview.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

## Phase 7: Milestone 7 — Reliability and final testing

- [X] T102 [US5] Add duplicate-upload prevention tests (crash between upload and ID storage, adopt existing, quota deferral, re-run of a published video) in tests/e2e/test_upload_idempotency.py and workflows/test/test-upload-idempotency.json
  - Depends: T090, T093
  - Files: as named
  - Do: simulate failure after the mock adapter creates a video but before the ID is stored → retry adopts it, one publication (quickstart V7, US5 scenario 4); a video with `youtube_video_id` is never uploaded again (BR-1301); quota exhausted → deferred, notified; unique constraint rejects a second publication.
  - Verify: passes in the test stack.
  - Done: AC-1301 covered.
  - Written (Milestone 7): `tests/e2e/test_upload_idempotency.py` with `tests/e2e/test_publishing.py`; `stage-upload` now notifies when the quota defers an upload.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. No separate `test-upload-idempotency.json`.
