# Tasks: Web admin dashboard

**Feature ID**: 016 · **Original IDs**: Constitution XII; Phase 8 · **Status**: 8 of 10 tasks checked, 2 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 8: Operator admin dashboard (approved 2026-12-06)

- [X] T130 Amend the constitution to v1.2.0 and record the approved update in .specify/memory/constitution.md and PROJECT_REQUIREMENTS.md
  - Depends: T111
  - Do: principle XII allows the admin dashboard; out of scope narrowed; spec, plan and contracts updated.
  - Done: governance allows the dashboard.
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.
- [X] T131 [US8] Add `operator_operation()` and the backup request in db/migrations/20261206000016_admin_dashboard.sql and scripts/backup-loop.sh
  - Depends: T098, T103
  - Do: per data-model.md "Admin dashboard"; the backup loop takes a requested backup within a minute and logs `backup_done` / `backup_failed`.
  - Verify: tests/db/test_admin_dashboard.py; tests/smoke/test_restore.py.
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.
- [X] T132 [US8] Build the `ui-operations` webhook in workflows/ui/ui-operations.json
  - Depends: T131
  - Do: per contracts/review-webhooks.md `/webhook/ui/operations`.
  - Verify: tests/web/test_admin.py.
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.
- [X] T133 [US8] Build the operations page and route in web/src/app/operations/page.tsx and web/src/app/api/operations/route.ts
  - Depends: T132
  - Do: FR-1712, FR-1713; health probes of n8n and the renderer.
  - Verify: tests/web/test_admin.py.
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.
- [X] T134 [US8] Build the trends page with server-drawn SVG charts in web/src/app/trends/page.tsx and web/src/lib/charts.ts
  - Depends: T118
  - Do: FR-1714; no chart library.
  - Verify: web/tests/charts.test.ts; tests/web/test_admin.py (AC-1707).
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.
- [X] T135 [US8] Add bulk retry and abandon of stopped videos to web/src/app/videos/page.tsx
  - Depends: T132
  - Do: FR-1715.
  - Verify: tests/web/test_admin.py (AC-1706).
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.
- [X] T136 [US8] Build the admin layout: sidebar, themes, auto-refresh, searchable paged lists and the event log in web/src/app/layout.tsx, web/src/components/, web/src/app/events/page.tsx
  - Depends: T127
  - Do: FR-1716.
  - Verify: web/tests/nav.test.tsx; tests/web/test_admin.py.
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.
- [X] T137 [US8] Add dashboard tests and update the web runbook in tests/web/test_admin.py, tests/db/test_admin_dashboard.py, docs/runbooks/web-app.md
  - Depends: T131–T136
  - Verify: passes on the test stack.
  - Evidence (2026-12-06): on a fresh test stack, `tests/db/test_admin_dashboard.py`, `tests/db/test_migrations.py`, `tests/web/test_admin.py` and the existing web page, auth, API, settings and channel tests passed (98); web lint, typecheck and 88 unit tests passed; workflow lint clean. Not done: a visual check in a browser (the test sign-in could not be used) and a full-suite regression run.

## Phase 13: Lower AI cost (Operator decision 2026-12-07)

- [ ] T159 One per-channel table on the Overview (FR-1702, FR-1714, FR-1406; Operator decision 2026-12-07): web/src/app/page.tsx (Spend by channel removed; the Totals for the period table lists every channel with status, period figures, its own budget and what is left of it now), web/src/server/queries/trends.ts (`periodSummary` rows carry id, slug, status), web/src/server/queries/overview.ts (channel budgets without the day's video count)
- [ ] T161 Overview redesign (FR-1702; Operator decision 2026-12-07): web/src/app/page.tsx (no Run niche discovery button; headline cards for awaiting review, needing attention, pending decisions and active channels; today's production with a status bar beside the daily budget meter; recent publications beside the 10 latest events), web/src/components/overview.tsx (Panel, StatusBar, BudgetMeter), web/src/components/status-badge.tsx (`statusTone`), web/src/server/queries/overview.ts (system channel not named on events); tests/web/test_pages.py, web/tests/overview.test.tsx
  - Do: contracts/web-app.md (/), spec.md (FR-1714), docs/runbooks/web-app.md.
  - Verify: tests/web/test_pages.py (`test_overview_counts_equal_direct_sql`).
  - Not yet verified: tests/web/test_pages.py (not run).
