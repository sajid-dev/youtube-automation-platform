# Tasks: Daily scheduling

**Feature ID**: 007 · **Original IDs**: F3, US6 · **Status**: 4 of 4 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 3: Milestone 3 — Niche discovery and scheduling

- [X] T049 [US6] Build the daily planner (eligibility, allocation with weights and long-form rotation, production keys, skips, content calendar) in workflows/main/main-daily-plan.json
  - Depends: T034, T019, T030
  - Files: `workflows/main/main-daily-plan.json`
  - Do: runs `ops-auth-health` first; refuses to plan, and notifies, when `settings.timezone` is unset or differs from the n8n instance timezone (`GENERIC_TIMEZONE`); inserts `daily_plans` row (one per date, BR-303); allocates the slots still open for the date (`daily_total` and `daily_mix` minus videos already created for it, such as on-demand ones) across eligible channels by `channels.allocation_weight` and `channels.allowed_formats`, rotating long-form by least-recent (FR-301–303); creates `videos` in `planned`; records `no_eligible_channels` and notifies; writes planned slots to `Content-Calendar/YYYY-MM.json` per channel (FR-305).
  - Verify: covered by T056.
  - Done: three total slots per day, not per channel.
  - Implemented (Milestone 3): `plan_day()` + `workflows/main/main-daily-plan.json` (authorization check first, timezone refusal with notification, calendars written to `/work` and stored in `Content-Calendar`). Tests: `tests/e2e/test_scheduling.py`, `tests/db/test_scheduling_functions.py`.
- [X] T051 [US2] Build the production tick (daily-plan catch-up, lease claims with SKIP LOCKED, start gate by estimated cost, polling waiting stages) in workflows/main/main-production-tick.json
  - Depends: T049, T050
  - Files: `workflows/main/main-production-tick.json`
  - Do: Schedule every 2 minutes; run `main-daily-plan` if today's plan is missing and start time has passed (both in `settings.timezone`; this is the plan's only trigger); claim up to `max_parallel_videos` videos in `planned`/`producing`/`approved`/`publishing` with free leases and due `next_attempt_at`; a `planned` video starts only if `budget_status` shows the format's estimated cost fits (BR-302), otherwise it is skipped with reason; waiting stages are re-entered when `poll_after` has passed.
  - Verify: covered by T056.
  - Done: production advances unattended.
  - Implemented (Milestone 3): `claim_videos()` + `workflows/main/main-production-tick.json` (schedule gated by `settings.scheduler_enabled`, off in the test stack). Tests: `tests/e2e/test_scheduling.py` (tick claims and runs a due video; paused channel ignored; two concurrent `claim_videos()` calls never share a video), `tests/db/test_scheduling_functions.py` (max parallel, lease blocks a second claim, budget skip).
- [X] T055 [US6] Add Operator actions for on-demand production and channel pause/resume in workflows/ui/ui-review-decision.json
  - Depends: T047, T051
  - Files: `workflows/ui/ui-review-decision.json` (buttons are in the web channel pages, T121)
  - Do: action `produce_now` (channel, format) creates a video for today with the next slot number only while today has fewer videos of that format than `daily_mix` allows (skipped excluded), otherwise refuses with a message; same budget and approval rules (FR-307); actions per [contracts/review-webhooks.md](../012-human-approval-and-stories/contracts/review-webhooks.md); actions `pause_channel`/`resume_channel` (FR-208); each action logged as an event.
  - Verify: covered by T056.
  - Done: Operator can trigger and pause production without SQL.
  - Implemented (Milestone 3): `produce_now()` behind the `produce_now` action. Tests: `tests/db/test_scheduling_functions.py` (slot rules, refusals, on-demand before the plan), `tests/web/test_channels.py` (web and direct calls agree: not active → 422, full mix → 409).
- [X] T056 [US6] Add scheduling, allocation, lease, and duplicate-topic tests in workflows/test/test-scheduling.json and tests/e2e/test_scheduling.py
  - Depends: T051, T053, T054, T055, T013
  - Files: as named
  - Do: two channels → exactly 3 slots (2 Short, 1 long) total; second plan run adds nothing; an on-demand Short before the plan → plan adds 1 Short + 1 long-form and a further on-demand Short is refused (quickstart V1b); timezone mismatch → no plan + notification; paused or `auth_failed` channel gets no slot; one channel gets all 3; no channels → `no_eligible_channels` + notification; long-form rotates over consecutive days; two concurrent ticks claim a video once; a near-duplicate topic is rejected; video advances through research with mock providers (US6 scenarios 1–2, AC-301–302, AC-102).
  - Verify: passes in the test stack.
  - Done: Milestone 3 checkpoint met.
  - Implemented (Milestone 3): `tests/e2e/test_scheduling.py` and `tests/db/test_scheduling_functions.py` through the `test-harness` workflow (no separate `test-scheduling.json`). Concurrency is checked on `claim_videos()`, the tick's claim step, called from two sessions at once.
