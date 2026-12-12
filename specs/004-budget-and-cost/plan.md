# Implementation Plan: Budget and cost

**Feature ID**: 004 · **Original IDs**: F14, US4 · **Status**: 5 of 8 tasks checked, 3 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 9. Budget and cost tracking

- **Before** each paid request, the capability calls `budget_reserve(channel, video, stage_run,
  capability, provider, model, units_estimate)`, which in one transaction: finds the price (none →
  error, fail closed), computes the estimate, locks the `budget_days` row, checks
  `video_spent + video_reserved + estimate ≤ format cap` and `day_spent + day_reserved + estimate ≤ daily cap` (and,
  when the channel has a budget, channel charges since the start of its day, month or year + estimate ≤
  channel budget, FR-1411), and inserts a `reserved` cost entry.
- **After**, `budget_settle(entry, units_actual, usd_actual)` records the actual cost (or keeps
  the estimate marked `estimated`); `budget_release(entry)` zeroes a reservation for a request
  that was never sent. Failed attempts that the provider charged stay as charged rows.
- A failed reserve returns `budget_blocked` to the stage; `main-advance-video` sets the video to
  `budget_blocked`, records the reason, and notifies. Blocked videos are reconsidered on the next
  budget day only if `resume_budget_blocked` is on (default off).
- `stage-package` writes `cost_report.json` from `cost_entries` and checks the sum to the cent;
  `ops-daily-summary` reports spend by provider, model, channel, and video against caps.
