# Tasks: Failure handling and recovery

**Feature ID**: 014 · **Original IDs**: F16, US5 · **Status**: 5 of 6 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 2: Milestone 2 — Channel and storage setup

- [X] T026 Build the Error Workflow that records failures, marks the open stage run failed (retryable), releases the video lease, and notifies in workflows/ops/ops-error-handler.json
  - Depends: T024, T025
  - Files: `workflows/ops/ops-error-handler.json`, `workflows/test/test-ops-error-handler.json`
  - Do: Error Trigger; resolves video and stage from the failed execution's input; updates `stage_runs` and `videos.lease_*`; logs `stage_failed`; calls `int-notify` (dedupe added in T099).
  - Verify: test forces an error in a dummy stage; asserts event, stage run `failed`, lease cleared.
  - Done: set as Error Workflow for every `main-`, `stage-`, `ops-`, `ui-` workflow from here on (FR-1603).
  - Implemented (Milestone 2): tested with `workflows/test/test-failing-stage.json` via webhook (no `test-ops-error-handler.json`).

## Phase 7: Milestone 7 — Reliability and final testing

- [X] T098 [US5] Complete retry policy and Operator recovery actions (retry from failed stage, abandon) with needs-attention views in workflows/main/main-advance-video.json, workflows/ui/ui-review-decision.json, web/src/app/page.tsx, web/src/app/videos/[id]/page.tsx
  - Depends: T050, T089, T119, T120
  - Files: as named
  - Do: classify errors per research R6 and the contract codes (FR-1601); exhausted retries → `failed` with reason; actions `retry_video` (resets attempts for the failed stage; returns the video to `producing`, or to `publishing` for a failed upload or publish stage) and `abandon_video`; needs-attention list of failed, quality-failed, budget-blocked videos (FR-1606).
  - Verify: covered by T101.
  - Done: every failure is either retried or visible to the Operator.
  - Update (web application, 2026-12-02): the needs-attention list is on the web overview (T119) and the retry/abandon buttons on the web video page (T120); `ui-review-decision` serves them as JSON actions on `/webhook/ui/action` instead of an n8n HTML section.
  - Implemented (Milestone 7): `operator_recover()` and the `retry_video` / `abandon_video` actions in `ui-review-decision`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T099 [US5] Add failure notifications with one-hour de-duplication and a 5-minute delivery target in workflows/ops/ops-error-handler.json and workflows/int/int-notify.json
  - Depends: T026, T025
  - Files: as named
  - Do: permanent failures and exhausted retries notify immediately; same `type` + `video_id` suppressed for 1 hour; failures still recorded when email is down and listed in the daily summary (FR-1603, AC-1602).
  - Verify: covered by T101.
  - Done: SC-011 measurable from event timestamps.
  - Implemented (Milestone 7): `int-notify` de-duplication and `notification_undelivered`, listed in the daily summary. `ops-error-handler` needed no change.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T100 [US5] Build housekeeping: review reminders, expired leases, `/work` cleanup, disk-space check, and retrying failed notifications in workflows/ops/ops-housekeeping.json
  - Depends: T051, T025
  - Files: `workflows/ops/ops-housekeeping.json`
  - Do: hourly; reminder when review pending > `review_reminder_hours` (FR-1205); clear expired leases; delete working copies of videos in a final status (published, rejected, abandoned, skipped) after `work_retention_days`; stop production and notify when free disk < 10 GB (edge case); resend unsent review notifications.
  - Verify: covered by T101.
  - Done: system stays tidy unattended.
  - Update (web application, 2026-12-02): reminder emails link to `<settings.web_base_url>/review/videos/<video_id>` (T114).
  - Implemented (Milestone 7): `workflows/ops/ops-housekeeping.json`, renderer `/disk` and `/workdirs/remove`; `ops-auth-health` now also runs daily.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T101 [US5] Add resilience tests: kill n8n mid-stage, renderer restart mid-job, Drive unavailable, duplicate triggers in tests/e2e/test_resilience.py and workflows/test/test-resilience.json
  - Depends: T098, T099, T100, T087
  - Files: as named
  - Do: stop n8n during `images` and restart → resumes at `images`, no duplicate cost entries for completed stages (quickstart V4, AC-1601, US5 scenario 2); restart renderer during a job → retry reuses segments; mock Drive failure → stage not completed, retried; two plan triggers and two ticks → no duplicates (US5 scenario 3); temporary provider error retried with backoff (US5 scenario 1); permanent failure notified within 5 minutes.
  - Verify: passes in the test stack.
  - Done: SC-006 checked on this hardware.
  - Written (Milestone 7): `tests/e2e/test_resilience.py` (through `test-harness`, no separate `test-resilience.json`).
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. No separate `test-resilience.json`.
- [ ] T105 [P] [US5] Write failure recovery and credential rotation runbooks in docs/runbooks/failure-recovery.md and docs/runbooks/credential-rotation.md
  - Depends: T098
  - Files: as named
  - Do: diagnosing a failed video from events and stage runs; retry/abandon; renderer and Drive outages; re-authorizing a channel; rotating each provider key and the review Basic Auth; leaked-secret procedure (constitution III, FR-1508).
  - Verify: peer read-through; commands referenced exist.
  - Done: all runbooks in plan.md present.
  - Update (web application, 2026-12-02): credential rotation covers `WEB_N8N_API_KEY` (rotate in `.env`, re-run `scripts/setup-credentials.sh`, restart `web`), `WEB_SESSION_SECRET`, `WEB_DB_PASSWORD` (re-run `scripts/setup-web-role.sh`), and the Operator password (`scripts/set-web-password.sh`).
  - Written (Milestone 7): `docs/runbooks/failure-recovery.md`, `credential-rotation.md`; no read-through yet.
  - Open: no read-through yet.
