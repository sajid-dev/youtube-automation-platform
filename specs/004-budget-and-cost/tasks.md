# Tasks: Budget and cost

**Feature ID**: 004 · **Original IDs**: F14, US4 · **Status**: 5 of 8 tasks checked, 3 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 2: Milestone 2 — Channel and storage setup

- [X] T021 Create budget tables and functions `budget_reserve`, `budget_settle`, `budget_release`, `budget_status` in db/migrations/20261202000007_budget.sql
  - Depends: T020
  - Files: `db/migrations/20261202000007_budget.sql`
  - Do: per data-model.md: `budget_days.budget_date`, `budget_days.daily_cap_usd`, `budget_days.reserved_usd`, `budget_days.spent_usd`; `cost_entries.budget_date`, `cost_entries.channel_id`, `cost_entries.video_id`, `cost_entries.stage_run_id`, `cost_entries.capability`, `cost_entries.provider`, `cost_entries.model`, `cost_entries.attempt`, `cost_entries.units_estimated`, `cost_entries.units_actual`, `cost_entries.estimated_usd`, `cost_entries.actual_usd`, `cost_entries.is_estimated_actual`, `cost_entries.status`, `cost_entries.settled_at`. Functions per data-model.md "Budget functions"; budget date from `settings.timezone`; caps read from current `settings` on every call (mid-day changes apply to later steps) and the day row's `daily_cap_usd` refreshed for reporting; raise `pricing_missing` when any unit lacks a price (fail closed); lock the day row `FOR UPDATE`; maintain `videos.spent_usd`.
  - Verify: basic pytest in `tests/db/test_budget_functions.py`: reserve → settle moves amounts; over-cap reserve raises; two open reservations on one video count together toward its cap; missing price raises (full matrix in T096).
  - Done: functions callable by the `ytauto` role.

## Phase 3: Milestone 3 — Niche discovery and scheduling

- [X] T039 [US4] Build the budget wrapper workflow calling `budget_reserve`/`budget_settle`/`budget_release`/`budget_status` in workflows/int/int-budget.json
  - Depends: T021, T027
  - Files: `workflows/int/int-budget.json`, `workflows/test/test-int-budget.json`
  - Do: maps database exceptions to `budget_exceeded_video|day|channel` and `pricing_missing` (not retryable); returns remaining amounts.
  - Verify: test: reserve within cap ok; over cap returns `budget_exceeded_day`; missing price returns `pricing_missing`.
  - Done: capabilities can enforce the budget (FR-1403–1405).
  - Implemented (Milestone 3): `budget_call()` (migration `20261203000011_scheduling.sql`) behind `workflows/int/int-budget.json`, adding `limit_usd` (`budget_exceeded_run`) for a run's own cap. Tests: `tests/e2e/test_caps_text.py` (reserve/settle/release/status, `budget_exceeded_day`, `budget_exceeded_video`, `pricing_missing`, invalid operation) through the `test-harness` workflow instead of a separate `test-int-budget.json`.

## Phase 7: Milestone 7 — Reliability and final testing

- [X] T094 [US4] Complete budget-blocked handling: video status, reasons, notification, and optional resume on the next budget day in workflows/main/main-advance-video.json and workflows/main/main-production-tick.json
  - Depends: T050, T051, T039, T025
  - Files: as named
  - Do: `budget_blocked` outcome sets video status and `failure_reason`, logs `budget_blocked`, notifies once per video (FR-1407); blocked videos reconsidered on a new budget day only when `resume_budget_blocked` is true; pre-approved fallbacks from `provider_configs.fallback_for` tried before blocking (BR-1403).
  - Verify: covered by T096.
  - Done: budget limits stop production cleanly.
  - Implemented (Milestone 7): migration `20261205000015_reliability.sql` (`provider_config_for`, fallback branch in `stage_finish`, `production_claim` with resume), once-per-video budget notice in `notification_gate`. Tests: `tests/db/test_reliability.py`, `tests/e2e/test_budget.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T095 [US4] Build the settings webhook for caps, mix, start time, timezone, allocations, thresholds, provider configurations, prices, and quotas with validation in workflows/ui/ui-settings.json
  - Depends: T115, T022
  - Files: `workflows/ui/ui-settings.json`
  - Do: per [contracts/review-webhooks.md](../012-human-approval-and-stories/contracts/review-webhooks.md) `POST /webhook/ui/settings` (Header Auth, JSON; replaces the planned n8n Form): rejects non-positive caps, caps above $10 per video or $30 per day, and allocations over the daily cap (FR-1406); warns when a cap is below $5 per video or $15 per day (allowed for test runs); provider configs, new price rows, and quotas validated by the existing constraints; no field accepts a key or token (FR-1707); changes apply to steps not yet started (FR-304, FR-1402); logs `settings_changed` with old and new values. Pages are T126.
  - Verify: covered by T096.
  - Done: Operator changes configuration without SQL.
  - Implemented (Milestone 7): `workflows/ui/ui-settings.json` with `apply_settings()`; adds kind `channel_allocation`; fixes the web secret filter that refused `max_tokens`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T096 [US4] Add the full budget test matrix (database and end to end) in tests/db/test_budget_functions.py, workflows/test/test-budget.json, tests/e2e/test_budget.py
  - Depends: T094, T095, T021, T013
  - Files: as named
  - Do: per-format caps; daily cap with reservations from two parallel videos (no overspend under concurrency); channel allocation; retries create separate entries counted toward caps (FR-1405); missing price fails closed; mid-day cap change affects only later steps; quickstart V3 end to end; daily summary shows spend vs caps (US4 scenarios 1–3, AC-1401).
  - Verify: passes.
  - Done: constitution VII verified.
  - Written (Milestone 7): `tests/e2e/test_budget.py` (through `test-harness`, no separate `test-budget.json`) and the existing `tests/db/test_budget_functions.py`. Differences: V3 uses the per-video cap and parallel reservations use a channel allocation; a mid-day cap change has no dedicated case.
  - Added later: a mid-day cap change case in `tests/db/test_reliability.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. V3 uses the per-video cap and the parallel case a channel allocation.
- [ ] T097 [P] [US4] Write the provider pricing runbook (where to read current prices, units per provider, how to enter and update rows, YouTube quota confirmation) in docs/runbooks/provider-pricing.md
  - Depends: T022
  - Files: `docs/runbooks/provider-pricing.md`
  - Do: one section per provider with the unit names from data-model.md `provider_pricing.unit`; SQL or settings-form steps; reminder that prices are never hardcoded (BR-1402).
  - Verify: used during T109.
  - Done: Operator can price every configured model.
  - Update (web application, 2026-12-02): entering prices and confirming quotas is done on the web Providers page (T126); SQL stays documented as the fallback.
  - Written (Milestone 7): `docs/runbooks/provider-pricing.md`; used during T109, which has not run.
  - Open: used during T109.

## Phase 13: Lower AI cost (Operator decision 2026-12-07)

- [ ] T154 Channel budgets per day, month or year (FR-1406, FR-1411; Operator decision 2026-12-07): db/migrations/20261207000024_channel_budget_period.sql (`channels.budget_usd` + `budget_period`, `channel_budget_start()`, `channel_budget_per_day()`, allocation triggers, `budget_reserve()`, `budget_status()`, `apply_settings()` kind `channel_allocation`); workflows/ui/ui-channel-onboarding.json (Channel budget USD and Budget period fields); web/src/lib/format.ts (`formatBudget`, `budgetPerDay`), web/src/server/schemas.ts, web/src/server/queries/{settings,channels,overview}.ts, web/src/app/settings/page.tsx, web/src/app/channels/page.tsx, web/src/app/channels/[id]/page.tsx, web/src/app/page.tsx
  - Do: data-model.md (`channels`, budget functions), contracts/review-webhooks.md (`channel_allocation`, onboarding form), contracts/web-app.md (/, /channels, /channels/[id], /settings).
  - Verify: tests/db/test_constraints.py (month and year averages against the daily cap, period needs an amount); tests/db/test_budget_functions.py (month counts charges since the first, ignores last month, budget_status period keys); tests/db/test_reliability.py (refused year and week); tests/e2e/test_budget.py; tests/web/test_channels.py; web/tests/schemas.test.ts, web/tests/format.test.ts.
  - Evidence (2026-12-07): migration up and down run on the stack database inside a rolled-back transaction (300 a month accepted, spend on the 1st counted for the month and not for today, 20,000 a year and period week refused, cleared budget back to day, down restores daily_budget_usd); web typecheck and web/tests passed.
  - Stack (2026-12-07): migration applied and ui-channel-onboarding imported and published; web rebuilt.
  - Not yet verified: the database, e2e and Python web tests above (not run); the onboarding form and Settings page with a month or year budget.
- [ ] T155 Model usage per run (FR-1412; Operator decision 2026-12-07): db/migrations/20261207000025_model_usage.sql (`cost_entries.run_key`, `route`, `step` set by `budget_call()`; earlier entries linked to their run by its events; view `model_usage`); workflows/cap/cap-llm.json, cap-web-research.json (also passes `run_key` to its extraction), cap-image.json, cap-tts.json, cap-video-clip.json, cap-embed.json (scripts/wfgen/stages_m8.py) pass `run_key`, `route`, `step` (cap-llm: `prompt_name`) with the reservation; workflows/main/main-niche-discovery.json passes its run key to research, evaluation and embedding (main-niche-names already did); web/src/lib/usage.ts, web/src/server/queries/usage.ts, web/src/app/usage/page.tsx, web/src/app/usage/[run]/page.tsx, web/src/components/usage-tables.tsx, navigation item Model usage (Insights)
  - Do: data-model.md (`cost_entries`, view `model_usage`), contracts/capabilities.md (common input `run_key`, `step`), contracts/web-app.md (/usage, /usage/[run]), plan.md (read models).
  - Verify: tests/db/test_model_usage.py; tests/web/test_usage.py; web/tests/usage.test.ts, web/tests/nav.test.tsx; a live niche discovery after import shows its research, extraction, evaluation and embedding calls under its run with steps.
  - Evidence (2026-12-07): migration up and down run on the stack database inside a rolled-back transaction: the four existing entries linked to nd-20261206-202930-05de5f and cn-1-20261207-052347-7f5835, a reservation through budget_call() recorded run, route and step; the page queries run on those records (discovery run: 3 calls, 128,444 input and 10,788 output tokens, 5 web searches, $0.7796); web typecheck, lint and web/tests passed; workflow lint passed.
  - Stack (2026-12-07): migration applied (after a backup), the eight changed workflows imported and published, web rebuilt; /usage and /usage/nd-20261206-202930-05de5f show the discovery run ($0.78).
  - Not yet verified: tests/db/test_model_usage.py and tests/web/test_usage.py (not run); a live niche discovery after the import.
