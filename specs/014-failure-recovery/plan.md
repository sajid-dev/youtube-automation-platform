# Implementation Plan: Failure handling and recovery

**Feature ID**: 014 · **Original IDs**: F16, US5 · **Status**: 5 of 6 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 11. Error handling and retries

- **Inside stages**: provider and integration errors are caught and returned as
  `{retryable, code, message, provider}`; the stage returns `failed` with that error.
- **Retry policy** (`main-advance-video`): `retryable` → next attempt at `now + 60 s × 2^(attempt-1)`
  up to `max_attempts` (default 3); non-retryable, refusals, validation, and budget errors → no
  retry. Each attempt is a new `stage_runs` row.
- **Unexpected workflow errors**: `ops-error-handler` (the Error Workflow of every `main-`,
  `stage-`, `ops-`, and `ui-` workflow) records an event, marks the open stage run failed
  (retryable), releases the lease, and notifies on permanent failure.
- **Restarts**: leases expire after 45 minutes; the next tick reclaims and resumes from the last
  `succeeded` stage. Stage outputs are only marked complete after Drive storage, so partial work is
  redone, never trusted.
- **Duplicates**: unique production key; one daily plan row per date; unique `(video_id, stage,
  attempt)`; unique `youtube_video_id`; upload intent + adopt guard.
- **Operator actions**: retry from failed stage or abandon (buttons in the web application, carried
  out by `ui-review-decision`, recorded as events).

Status (Milestone 7): retry and abandon, fallback providers, budget resume, notification
de-duplication, housekeeping, settings, backups and restore are implemented and tested with mock providers.
