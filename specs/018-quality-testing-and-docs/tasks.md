# Tasks: Quality, testing and docs

**Feature ID**: 018 · **Original IDs**: Constitution XI · **Status**: 6 of 9 tasks checked, 3 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 1: Milestone 1 — Local foundation

- [X] T009 [P] Add secret scanning: gitleaks configuration and a pre-commit hook installer in .gitleaks.toml, .githooks/pre-commit, scripts/install-git-hooks.sh
  - Depends: T001
  - Files: `.gitleaks.toml`, `.githooks/pre-commit`, `scripts/install-git-hooks.sh`
  - Do: hook runs `gitleaks protect --staged`; allowlist only `.env.example` placeholders and fixtures; installer sets `core.hooksPath`.
  - Verify: staging a file with a fake key pattern blocks the commit; a clean commit passes.
  - Done: hook active after running the installer (constitution III).
- [X] T011 [P] Implement the workflow linter enforcing constitution I/III rules in scripts/check_workflows.py with tests in tests/lint/test_check_workflows.py
  - Depends: T001
  - Files: `scripts/check_workflows.py`, `tests/lint/test_check_workflows.py`, `tests/lint/fixtures/*.json`
  - Do: fail when a workflow has > 40 nodes, an Execute Command or SSH node, a Code node > 100 lines or using `fetch`/`$http`/`require('http')`/`child_process`, no Error Workflow setting (except `int-`, `cap-`, `test-` called sub-workflows that propagate errors), no description, a name without an allowed prefix (`main-`, `stage-`, `cap-`, `int-`, `ui-`, `ops-`, `test-`), or secret-like strings.
  - Verify: one passing and one failing fixture per rule.
  - Done: linter exits non-zero on any violation; tests pass.
- [X] T013 Create the single test entry point running lint, gitleaks, pytest suites, and the test stack in scripts/run-tests.sh
  - Depends: T009, T011, T012
  - Files: `scripts/run-tests.sh`, `tests/requirements.txt`, `tests/conftest.py`
  - Do: steps in order with clear failure output; creates a Python venv; brings the test stack up and down; checks `.env.example` contains every variable referenced in compose files.
  - Verify: runs green on the current repository (lint has no workflows yet).
  - Done: one command runs every automated check.

## Phase 2: Milestone 2 — Channel and storage setup

- [X] T023 Add database migration and constraint tests for every table in tests/db/test_migrations.py and tests/db/test_constraints.py
  - Depends: T022, T013
  - Files: `tests/db/conftest.py`, `tests/db/test_migrations.py`, `tests/db/test_constraints.py`
  - Do: apply all migrations to an empty database; one test per rule listed in data-model.md "Validation rules from the spec" and the T017–T020 Verify lines.
  - Verify: tests fail on a deliberately broken constraint (spot check) and pass otherwise.
  - Done: included in `scripts/run-tests.sh` (constitution IX).
  - Implemented (Milestone 2): plus `tests/db/test_drive_paths.py` for migration `20261202000009_drive_paths.sql` (Drive path functions used by T029/T030).

## Phase 7: Milestone 7 — Reliability and final testing

- [X] T106 Add the full-day end-to-end test across two channels with timing measurement in tests/e2e/test_full_day.py and workflows/test/test-full-day.json
  - Depends: T092, T101
  - Files: as named
  - Do: mock providers; daily plan → three videos to `ready_for_review` → approve all (one now, one scheduled, one keep private) → published states; record elapsed time from start to the third review-ready video (SC-001 target 6 h at real speeds; mock run must finish within 30 minutes); every record attributable to exactly one channel (AC-201).
  - Verify: passes; timing written to the test report.
  - Done: whole pipeline proven end to end.
  - Written (Milestone 7): `tests/e2e/test_full_day.py` (through `test-harness`, no separate `test-full-day.json`).
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. Plan to third review-ready video: 326 s with stub rendering. No separate `test-full-day.json`.
- [X] T107 Write the requirements traceability document mapping every FR and acceptance criterion to tasks and tests in docs/traceability.md
  - Depends: T106
  - Files: `docs/traceability.md`
  - Do: table FR/AC/SC → implementing workflow or file → test; flag anything without a test.
  - Verify: no FR-101–FR-1607 or AC entry left unmapped.
  - Done: coverage visible for future changes.
  - Update (web application, 2026-12-02): includes F17 (FR-1701–1711), AC-1701–1704, and US8.
  - Written (Milestone 7): `docs/traceability.md`, generated by `scripts/make-traceability.py`. Every requirement is mapped to its feature's tasks and tests; many are not named individually by any test file (listed there).
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. All 148 FR and AC rows have feature tasks and feature tests.
- [ ] T108 [P] Write the project README and finalize installation and startup runbooks in README.md, docs/runbooks/installation.md, docs/runbooks/startup-shutdown.md
  - Depends: T104
  - Files: as named
  - Do: overview, architecture diagram link, quick commands, where everything lives, links to all runbooks; installation updated with migrations, workflow import, credentials list (names only), settings form, timezone.
  - Verify: a fresh clone following README → installation reaches a healthy stack.
  - Done: FR-1508 documentation complete.
  - Update (web application, 2026-12-02): README and installation include the web application (address, sign-in, `scripts/set-web-password.sh`).
  - Written (Milestone 7): README, installation, startup and web runbooks updated; a fresh clone has not been followed through.
  - Open: a fresh clone has not been followed through.
- [ ] T109 Run real-provider validation on one private test channel (quickstart V8–V13) and record results in docs/validation/2026-real-provider-run.md
  - Depends: T097, T104, T106, T036
  - Files: `docs/validation/2026-real-provider-run.md`
  - Do: Operator supplies accounts and credentials (none created or invented by the implementation); low test caps; niche discovery, onboarding, one Short produced, approved "keep private", verified on YouTube, backup and restore; record costs vs caps and timings; adjust `provider_quotas` and pricing rows from what was observed; confirm every item marked **verify at setup** in research.md (YouTube quota costs, `publishAt` and private-upload behavior, Shorts thumbnails, fal.ai endpoints and billing units, ElevenLabs timestamps and request stitching, Claude web search tool version and pricing, server-side fallback) and record each result.
  - Verify: each V-step marked pass or fail with notes.
  - Done: SC-010 measured; system ready for daily use.
  - Blocked: needs the Operator's own accounts, keys and a private test channel. `docs/validation/2026-real-provider-run.md` is prepared and marked not run.
- [ ] T110 Run the final quality gate (lint, gitleaks, full test suite, workflow export with no diff, spec checklist) and record the result in docs/validation/final-gate.md
  - Depends: T107, T108, T109, T129
  - Files: `docs/validation/final-gate.md`
  - Do: `scripts/run-tests.sh` green; `scripts/export-workflows.sh` leaves no diff; every workflow has an Error Workflow and passes lint; constitution check from plan.md re-confirmed.
  - Verify: gate record lists versions (n8n, PostgreSQL, renderer image) and results.
  - Done: implementation complete.
  - Update (web application, 2026-12-02): the gate also runs the web image `test` target, `npm audit --omit=dev` (no high or critical findings), the bundle secret scan from T118, and `tests/web/`.
  - Blocked: needs a full test run and T109. Not started.
