---

description: "Task list for the end-to-end AI YouTube production and publishing automation"
---

# Tasks: End-to-End AI YouTube Production and Publishing Automation

**Input**: Design documents from `specs/001-youtube-automation-pipeline/` — [spec.md](spec.md),
[plan.md](plan.md), [research.md](../../000-platform-foundation/research.md), [data-model.md](../../000-platform-foundation/data-model.md),
[contracts/](../../000-platform-foundation/contracts-index.md), [quickstart.md](../../000-platform-foundation/quickstart.md); constitution v1.1.0.

**Prerequisites**: plan.md and spec.md (required); all other design documents are available.

**Tests**: Included. The constitution (XI) and the spec (FR-1508, acceptance criteria) require
automated tests for critical workflows; each task carries its own validation requirement.

**Organization**: Phases follow the seven milestones requested for implementation. Inside each
milestone, tasks carry a user-story label from spec.md so coverage stays traceable:
US1 install and run locally · US2 produce a review-ready video · US3 review, approve, publish ·
US4 budget · US5 failure recovery · US6 daily multi-channel scheduling · US7 niche discovery and
channel setup · US8 local web application. Shared infrastructure tasks have no story label.

**Architecture update 2026-12-02 (Next.js web application)**: tasks T111–T129 were added and the
pending UI tasks T045–T047, T055, T086, T088, T089, T092, T095 were rewritten so that pages live in
`web/` and n8n `ui-` workflows become authenticated JSON webhooks. Completed tasks T001–T037 are
unchanged. New task IDs continue after T110, so IDs are not in file order. The web work is grouped
in web milestones W1 foundation, W2 integration, W3 UI, W4 integration testing: Phase 2W holds W1,
W2, and the W3 pages whose data already exists; T046 and T121 (M3), T088, T124, and T129 (M6), and
T126 (M7) sit in the milestones whose back end they need. Constitution v1.1.0 applies.

## Format

```text
- [ ] T### [P] [US#] Description with file path
  - Depends: task IDs that must be complete first
  - Files: files or components created or changed
  - Do: implementation requirements
  - Verify: validation and test requirements
  - Done: completion criteria
```

- **[P]**: can run in parallel with other [P] tasks in the same milestone (different files, no
  unfinished dependencies).
- Every task that creates or changes an n8n workflow also exports it to `workflows/` with
  `scripts/export-workflows.sh` and passes `scripts/check_workflows.py` before it is complete.
- "Test stack" means `docker compose -p ytauto-test` with mock providers (T012).

## Path Conventions

Paths follow plan.md "Project Structure": `docker-compose*.yml`, `db/`, `workflows/<layer>/`,
`prompts/`, `renderer/`, `web/`, `fixtures/`, `scripts/`, `tests/`, `docs/runbooks/`.

---

## Phase 1: Milestone 1 — Local foundation

**Purpose**: Repository structure, Docker Compose, n8n, PostgreSQL, environment configuration,
secrets handling, logging, and health checks.

**Checkpoint**: `docker compose up -d` brings postgres, n8n, and renderer to healthy; services
restart automatically; nothing but n8n is published, and only on `127.0.0.1`.

- [X] T001 Create the repository layout from plan.md "Project Structure" with `.gitkeep` files and extend `.gitignore` in /.gitignore
  - Depends: none
  - Files: `db/{init,migrations,seeds}/`, `workflows/{main,stage,cap,int,ui,ops,templates,test}/`, `prompts/`, `renderer/{app,fonts,tests}/`, `fixtures/`, `scripts/`, `tests/{db,e2e,lint,smoke}/`, `docs/runbooks/`, `.gitignore`
  - Do: create directories; ignore `.env`, `backups/`, `work/`, `__pycache__/`, `.venv/`, `.pytest_cache/`; keep the existing `.DS_Store` rule.
  - Verify: `git status` shows only intended new paths; `git check-ignore .env backups/x` reports both ignored.
  - Done: layout matches plan.md; committed.

- [X] T002 [P] Write the environment template with every variable and placeholder values in /.env.example
  - Depends: T001
  - Files: `.env.example`
  - Do: variables for `N8N_ENCRYPTION_KEY`, Postgres superuser and two app roles (`n8n`, `ytauto`) with passwords, database names, `TZ`, `GENERIC_TIMEZONE`, n8n host/port bound to `127.0.0.1`, execution pruning (`EXECUTIONS_DATA_PRUNE=true`, 14-day max age), `N8N_DEFAULT_BINARY_DATA_MODE=filesystem`, `N8N_BLOCK_ENV_ACCESS_IN_NODE=true`, `NODES_EXCLUDE` listing the Execute Command and SSH nodes, `N8N_RESTRICT_FILE_ACCESS_TO=/work;/data/prompts;/data/fixtures`, concurrency limit 4, backup time and retention; each with a one-line comment. No provider keys (those live in n8n credentials, research R4/R6).
  - Verify: gitleaks finds nothing; every variable used by later compose files exists here (re-checked in T013).
  - Done: file committed; no real secret values.
  - Note: hardening flags (`N8N_BLOCK_ENV_ACCESS_IN_NODE`, `NODES_EXCLUDE`, `N8N_RESTRICT_FILE_ACCESS_TO`, binary data mode, pruning on) are fixed in `docker-compose.yml` instead of `.env`, so they cannot be weakened by configuration; `.env.example` keeps the tunable values (retention, concurrency, port). `scripts/init-env.sh` generates `.env` / `.env.test`.

- [X] T003 [P] Create the PostgreSQL first-start script that creates databases `n8n` and `ytauto` with separate least-privilege roles in db/init/01-create-databases.sh
  - Depends: T001
  - Files: `db/init/01-create-databases.sh`
  - Do: create roles from env vars; each role owns only its database; enable `pg_trgm` in `ytauto`; idempotent guards.
  - Verify: on a fresh volume, `psql` as the `ytauto` role cannot connect to `n8n` and vice versa.
  - Done: both databases exist after first start.

- [X] T004 Define the `postgres` service, networks (`backend` internal, `egress`), named volumes, and a shared logging anchor (json-file, 10 MB × 5) in docker-compose.yml
  - Depends: T001, T002, T003
  - Files: `docker-compose.yml`
  - Do: pinned `postgres:17.x` tag; `pgdata` volume; `db/init` mounted read-only; `pg_isready` health check; `restart: unless-stopped`; 1 GB memory limit; no published ports; `backend` network only.
  - Verify: `docker compose config` valid; `docker compose up -d postgres` becomes healthy; `docker port` shows nothing.
  - Done: postgres healthy with both databases.

- [X] T005 Add the one-shot `migrate` service (pinned dbmate image) and the first migration enabling extensions in docker-compose.yml and db/migrations/20261202000001_extensions.sql
  - Depends: T004
  - Files: `docker-compose.yml`, `db/migrations/20261202000001_extensions.sql`
  - Do: dbmate runs `up` against `ytauto` after postgres is healthy; migration enables `pg_trgm` (if not done in init) and records in `schema_migrations`; `migrate` on `backend` only.
  - Verify: `docker compose run --rm migrate` exits 0 twice in a row (idempotent); `schema_migrations` has one row.
  - Done: migration path works end to end.
  - Note: the service runs `dbmate migrate` (not `up`, which would also try to create the database; the role intentionally lacks CREATEDB).

- [X] T006 [P] Create the renderer service skeleton with a `/health` endpoint reporting FFmpeg version in renderer/Dockerfile, renderer/requirements.txt, renderer/app/main.py
  - Depends: T001
  - Files: `renderer/Dockerfile`, `renderer/requirements.txt`, `renderer/app/main.py`, `renderer/tests/test_health.py`
  - Do: `python:3.12-slim` base with Debian `ffmpeg` and an open-licence font package; FastAPI + uvicorn on port 8080; non-root user; `/work` as the only writable data path.
  - Verify: pytest `test_health.py` passes in the container; `/health` returns `status: ok` and an FFmpeg version string ([contracts/renderer-api.yaml](../../010-rendering-and-quality/contracts/renderer-api.yaml) `/health`).
  - Done: image builds on arm64 and amd64.

- [X] T007 Add the `renderer` service (backend network only, `work` volume, health check, 3 CPUs / 4 GB limits) in docker-compose.yml
  - Depends: T004, T006
  - Files: `docker-compose.yml`
  - Do: build from `./renderer`; `restart: unless-stopped`; logging anchor; no published ports; no `egress` network.
  - Verify: service healthy; `docker compose exec renderer python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)"` fails (no internet).
  - Done: renderer healthy and isolated.

- [X] T008 Add the `n8n` service (pinned tag, env from T002, `127.0.0.1:5678`, volumes `n8n_data`, `work`, `./prompts:ro`, `./fixtures:ro`, networks backend + egress) in docker-compose.yml
  - Depends: T004, T005
  - Files: `docker-compose.yml`
  - Do: `DB_TYPE=postgresdb` with the `n8n` database and role; depends on postgres healthy and migrate completed; `/healthz` health check; 2 GB limit; `restart: unless-stopped`; owner account created at first login (documented in T015).
  - Verify: `curl -s http://127.0.0.1:5678/healthz` ok; port not reachable on the LAN address; `docker compose restart n8n` returns to healthy with workflows intact.
  - Done: n8n healthy, login required.
  - Note: pinned to n8n `3.4.2` (the `stable` tag on 2026-12-02). n8n reports internal task-runner mode as deprecated; kept on purpose (external runners need another container).

- [X] T009 [P] Add secret scanning: gitleaks configuration and a pre-commit hook installer in .gitleaks.toml, .githooks/pre-commit, scripts/install-git-hooks.sh
  - Depends: T001
  - Files: `.gitleaks.toml`, `.githooks/pre-commit`, `scripts/install-git-hooks.sh`
  - Do: hook runs `gitleaks protect --staged`; allowlist only `.env.example` placeholders and fixtures; installer sets `core.hooksPath`.
  - Verify: staging a file with a fake key pattern blocks the commit; a clean commit passes.
  - Done: hook active after running the installer (constitution III).

- [X] T010 [P] Create workflow import/export scripts that keep stable workflow IDs and folder layout in scripts/import-workflows.sh and scripts/export-workflows.sh
  - Depends: T008
  - Files: `scripts/import-workflows.sh`, `scripts/export-workflows.sh`
  - Do: use the n8n CLI inside the container (`import:workflow --separate`, `export:workflow --separate`); map workflows to `workflows/<prefix>/` by name prefix; strip volatile fields (timestamps, execution data); never export credentials; `--project ytauto-test` option for the test stack; skip `workflows/test/` unless `--with-tests`.
  - Verify: export → import into an empty n8n → export again produces no diff.
  - Done: round-trip is lossless.

- [X] T011 [P] Implement the workflow linter enforcing constitution I/III rules in scripts/check_workflows.py with tests in tests/lint/test_check_workflows.py
  - Depends: T001
  - Files: `scripts/check_workflows.py`, `tests/lint/test_check_workflows.py`, `tests/lint/fixtures/*.json`
  - Do: fail when a workflow has > 40 nodes, an Execute Command or SSH node, a Code node > 100 lines or using `fetch`/`$http`/`require('http')`/`child_process`, no Error Workflow setting (except `int-`, `cap-`, `test-` called sub-workflows that propagate errors), no description, a name without an allowed prefix (`main-`, `stage-`, `cap-`, `int-`, `ui-`, `ops-`, `test-`), or secret-like strings.
  - Verify: one passing and one failing fixture per rule.
  - Done: linter exits non-zero on any violation; tests pass.

- [X] T012 Create the test-stack override (project `ytauto-test`, port 5679, separate volumes, test seeds forcing mock providers and mock Drive/YouTube modes) in docker-compose.test.yml
  - Depends: T007, T008
  - Files: `docker-compose.test.yml`, `db/seeds/test/01-mock-mode.sql` (applied by the test runner)
  - Do: separate volume names; `GENERIC_TIMEZONE` fixed for deterministic tests; no SMTP (notifications recorded as events only); `fixtures/` mounted.
  - Verify: production and test stacks run at the same time without sharing volumes or ports.
  - Done: test stack comes up healthy.

- [X] T013 Create the single test entry point running lint, gitleaks, pytest suites, and the test stack in scripts/run-tests.sh
  - Depends: T009, T011, T012
  - Files: `scripts/run-tests.sh`, `tests/requirements.txt`, `tests/conftest.py`
  - Do: steps in order with clear failure output; creates a Python venv; brings the test stack up and down; checks `.env.example` contains every variable referenced in compose files.
  - Verify: runs green on the current repository (lint has no workflows yet).
  - Done: one command runs every automated check.

- [X] T014 Add stack smoke tests for health, restart policy, published ports, and log rotation in tests/smoke/test_stack_health.py
  - Depends: T007, T008, T013
  - Files: `tests/smoke/test_stack_health.py`
  - Do: assert all long-running services healthy, `restart: unless-stopped`, logging anchor applied, only `127.0.0.1:5678` published; restart the stack and assert healthy within 10 minutes (SC-006).
  - Verify: test passes on the test stack.
  - Done: spec US1 scenarios 1–2 covered by automation.

- [X] T015 [P] Write the first installation and startup/shutdown runbooks in docs/runbooks/installation.md and docs/runbooks/startup-shutdown.md
  - Depends: T008
  - Files: `docs/runbooks/installation.md`, `docs/runbooks/startup-shutdown.md`
  - Do: Docker Desktop resources (≥ 4 CPUs / 8 GB, 6 / 10 recommended), `.env` creation, storing `N8N_ENCRYPTION_KEY` in a password manager, first start, n8n owner account, git hooks, preventing Mac sleep during the production window (FR-1508).
  - Verify: a fresh clone following only the guide reaches a healthy stack (manual check recorded in the runbook).
  - Done: runbooks reviewed.

---

## Phase 2: Milestone 2 — Channel and storage setup

**Purpose**: Database schema and seeds, shared integration workflows, Google Drive integration,
channel YouTube authorization, channel-specific folders, and onboarding.

**Checkpoint**: A channel can be onboarded with its own Drive tree and verified YouTube
authorization; all tables exist with constraints; core integrations have passing tests.

- [X] T016 Create all enum types in db/migrations/20261202000002_enums.sql
  - Depends: T005
  - Files: `db/migrations/20261202000002_enums.sql`
  - Do: the 13 enum types exactly as listed in data-model.md "Enum types" (`niche_status`, `channel_status`, `video_format`, `video_status`, `stage_name`, `stage_status`, `topic_status`, `visual_type`, `approval_subject`, `approval_decision`, `publication_status`, `cost_status`, `event_level`); shared `set_updated_at()` trigger function.
  - Verify: migration up and down on an empty database.
  - Done: types present.

- [X] T017 Create configuration tables in db/migrations/20261202000003_config.sql
  - Depends: T016
  - Files: `db/migrations/20261202000003_config.sql`
  - Do: tables per data-model.md: `settings.key`, `settings.value` (per-key CHECKs); `provider_configs.capability`, `provider_configs.route`, `provider_configs.channel_id` (FK added in T018), `provider_configs.provider`, `provider_configs.model`, `provider_configs.params`, `provider_configs.is_active` (partial unique active per capability/route/channel), `provider_configs.fallback_for`; `provider_pricing.provider`, `provider_pricing.model`, `provider_pricing.unit`, `provider_pricing.usd_per_unit`, `provider_pricing.effective_from`; `provider_quotas.provider`, `provider_quotas.bucket`, `provider_quotas.method`, `provider_quotas.unit_cost`, `provider_quotas.daily_limit`, `provider_quotas.reset_timezone`; `quota_usage.provider`, `quota_usage.bucket`, `quota_usage.usage_date`, `quota_usage.units_used`.
  - Verify: constraint tests in T023 (negative price, duplicate active config rejected).
  - Done: migration applies cleanly.

- [X] T018 Create discovery and channel tables, the reserved `_global` channel row, and the allocation trigger in db/migrations/20261202000004_channels.sql
  - Depends: T017
  - Files: `db/migrations/20261202000004_channels.sql`
  - Do: per data-model.md: `niches.name`, `niches.status`, `niches.scores` (five criteria CHECK), `niches.overall_score`, `niches.risk_flags`, `niches.content_pillars` (3–7 items), `niches.example_topics` (≥ 3), `niches.discovery_run_key`, `niches.approved_at`; `niche_evidence.niche_id`, `niche_evidence.url`, `niche_evidence.title`, `niche_evidence.summary`, `niche_evidence.source_type`, `niche_evidence.metrics`, `niche_evidence.retrieved_at`; `channels.slug`, `channels.display_name`, `channels.status`, `channels.niche_id`, `channels.youtube_channel_id`, `channels.adapter_workflow_id`, `channels.credential_ref`, `channels.language`, `channels.voice`, `channels.branding`, `channels.made_for_kids`, `channels.allowed_formats`, `channels.allocation_weight`, `channels.daily_budget_usd` (sum trigger vs `settings` daily cap, FR-1406), `channels.drive_root_folder_id`, `channels.last_auth_check_at`, `channels.last_auth_ok`; `drive_folders.channel_id`, `drive_folders.path`, `drive_folders.drive_folder_id`, `drive_folders.parent_id`; add FK `provider_configs.channel_id`. Insert `_global` with `status = system`.
  - Verify: T023 tests: active channel without niche, YouTube ID, or adapter rejected; allocation sum over cap rejected; `_global` cannot become active.
  - Done: migration applies; `_global` present.

- [X] T019 Create production tables with the production key, transition trigger, and concurrency index in db/migrations/20261202000005_production.sql
  - Depends: T018
  - Files: `db/migrations/20261202000005_production.sql`
  - Do: per data-model.md: `daily_plans.plan_date`, `daily_plans.status`, `daily_plans.total_slots`, `daily_plans.mix`, `daily_plans.allocations`, `daily_plans.notes`; `topics.channel_id`, `topics.pillar_key`, `topics.title`, `topics.summary`, `topics.normalized_text` (GIN trigram index), `topics.status`, `topics.selection_score`, `topics.rejection_reason`; `videos.channel_id`, `videos.production_date`, `videos.slot_number`, `videos.sequence_no`, `videos.format`, `videos.topic_id`, `videos.status` (transition trigger per the state diagram), `videos.current_stage`, `videos.next_attempt_at`, `videos.lease_owner`, `videos.lease_expires_at`, `videos.drive_folder_id`, `videos.work_dir`, `videos.title`, `videos.skip_reason`, `videos.failure_reason`, `videos.estimated_cost_usd`, `videos.spent_usd`; `scenes.video_id`, `scenes.scene_no`, `scenes.narration`, `scenes.planned_duration_ms`, `scenes.audio_duration_ms`, `scenes.visual_type`, `scenes.visual_prompt`, `scenes.motion`, `scenes.onscreen_text`, `scenes.shot`; `stage_runs.video_id`, `stage_runs.stage`, `stage_runs.attempt`, `stage_runs.status`, `stage_runs.n8n_execution_id`, `stage_runs.external_job_id`, `stage_runs.poll_after`, `stage_runs.started_at`, `stage_runs.finished_at`, `stage_runs.error_code`, `stage_runs.error_message`, `stage_runs.retryable`, `stage_runs.outputs`, `stage_runs.feedback` (partial unique on pending/running/waiting per video and stage).
  - Verify: T023 tests: duplicate production key rejected; illegal status transition rejected and every transition in the state diagram accepted (including `approved → ready_for_review`, `budget_blocked → abandoned`, `failed → publishing`); second open (`pending`/`running`/`waiting`) stage run for the same stage rejected.
  - Done: migration applies.

- [X] T020 Create assets, approvals, publications, and events with channel-consistency and approval-void triggers in db/migrations/20261202000006_control.sql
  - Depends: T019
  - Files: `db/migrations/20261202000006_control.sql`
  - Do: per data-model.md: `assets.video_id`, `assets.channel_id` (must equal the video's channel), `assets.scene_id`, `assets.asset_type`, `assets.relative_path`, `assets.drive_file_id`, `assets.sha256`, `assets.bytes`, `assets.mime_type`, `assets.duration_ms`, `assets.width`, `assets.height`, `assets.provider`, `assets.model`, `assets.prompt_version`, `assets.version`, `assets.stored_at`; `approvals.subject_type`, `approvals.niche_id`, `approvals.video_id`, `approvals.channel_id`, `approvals.decision`, `approvals.publish_at`, `approvals.contains_synthetic_media`, `approvals.reviewer`, `approvals.reason`, `approvals.video_sha256`, `approvals.metadata_sha256`, `approvals.is_void`, `approvals.decided_at`; `publications.video_id`, `publications.channel_id`, `publications.status`, `publications.upload_intent_at`, `publications.youtube_video_id`, `publications.youtube_url`, `publications.privacy`, `publications.publish_at`, `publications.processed_at`, `publications.published_at`, `publications.captions_uploaded`, `publications.thumbnail_applied`, `publications.last_error`, `publications.attempts`; `events.occurred_at`, `events.level`, `events.type`, `events.channel_id`, `events.video_id`, `events.stage`, `events.n8n_execution_id`, `events.message`, `events.data`, `events.notified_at`. Trigger: replacing a `final_video` or `metadata` asset sets `approvals.is_void = true` and returns an approved video to `ready_for_review`. Channel activation trigger (here because it reads `approvals`): `channels.status = active` only when the niche is `approved` and a non-void `channel_link` approval with decision `approve` exists for that niche and channel (FR-1201).
  - Verify: T023 tests: cross-channel asset rejected; activating a channel without an approved niche or channel-link approval rejected; approval without required fields rejected; second non-void approval rejected; asset replacement voids approval.
  - Done: migration applies.

- [X] T021 Create budget tables and functions `budget_reserve`, `budget_settle`, `budget_release`, `budget_status` in db/migrations/20261202000007_budget.sql
  - Depends: T020
  - Files: `db/migrations/20261202000007_budget.sql`
  - Do: per data-model.md: `budget_days.budget_date`, `budget_days.daily_cap_usd`, `budget_days.reserved_usd`, `budget_days.spent_usd`; `cost_entries.budget_date`, `cost_entries.channel_id`, `cost_entries.video_id`, `cost_entries.stage_run_id`, `cost_entries.capability`, `cost_entries.provider`, `cost_entries.model`, `cost_entries.attempt`, `cost_entries.units_estimated`, `cost_entries.units_actual`, `cost_entries.estimated_usd`, `cost_entries.actual_usd`, `cost_entries.is_estimated_actual`, `cost_entries.status`, `cost_entries.settled_at`. Functions per data-model.md "Budget functions"; budget date from `settings.timezone`; caps read from current `settings` on every call (mid-day changes apply to later steps) and the day row's `daily_cap_usd` refreshed for reporting; raise `pricing_missing` when any unit lacks a price (fail closed); lock the day row `FOR UPDATE`; maintain `videos.spent_usd`.
  - Verify: basic pytest in `tests/db/test_budget_functions.py`: reserve → settle moves amounts; over-cap reserve raises; two open reservations on one video count together toward its cap; missing price raises (full matrix in T096).
  - Done: functions callable by the `ytauto` role.

- [X] T022 Seed default settings, provider configurations, quota placeholders, and zero-cost mock pricing in db/migrations/20261202000008_seed_defaults.sql
  - Depends: T021
  - Files: `db/migrations/20261202000008_seed_defaults.sql`
  - Do: insert data-model.md seeded `settings` keys with defaults (caps $5 Short / $10 long-form / $30 day, mix 2+1, etc.), `timezone` left null (planning refuses until set); `provider_configs` for anthropic (`claude-opus-5-5`, effort per route per research R6), fal, elevenlabs, and `mock`; `provider_quotas` rows for YouTube methods with `daily_limit`/`unit_cost` marked "confirm at setup"; `provider_pricing` rows only for `mock` at 0 — no invented real prices; `ON CONFLICT DO NOTHING`.
  - Verify: re-running is a no-op; a reserve for a non-mock provider fails with `pricing_missing` until the Operator adds prices.
  - Done: defaults present.
  - Implemented (Milestone 2): also seeds `operator_name` and `notify_email` (null until the Operator sets them) and `provider_quotas.confirmed = false`.

- [X] T023 Add database migration and constraint tests for every table in tests/db/test_migrations.py and tests/db/test_constraints.py
  - Depends: T022, T013
  - Files: `tests/db/conftest.py`, `tests/db/test_migrations.py`, `tests/db/test_constraints.py`
  - Do: apply all migrations to an empty database; one test per rule listed in data-model.md "Validation rules from the spec" and the T017–T020 Verify lines.
  - Verify: tests fail on a deliberately broken constraint (spot check) and pass otherwise.
  - Done: included in `scripts/run-tests.sh` (constitution IX).
  - Implemented (Milestone 2): plus `tests/db/test_drive_paths.py` for migration `20261202000009_drive_paths.sql` (Drive path functions used by T029/T030).

- [X] T024 [P] Build the structured event logger workflow in workflows/int/int-event-log.json
  - Depends: T020, T010
  - Files: `workflows/int/int-event-log.json`
  - Do: input `{level, type, channel_id (default _global), video_id, stage, message, data}`; adds `n8n_execution_id`; inserts into `events`; returns the event ID.
  - Verify: `workflows/test/test-int-event-log.json` writes one row with all fields; invalid level returns a normalized error.
  - Done: other workflows can log events (FR-1607).
  - Implemented (Milestone 2): tested through the test-stack harness (`workflows/test/test-harness.json` + `tests/e2e/test_core_workflows.py`) instead of a per-workflow `test-int-event-log.json`.

- [X] T025 [P] Build the outbound notification workflow (SMTP email; test stack records only) in workflows/int/int-notify.json
  - Depends: T024
  - Files: `workflows/int/int-notify.json`, `workflows/test/test-int-notify.json`
  - Do: input `{subject, body_text, body_html, channel_id, video_id, kind}`; SMTP credential named `notify-smtp` (created by the Operator); in mock mode records an event instead of sending; records `notified_at`; normalized error on failure.
  - Verify: test-stack test asserts the `notification_sent` event; failure path (missing credential) returns `retryable: false`.
  - Done: notifications available for review requests and failures.
  - Implemented (Milestone 2): tested via the harness. The failure path uses the test stack's SMTP placeholder (`smtp.invalid`) → `notify_failed`, `retryable: false`; a *missing* credential cannot be tested because n8n refuses to publish a workflow whose credential does not exist (`scripts/setup-credentials.sh` creates placeholders). Live SMTP delivery not verified.

- [X] T026 Build the Error Workflow that records failures, marks the open stage run failed (retryable), releases the video lease, and notifies in workflows/ops/ops-error-handler.json
  - Depends: T024, T025
  - Files: `workflows/ops/ops-error-handler.json`, `workflows/test/test-ops-error-handler.json`
  - Do: Error Trigger; resolves video and stage from the failed execution's input; updates `stage_runs` and `videos.lease_*`; logs `stage_failed`; calls `int-notify` (dedupe added in T099).
  - Verify: test forces an error in a dummy stage; asserts event, stage run `failed`, lease cleared.
  - Done: set as Error Workflow for every `main-`, `stage-`, `ops-`, `ui-` workflow from here on (FR-1603).
  - Implemented (Milestone 2): tested with `workflows/test/test-failing-stage.json` via webhook (no `test-ops-error-handler.json`).

- [X] T027 [P] Create stage and integration workflow templates implementing the contract envelope and normalized error object in workflows/templates/stage.template.json and workflows/templates/int.template.json
  - Depends: T026
  - Files: `workflows/templates/stage.template.json`, `workflows/templates/int.template.json`, `docs/workflow-conventions.md`
  - Do: Execute Workflow Trigger; input validation against [contracts/stage-workflow.schema.json](../../000-platform-foundation/contracts/stage-workflow.schema.json); try/catch pattern producing `{retryable, code, message, provider, http_status}`; Error Workflow preset; naming and description conventions documented.
  - Verify: linter passes both templates; a copy with an invalid input returns `invalid_input`.
  - Done: templates used by every later stage and integration.
  - Implemented (Milestone 2): the copy test uses `workflows/test/test-stage-template-copy.json`; conventions in `docs/workflow-conventions.md`.

- [X] T028 [P] Build the prompt loader and document prompt conventions in workflows/int/int-prompt.json and prompts/README.md
  - Depends: T010
  - Files: `workflows/int/int-prompt.json`, `prompts/README.md`, `workflows/test/test-int-prompt.json`
  - Do: reads `/data/prompts/<area>/<name>.v<N>.md` using the active version from `settings.prompt_versions`; fills `{{variables}}`; fails on missing variables; returns `{text, prompt_version}` (FR-506).
  - Verify: tests for a valid fill and a missing-variable failure.
  - Done: prompt versions traceable.
  - Implemented (Milestone 2): test-only prompt `prompts/test/greeting.v1.md`; tests in `tests/e2e/test_core_workflows.py`.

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

- [X] T032 [US7] Create the per-channel YouTube adapter template (operations `api_request`, `upload_video`; channel-ID check first) and a mock adapter in workflows/templates/int-youtube-adapter.template.json and workflows/int/int-youtube-adapter--mock.json
  - Depends: T027
  - Files: `workflows/templates/int-youtube-adapter.template.json`, `workflows/int/int-youtube-adapter--mock.json`
  - Do: every call first runs `channels.list?mine=true` and aborts with `channel_mismatch` when the ID differs from the expected `youtube_channel_id` passed in; scopes `youtube.upload` + `youtube.force-ssl`; no other logic (research R3). Mock adapter returns a configurable channel ID and fake video IDs.
  - Verify: covered by T037 and T093.
  - Done: template ready for onboarding.
  - Implemented (Milestone 2): adapter also has `channel_check`. The per-channel copy and its credential (scopes `youtube.upload` + `youtube.force-ssl`) are created by `scripts/new-channel-adapter.sh` instead of manual duplication. Live YouTube not verified.

- [X] T033 [US6] Build the YouTube router with quota accounting and error normalization in workflows/int/int-youtube.json
  - Depends: T032, T017
  - Files: `workflows/int/int-youtube.json`
  - Do: look up `channels.adapter_workflow_id` and `youtube_channel_id`; check and increment `quota_usage` against `provider_quotas` in one transaction (defer with `quota_exhausted`, retryable after reset, FR-1306); call the adapter by ID; map HTTP errors (401/403 auth → not retryable, 5xx/429 → retryable).
  - Verify: test-stack test with the mock adapter: quota exhausted path; mismatch path.
  - Done: all YouTube calls go through this workflow.
  - Implemented (Milestone 2): tested in `tests/e2e/test_channels.py` (mock adapter): quota exhausted, mismatch, unknown method, unknown adapter. Live YouTube not verified.

- [X] T034 [US6] Build the authorization health check that verifies every channel adapter and the Drive credential and sets eligibility in workflows/ops/ops-auth-health.json
  - Depends: T033, T030
  - Files: `workflows/ops/ops-auth-health.json`
  - Do: for each non-system channel call the adapter channel check; update `channels.last_auth_check_at`, `channels.last_auth_ok`, status `auth_failed` on failure; Drive check lists the root folder; notify with re-authorization steps on failure (FR-207); callable for one channel (onboarding "verify").
  - Verify: test: mock adapter returning a wrong ID → channel `auth_failed` + notification event.
  - Done: eligibility reflects real authorization.
  - Implemented (Milestone 2): tested in `tests/e2e/test_channels.py`: wrong ID → `auth_failed` + notification; activation needs the approved link and a working Drive check.

- [X] T035 [US7] Build the channel onboarding form that registers a channel, uploads brand assets, and creates the channel Drive tree in workflows/ui/ui-channel-onboarding.json
  - Depends: T034, T030
  - Files: `workflows/ui/ui-channel-onboarding.json`
  - Do: n8n Form (Basic Auth credential `review-basic-auth`) with fields from [contracts/review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md) "Forms"; only approved niches selectable; creates `Channels/<Name>/{Brand,Content-Calendar,Daily-Production}`; stores logo/font in `Brand/` via `int-drive-file`; submitting records a pending niche-to-channel link for review; the channel stays `onboarding` until that link is approved on the review page and "verify" runs `ops-auth-health` successfully, then `active` (FR-203–206, FR-1201).
  - Verify: covered by T037.
  - Done: a channel can be onboarded without SQL.
  - Implemented (Milestone 2): a JSON Execute Workflow entry point shares the registration path with the form; a second form `/form/channel-verify` runs `ops-auth-health`. The form's second page (approved-niche dropdown) is not submitted by automated tests; the query behind it and the JSON path are.

- [X] T036 [P] [US7] Write the channel onboarding runbook (Google Cloud project, OAuth app "In production" unverified, per-channel credential, adapter duplication, verify, re-authorization) in docs/runbooks/channel-onboarding.md
  - Depends: T035
  - Files: `docs/runbooks/channel-onboarding.md`
  - Do: steps per plan.md section 5 and clarification Q5; warns that files added to Drive by hand are invisible (`drive.file`); confirm YouTube quota numbers in the Cloud Console and update `provider_quotas`; never states real IDs or secrets.
  - Verify: a reviewer can follow it end to end on a test channel (done during T109).
  - Done: FR-206 satisfied.
  - Implemented (Milestone 2): written; the live end-to-end check is pending (T109), recorded in the runbook's table.

- [X] T037 [US7] Add onboarding tests (mock adapter) in workflows/test/test-ui-channel-onboarding.json and tests/e2e/test_onboarding.py
  - Depends: T035, T013
  - Files: `workflows/test/test-ui-channel-onboarding.json`, `tests/e2e/test_onboarding.py`
  - Do: onboard → approve the channel link → verify → `active` with three Drive folders recorded; verify without the link approval → stays `onboarding`; wrong channel ID → stays ineligible; unapproved niche not selectable.
  - Verify: passes in the test stack.
  - Done: US7 channel acceptance scenario 3 automated.
  - Implemented (Milestone 2): tests in `tests/e2e/test_channels.py` (JSON entry point, form GET with/without Basic Auth) instead of `test_onboarding.py` + `test-ui-channel-onboarding.json`.

---

## Phase 2W: Web application — W1 foundation, W2 integration, W3 pages without new back end (architecture update 2026-12-02)

**Purpose**: Add the Next.js + TypeScript web application to the existing stack as one Compose
service with sign-in, a read-only database role, an authenticated server-side path to n8n, the
workflow status read models, and the pages whose data already exists (spec F17, US8; plan section
14 "Delivery milestones"; [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md)). No completed workflow or
table changes. Web milestones are named W1–W4 so they do not collide with pipeline milestones
M1–M7; W3 pages that need a webhook still to be built, and the W4 tests, sit in M3, M6, and M7
(see "Web milestone map" under Dependencies).

**Gate**: T111 (constitution amendment) is complete; every other web task depends on it.

**Checkpoint**: `docker compose up` brings `web` to healthy on `127.0.0.1:3000`; every page and API
refuses requests without a session; the overview and the history of a fixture video match the
database; no secret value appears in browser-delivered files.

### W1: Next.js foundation

- [X] T111 Amend the constitution for the web application with `/speckit-constitution` in .specify/memory/constitution.md
  - Depends: none (decision approved in PROJECT_REQUIREMENTS.md "Next.js Web Application")
  - Files: `.specify/memory/constitution.md`, plan.md "Constitution Check"
  - Do: MINOR bump (1.0.0 → 1.1.0): principle X lists the `web` service and allows its port bound to `127.0.0.1` besides n8n's; Scope records the approved web application (overview, review, channel and provider management, history) while keeping admin dashboards beyond it, RBAC, and extra services out of scope; add the rule that the web application reads through a read-only role and changes data only through n8n `ui-` webhooks; no NON-NEGOTIABLE principle weakened.
  - Verify: `/speckit-analyze` reports no constitution conflict for plan section 14; plan.md rows X and Scope set to Pass.
  - Done: web tasks unblocked.
  - Implemented (2026-12-02): constitution amended to v1.1.0 (principle X, Scope, new principle XII; III and V made stricter); plan.md Constitution Check re-run against v1.1.0 with rows X, Scope, and XII at Pass. A full `/speckit-analyze` run has not been made since the amendment.

- [X] T112 [P] Scaffold the Next.js + TypeScript application and its container image in web/package.json, web/tsconfig.json, web/next.config.ts, web/Dockerfile, web/.dockerignore, web/src/app/layout.tsx (minimal root layout; navigation is T127), web/src/app/api/health/route.ts
  - Depends: T111
  - Files: as named, `web/package-lock.json`, `web/eslint.config.mjs`, `web/vitest.config.ts`
  - Do: exact pinned versions (Next.js current major, React, TypeScript strict, `zod`, `pg`, `iron-session`, `server-only`; Vitest, ESLint) with a committed lockfile; `output: "standalone"`, `poweredByHeader: false`, security headers from [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md); multi-stage Dockerfile on a pinned Node LTS Alpine tag (`deps` → `test` target running lint, typecheck, unit tests → `build` → runtime as a non-root user); `NEXT_TELEMETRY_DISABLED=1`; `/api/health` returns `{"ok": true}` without auth or data; `.gitignore` covers `web/node_modules/` and `web/.next/`.
  - Verify: `docker build --target test web` passes; runtime image runs as non-root; `/api/health` answers 200.
  - Done: an empty, buildable web application.
  - Implemented (2026-12-03): next 16.5.0, react 19.3.1, TypeScript 6.0.3 (strict), zod 4.6.7, pg 8.23.1, iron-session 9.1.1, Vitest 5.1.2, ESLint 9.39.5; base image `node:24.23.0-alpine3.24`; runtime runs as uid 1000 (`node`). Deviations: Vitest config is `web/vitest.config.mts`; the Content-Security-Policy is set per request with a script nonce in `web/src/proxy.ts` instead of `next.config.ts`, because App Router pages carry inline bootstrap scripts that a static `script-src 'self'` would block (checked in a browser: hydration works, no CSP violations). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T113 [P] Create the read-only database role `ytauto_web` in db/init/02-create-web-role.sh and scripts/setup-web-role.sh with tests in tests/db/test_web_role.py
  - Depends: T111
  - Files: as named, `docker-compose.yml` (pass `WEB_DB_USER` / `WEB_DB_PASSWORD` to `postgres`), `.env.example`
  - Do: per data-model.md "Database roles and access": LOGIN role with `WEB_DB_PASSWORD`; `CONNECT` on `ytauto` only (none on `n8n`); `USAGE` on schema `public`; `SELECT` on all tables; `ALTER DEFAULT PRIVILEGES FOR ROLE ytauto GRANT SELECT ON TABLES`; idempotent; `scripts/setup-web-role.sh` applies the same SQL to an existing volume through `docker compose exec postgres` (needed for current installations and after a restore).
  - Verify: as `ytauto_web`, SELECT works on every table; INSERT, UPDATE, DELETE, TRUNCATE, and CREATE are refused; `budget_reserve()` fails; connecting to `n8n` fails; no application function is `SECURITY DEFINER`; a table created by a later migration is readable; running the script twice changes nothing.
  - Done: the web application cannot write production state (FR-1703).
  - Implemented (2026-12-03): the role also has `default_transaction_read_only = on` and NOSUPERUSER / NOCREATEDB / NOCREATEROLE / NOREPLICATION / NOBYPASSRLS; `scripts/setup-web-role.sh` passes the password on stdin, never on a command line. `tests/db/test_web_role.py` covers every Verify item. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T114 [P] Add the `web_base_url` setting in db/migrations/20261202000010_web_settings.sql with tests in tests/db/test_constraints.py
  - Depends: T111
  - Files: as named
  - Do: per data-model.md `settings.web_base_url`: seed `"http://localhost:3000"` (`ON CONFLICT DO NOTHING`); `CREATE OR REPLACE FUNCTION settings_value_valid` adding the branch (string, `^https?://[^/\s]+(:[0-9]+)?$`); `migrate:down` restores the previous function and removes the row.
  - Verify: valid and invalid values; migration up/down/up on the test stack.
  - Done: notifications can link to the web review page (T086, T100).
  - Implemented (2026-12-03): the up/down/up check is the existing `tests/db/test_migrations.py::test_all_migrations_up_down_up_on_empty_database`; the down section restores the previous `settings_value_valid` byte for byte. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T115 Add web secrets and the n8n Header Auth credential in .env.example, scripts/init-env.sh, scripts/setup-credentials.sh, scripts/set-web-password.sh with tests in tests/lint/test_env_example.py
  - Depends: T112, T113
  - Files: as named, `docs/workflow-conventions.md` (credential table)
  - Do: `init-env.sh` generates `WEB_DB_PASSWORD`, `WEB_N8N_API_KEY` (32 random bytes, hex), `WEB_SESSION_SECRET` (≥ 32 bytes) for new and existing `.env` files without overwriting set values; `.env.example` lists them plus `WEB_DB_USER`, `WEB_OPERATOR_PASSWORD_HASH`, `N8N_EDITOR_URL` with placeholders; `setup-credentials.sh` writes Header Auth credential `web-api-auth` (`WebApiAuthCred01`, header `X-Ytauto-Key`) from `.env` on every run (like `ytauto-db`); `set-web-password.sh` reads the password twice without echo, hashes it with scrypt inside the web image, and writes only the hash to `.env`.
  - Verify: env example test covers the new variables; credential exists after setup and its value is never printed; `.env` contains no plain password; gitleaks passes.
  - Done: every web secret lives only in `.env` and the n8n credential store (constitution III).
  - Implemented (2026-12-03): scrypt (Node `crypto`, N=2^17, r=8, p=1) instead of argon2, so no native module; the hash format has no `$` so Compose does not interpolate it. Deviations: the env tests are in `tests/lint/test_compose_config.py` (no separate `test_env_example.py`); `N8N_EDITOR_URL` is derived in Compose from `N8N_HOST_PORT` instead of being listed in `.env.example`; `init-env.sh` adds missing keys to an existing `.env` and prints names only. gitleaks passes (run-tests step 2). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T116 Add the `web` service to Compose and the test stack with smoke tests in docker-compose.yml, docker-compose.test.yml, tests/smoke/test_stack_health.py, tests/lint/test_compose.py, scripts/run-tests.sh
  - Depends: T112, T113, T115
  - Files: as named
  - Do: per plan section 12 `web` row: build `./web`, `127.0.0.1:3000:3000`, networks `backend` + `egress`, `work:/work:ro`, environment from [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md) (`DATABASE_URL` with `ytauto_web`, `N8N_INTERNAL_URL=http://n8n:5678`, secrets from `.env`), health check on `/api/health`, `restart: unless-stopped`, shared logging anchor, 512 MB limit, `depends_on` postgres healthy, migrate completed, n8n healthy; test override publishes `127.0.0.1:3001` and sets `N8N_EDITOR_URL`; `run-tests.sh` runs `docker build --target test web` and creates the web role in the test stack.
  - Verify: smoke test asserts the only published ports are n8n and web, both on `127.0.0.1`; `web` healthy; restart policy, log rotation, memory limit present; `/work` is read-only in `web`.
  - Done: the web application runs with the stack.
  - Implemented (2026-12-03): the test override also sets `TZ=UTC` and `WEB_ENABLE_TEST_ROUTES=1` (enables `/api/test/echo`, 404 otherwise); smoke tests also assert that `web` holds neither the database owner password nor the n8n encryption key. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T127 [US8] Build the base layout and navigation in web/src/app/layout.tsx, web/src/components/nav.tsx, web/src/app/error.tsx, web/src/app/not-found.tsx, web/src/app/globals.css
  - Depends: T112
  - Files: as named
  - Do: shell used by every page: navigation to Overview, Review, Channels, Niches, Topics, Videos, Monitor, Settings (items for pages not built yet are hidden behind one list in `nav.tsx`, not linked to 404s); a "Sign out" control wired in T117; error and not-found pages that show no stack traces or SQL; plain CSS bundled with the app, no external fonts, scripts, or CDNs (CSP `default-src 'self'`); keyboard-usable navigation with visible focus and landmark roles.
  - Verify: Vitest render test of the navigation; the built page loads with no CSP violations in the response headers check; a thrown error in a page shows the generic error page only.
  - Done: every later page plugs into one layout.
  - Implemented (2026-12-03): the nav list in `nav.tsx` marks Review, Channels, Niches, and Settings as not built yet, so they are hidden. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

### W2: Application integration

- [X] T117 [US8] Implement Operator sign-in, sessions, and request protection in web/src/server/auth.ts, web/src/proxy.ts, web/src/app/login/page.tsx, web/src/app/api/login/route.ts, web/src/app/api/logout/route.ts with tests in web/tests/auth.test.ts and tests/web/test_auth.py
  - Depends: T116, T127
  - Files: as named
  - Do: per plan section 14 "Authentication and authorization": scrypt check against `WEB_OPERATOR_PASSWORD_HASH`; sealed HttpOnly `SameSite=Strict` cookie, 12-hour sliding lifetime; proxy redirects pages and answers `401` for `/api/*` without a session (except `/login`, `/api/login`, `/api/health`); `Origin` check on every POST; 5 failed sign-ins per 15 minutes per client → `429`; failures logged without the password (FR-1701, FR-1710).
  - Verify: unauthenticated page → redirect, unauthenticated API → 401, wrong password → 401, sixth failure → 429, foreign `Origin` → 403, cookie flags present, logout clears the session, no GET route changes state (AC-1701).
  - Done: nothing is reachable without signing in.
  - Implemented (2026-12-03): the sign-in throttle is global, not per client (every request reaches the container through Docker's port forward, so all clients share one address), and in memory; sign-out revokes every session issued before it (in memory, so a restart ends that revocation, while the 12-hour lifetime still applies); a POST without an `Origin` header is refused too (403). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T118 [US8] Build the server-side data layer and the n8n client with the decision, action, and settings routes in web/src/server/db.ts, web/src/server/n8n.ts, web/src/app/api/decisions/route.ts, web/src/app/api/actions/route.ts, web/src/app/api/settings/route.ts
  - Depends: T117
  - Files: as named, `workflows/test/test-ui-echo.json` (test stack only: Header Auth webhook that echoes the body), `tests/web/test_api.py`
  - Do: every module imports `server-only`; pool as `ytauto_web` with read-only transactions and a 5-second statement timeout; n8n client posts JSON to `N8N_INTERNAL_URL/webhook/ui/<name>` with `X-Ytauto-Key`, 15-second timeout, and maps results to `{ok, code, message}` per [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md) (n8n down → `503 orchestrator_unavailable`; n8n 403 → `500 orchestrator_auth_failed`); `zod` schemas mirror [contracts/review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md) and reject bad bodies before any call (FR-1703, FR-1706).
  - Verify: unit tests for schemas and error mapping; against the test stack: request reaches `test-ui-echo` with the header; wrong key → mapped error; n8n stopped → 503; none of the `.env` secret values occurs in `web/.next/static` or any HTML response (AC-1703).
  - Done: one tested write path and one database access path (read models are T128).
  - Implemented (2026-12-03): extra error mappings beyond the contract: n8n 404 → `503 workflow_not_active`, 5xx or a non-JSON body → `502 orchestrator_error` (contracts/web-app.md updated); test route `/api/test/echo` only with `WEB_ENABLE_TEST_ROUTES=1`. The real `ui-` workflows do not exist yet, so decision, action, and settings calls currently end in `workflow_not_active`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T128 [US8] Build the workflow status and production history read models in web/src/server/queries/status.ts and web/src/server/queries/history.ts
  - Depends: T118
  - Files: as named, `web/tests/status.test.ts`, `tests/web/test_status.py`
  - Do: `server-only` typed functions reusing existing records only (FR-1704): `statusSummary(date, channelId?)` from `videos` and `daily_plans`; `videoHistory(videoId)` returning the video, `stage_runs` by stage and attempt (`status`, `started_at`, `finished_at`, `error_code`, message, cost from `cost_entries.stage_run_id`), `events`, `approvals` (with `is_void`), `publications`; `activeWork()` with running stage runs and videos holding `lease_owner` / `lease_expires_at`; `executionLink(stage, n8nExecutionId)` from `settings.stage_workflows` and `N8N_EDITOR_URL` (null without an execution ID); all SQL parameterized, optional channel filter applied in SQL; pages using them render dynamically with no caching so a status change shows on the next request; no call to the n8n REST API (FR-1607, FR-1709).
  - Verify: results equal direct SQL on fixture rows; a status change made through n8n (test harness) appears in the next call; a channel filter returns no row of another channel; link format; the queries run as `ytauto_web`.
  - Done: one source of workflow status for every page.
  - Implemented (2026-12-03): the n8n check logs an event through `int-event-log` run by the test harness and finds it on the next page request (`tests/web/test_status.py`). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T125 [P] [US8] Write the web application runbook and update installation in docs/runbooks/web-app.md and docs/runbooks/installation.md, docs/runbooks/channel-onboarding.md
  - Depends: T116, T117
  - Files: as named
  - Do: setting the Operator password, address, sign-in, what each page shows, troubleshooting (n8n unavailable, role missing after restore: `scripts/setup-web-role.sh`), and that provider keys are entered only in n8n; installation adds the web steps and the expected `web` row in `docker compose ps`; `docs/runbooks/channel-onboarding.md` points its "review page" and "verify" steps to the web application (keeping the n8n forms as the fallback).
  - Verify: steps followed on the test stack reach a signed-in overview.
  - Done: FR-1508 covers the web application.
  - Implemented (2026-12-03): the steps are exercised by `scripts/run-tests.sh` on the test stack (`init-env.sh --test`, `set-web-password.sh --test`, `setup-web-role.sh --test`, `setup-credentials.sh --test`), and `tests/web` signs in and reaches the overview. Not yet done: a person following the runbook on the production installation. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

### W3: UI functionality (pages on existing data)

- [X] T119 [P] [US8] Build the production overview page in web/src/app/page.tsx and web/src/server/queries/overview.ts
  - Depends: T118, T127, T128
  - Files: as named, `tests/web/test_pages.py`
  - Do: today's plan and videos by status (from T128), `budget_status()` spend vs caps and per-channel spend (budget visibility), counts awaiting review and needing attention (failed, quality_failed, budget_blocked), latest events, "Run niche discovery" button (`POST /api/actions`; works once T047 exists) (FR-1702).
  - Verify: with seeded fixture rows the numbers equal direct SQL counts.
  - Done: the Operator sees the day at a glance.
  - Implemented (2026-12-03): shows a notice instead of figures while `settings.timezone` is unset; the Run niche discovery button answers `workflow_not_active` until T047. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T120 [P] [US8] Build workflow monitoring and production history pages in web/src/app/videos/page.tsx, web/src/app/videos/[id]/page.tsx, web/src/app/monitor/page.tsx
  - Depends: T118, T127, T128
  - Files: as named, `tests/web/test_history.py`
  - Do: render the T128 read models: video list with filters (channel, date, status, format); video page with status, stage timeline (attempt, status, times, error code and message, cost), events, cost entries, approvals (void ones marked), publication; n8n execution links; monitor page with running stage runs, held leases with expiry, and recent failures; retry and abandon buttons for failed, quality-failed, and budget-blocked videos (`POST /api/actions`; working once T098 exists) (FR-1607, FR-1709).
  - Verify: for a fixture video, every row shown matches its `stage_runs`, `events`, `cost_entries`, and `publications` rows (AC-1704); buttons appear only for the listed statuses.
  - Done: every video's history and the current work are visible without SQL.
  - Implemented (2026-12-03): Retry and Abandon answer `workflow_not_active` until T098 exists. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T122 [P] [US8] Build the asset preview route in web/src/app/api/assets/[id]/file/route.ts with tests in web/tests/assets.test.ts and tests/web/test_assets.py
  - Depends: T118
  - Files: as named
  - Do: per [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md): asset must exist; path from `video_work_dir()` and `relative_path`, resolved with symlinks and kept under `/work`; MIME allow-list; HTTP Range; `Cache-Control: private, no-store`; missing file → 404 so the page shows the Drive link (FR-1711).
  - Verify: unauthenticated → 401; symlink or path escaping `/work` → refused; disallowed type → refused; Range request → 206 with correct bytes; missing file → 404.
  - Done: previews play locally and safely.
  - Implemented (2026-12-03): extra codes `415 type_not_allowed`, `403 path_not_allowed`, `404 file_missing`, `416` for an unsatisfiable range (contracts/web-app.md updated). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

- [X] T123 [US8] Build topic and content views (research sources, script, storyboard scenes, captions, metadata; read only) in web/src/app/topics/page.tsx and web/src/app/videos/[id]/content/page.tsx
  - Depends: T120, T122, T127
  - Files: as named, `web/src/server/queries/content.ts`
  - Do: topics per channel with status, similarity, and rejection reasons; content page renders `script.md` as escaped text (no HTML from generated content), the `scenes` table, research sources with links, captions, metadata; no approval action here (clarification "Architecture update", script and storyboard review is view-only).
  - Verify: fixture assets render; generated text containing HTML is shown escaped.
  - Done: responsibilities 4 and 5 covered.
  - Implemented (2026-12-03): `topics` has no similarity column, so the topics page shows the selection score and the rejection reason; research-source links are limited to http(s). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

---

## Phase 3: Milestone 3 — Niche discovery and scheduling

**Purpose**: Budget wrapper and text AI capabilities, niche discovery and evaluation, niche
approval, the orchestration engine, the daily three-video scheduler with channel allocation,
topic selection with duplicate prevention, and topic research.

**Checkpoint**: Mock niche discovery produces ranked, evidenced recommendations; approval gates
activation; a daily plan creates exactly three slots across eligible channels; the tick advances
videos through topic selection and research.

- [X] T038 [P] Create mock fixtures for text and web research capabilities in fixtures/llm/ and fixtures/web_research/
  - Depends: T001
  - Files: `fixtures/llm/*.json` (one per route: niche candidates, niche scoring, topic candidates, script, script check pass/fail, storyboard short/long, thumbnail text, metadata), `fixtures/web_research/*.json`
  - Do: each fixture validates against the route's output schema; at least one failing script check and one refusal fixture.
  - Verify: `tests/lint/test_fixtures.py` validates every fixture against its schema.
  - Done: deterministic mock outputs.
  - Implemented (Milestones 3 and 4): Milestone 3 routes plus `script/write--short|--long`, `script/check` and `check--fail`, `storyboard/plan--short|--long`, `thumbnail/text`, `metadata/write` and `write--too_long`; refusal, max-tokens and invalid-JSON variants from Milestone 3. The script and storyboard fixtures agree word for word (fixtures/README.md). Every fixture is checked against its schema by `tests/lint/test_fixtures.py`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).
  - Partly implemented (Milestone 3), left open: fixtures for the Milestone 3 routes (niche candidates and evaluation, topic candidates and duplicate judge, research notes and extraction, YouTube search) plus refusal, max-tokens and invalid-JSON variants, validated by `tests/lint/test_fixtures.py`. Still to do with Milestone 4: script, script check pass/fail, storyboard, thumbnail text and metadata fixtures.

- [X] T039 [US4] Build the budget wrapper workflow calling `budget_reserve`/`budget_settle`/`budget_release`/`budget_status` in workflows/int/int-budget.json
  - Depends: T021, T027
  - Files: `workflows/int/int-budget.json`, `workflows/test/test-int-budget.json`
  - Do: maps database exceptions to `budget_exceeded_video|day|channel` and `pricing_missing` (not retryable); returns remaining amounts.
  - Verify: test: reserve within cap ok; over cap returns `budget_exceeded_day`; missing price returns `pricing_missing`.
  - Done: capabilities can enforce the budget (FR-1403–1405).
  - Implemented (Milestone 3): `budget_call()` (migration `20261203000011_scheduling.sql`) behind `workflows/int/int-budget.json`, adding `limit_usd` (`budget_exceeded_run`) for a run's own cap. Tests: `tests/e2e/test_caps_text.py` (reserve/settle/release/status, `budget_exceeded_day`, `budget_exceeded_video`, `pricing_missing`, invalid operation) through the `test-harness` workflow instead of a separate `test-int-budget.json`.

- [ ] T040 [US2] Build the text capability (Claude Messages over HTTP, structured output, effort per route, server-side refusal fallback, usage → units, mock branch) in workflows/cap/cap-llm.json
  - Depends: T039, T038, T028
  - Files: `workflows/cap/cap-llm.json`
  - Do: per [contracts/capabilities.md](../../002-ai-provider-integrations/contracts/capabilities.md) `cap-llm` and research R6: `anthropic-version: 2026-10-21`; credential `anthropic-api` (header auth, created by the Operator); `output_config.format` when a schema is given; no temperature or prefill; server-side refusal fallback off unless the route's config names an approved fallback model with pricing (research R6), with costs settled against the model the response reports; reserve before, settle after with token and cache units; 429/500/529/timeouts retryable; refusal → `provider_refused`; `max_tokens` stop → one larger retry; explicit timeout.
  - Verify: covered by T042.
  - Done: returns the common envelope.
  - Implemented except one item, left open: mock-verified in `tests/e2e/test_caps_text.py` (success with one settled entry, refusal not retried, max-tokens retry, invalid JSON, budget refusals, pricing missing, input checks). Not done: the server-side refusal fallback for a route that names an approved fallback model (research R6 says to verify the beta at setup; there is no API key here). **The live Anthropic call is unverified.**

- [X] T041 [US2] Build the web research capability (Claude with `web_search_20260209`, sources from result blocks, `pause_turn` continuation, mock) in workflows/cap/cap-web-research.json
  - Depends: T040
  - Files: `workflows/cap/cap-web-research.json`
  - Do: per contracts `cap-web-research`; sources de-duplicated by URL with domain; free-text notes call followed by structured extraction via `cap-llm`; web-search units priced per 1,000 searches.
  - Verify: covered by T042.
  - Done: research returns notes and sources.
  - Implemented (Milestone 3), mock-verified: `tests/e2e/test_caps_text.py` (numbered sources with domains, extraction through `cap-llm`, one-domain variant, domain validation, budget refusal). **The live Anthropic web-search call is unverified** (no key here; docs/runbooks/provider-keys.md).

- [X] T042 [US2] Add capability tests for text and research (success, refusal, budget refusal, missing price) in workflows/test/test-cap-llm.json, workflows/test/test-cap-web-research.json, tests/e2e/test_caps_text.py
  - Depends: T041, T013
  - Files: as named
  - Do: mock success writes one settled cost entry at $0; refusal fixture → `provider_refused`, no retry; daily cap set to 0 with a non-zero mock price → `budget_exceeded_day` and no request sent.
  - Verify: passes in the test stack.
  - Done: constitution VI/VII checks for text capabilities.
  - Implemented (Milestone 3): `tests/e2e/test_caps_text.py` through the `test-harness` workflow (no separate test workflows). Budget refusal uses a test-only mock model priced so one request exceeds the daily cap, so the shared daily cap is not changed: `budget_exceeded_day`, nothing reserved or settled, no request.

- [X] T043 [P] [US7] Build public YouTube research data access (API key; search, video and channel statistics; quota accounting; mock) in workflows/int/int-youtube-research.json
  - Depends: T017, T027
  - Files: `workflows/int/int-youtube-research.json`, `fixtures/youtube_research/*.json`
  - Do: credential `youtube-api-key` (query auth, created by the Operator); quota per `provider_quotas`; when the quota is reached return `quota_exhausted` with partial results flagged (FR-110).
  - Verify: test-stack test with fixtures; quota-exhausted path.
  - Done: discovery and topic selection can read public stats.
  - Implemented (Milestone 3), mock-verified: `quota_charge()` (all or nothing per bucket); search, then video and channel statistics. Tests: `tests/e2e/test_caps_text.py` (statistics, partial without statistics quota, `quota_exhausted`, no results, input validation), `tests/db/test_scheduling_functions.py` (`quota_charge`). **The live YouTube Data API call is unverified** (credential `youtube-api-key` is an empty placeholder).

- [X] T044 [P] [US7] Write niche discovery prompts (candidates, evaluation with five criteria, pillars, example topics, risk flags) in prompts/niche/candidates.v1.md and prompts/niche/evaluate.v1.md
  - Depends: T028
  - Files: `prompts/niche/candidates.v1.md`, `prompts/niche/evaluate.v1.md`
  - Do: no fixed niche list; criteria from FR-102; feasibility for AI-visual + voiceover-only production; flag on-camera and high-risk advice niches (BR-102); output schemas matching data-model.md `niches` fields.
  - Verify: fixture outputs from T038 match the schemas.
  - Done: prompts versioned v1.
  - Implemented (Milestone 3): `prompts/niche/candidates.v1.md`, `candidates_extract.v1.md` (+ schema), `evaluate.v1.md` (+ schema); `tests/lint/test_fixtures.py` checks the fixtures against the schemas.

- [X] T045 [US7] Build niche discovery and evaluation in workflows/main/main-niche-discovery.json
  - Depends: T041, T043, T044, T025
  - Files: `workflows/main/main-niche-discovery.json`
  - Do: triggers: the `run_niche_discovery` action (web application → `ui-review-decision`) and an optional schedule (disabled by default, FR-106); generate candidates; gather YouTube stats per candidate; evaluate; require ≥ 3 evidence sources and ≥ 3 example topics per saved niche (AC-101); save `recommended` niches and evidence under one `discovery_run_key`; costs charged to `_global` and stopped at `niche_discovery_cap_usd`; partial results marked; notify the Operator (FR-105).
  - Verify: covered by T048.
  - Done: ranked recommendations stored.
  - Implemented (Milestone 3): tested in `tests/e2e/test_niche_discovery.py` (two niches saved with five scores, pillars, ≥ 3 examples and ≥ 3 evidence rows; one dropped for evidence; partial when YouTube quota is used up; completion notified; concurrent run refused; refused input closes the run). The weekly schedule exists disabled. Fixed during testing: a run refused for invalid input left its start event open and blocked discovery for 60 minutes.

- [X] T046 [US7] Build the niche and channel-link review pages in the web application in web/src/app/niches/page.tsx, web/src/app/niches/[id]/page.tsx, web/src/app/review/page.tsx
  - Depends: T047, T118, T127
  - Files: as named, `web/src/server/queries/niches.ts`, `tests/web/test_niches.py`
  - Do: replaces the n8n `ui-review-page` (plan section 14, never built); pages per [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md): niches with five scores and rationale, risk flags, pillars, example topics, evidence links; pending channel links; approve / reject through `POST /api/decisions`; "Run niche discovery" through `POST /api/actions`.
  - Verify: covered by T048 (n8n path) and `tests/web/test_niches.py`: pending niches and links listed from fixture data; a decision made in the web application produces the same `approvals` row and status change as the webhook called directly.
  - Done: Operator reviews niches and links in the web application.
  - Implemented (Milestone 3): `/niches`, `/niches/[id]`, `/review`, `web/src/server/queries/niches.ts`, `web/src/components/decision-buttons.tsx`; `tests/web/test_niches.py` (16 tests: pages from fixture data, sessions required, web decisions equal to direct webhook calls in approvals rows, status and events).

- [X] T047 [US7] Build the decision and action webhooks for niche and channel-link approvals in workflows/ui/ui-review-decision.json
  - Depends: T020, T115
  - Files: `workflows/ui/ui-review-decision.json`
  - Do: per [contracts/review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md): `POST /webhook/ui/decision` with Header Auth `web-api-auth` and JSON for `subject_type` `niche` and `channel_link`; writes `approvals` (channel `_global` for niches; reviewer from `settings.operator_name`) and status changes in one transaction; JSON answers 200 / 400 / 409 / 422; `POST /webhook/ui/action` with `run_niche_discovery` and `verify_channel` (calls `ops-auth-health` for the channel); events with `data.source = "web"` (FR-1201, FR-1703).
  - Verify: covered by T048; request without or with a wrong `X-Ytauto-Key` → 403 and nothing written.
  - Done: niche activation requires a recorded approval.
  - Implemented (Milestone 3): `/webhook/ui/decision` for `niche` and `channel_link` (video decisions `501` until T088) and `run_niche_discovery` (`202 {run_key}`, `409 discovery_running`). Tests: `tests/web/test_niches.py`, `tests/e2e/test_niche_discovery.py`; wrong key → 403 in `tests/web/test_channels.py`.

- [X] T048 [US7] Add niche discovery and approval tests in workflows/test/test-niche-discovery.json and tests/e2e/test_niche_discovery.py
  - Depends: T045, T047, T013
  - Files: as named
  - Do: mock run produces ranked niches with five scores, pillars, examples, evidence; unapproved niche cannot be linked or used; approval recorded with reviewer and time; rejected niche never produces content (US7 scenarios 1–2).
  - Verify: passes in the test stack.
  - Done: US7 discovery acceptance automated.
  - Implemented (Milestone 3): `tests/e2e/test_niche_discovery.py` through the `test-harness` workflow (no separate `test-niche-discovery.json`).

- [X] T049 [US6] Build the daily planner (eligibility, allocation with weights and long-form rotation, production keys, skips, content calendar) in workflows/main/main-daily-plan.json
  - Depends: T034, T019, T030
  - Files: `workflows/main/main-daily-plan.json`
  - Do: runs `ops-auth-health` first; refuses to plan, and notifies, when `settings.timezone` is unset or differs from the n8n instance timezone (`GENERIC_TIMEZONE`); inserts `daily_plans` row (one per date, BR-303); allocates the slots still open for the date (`daily_total` and `daily_mix` minus videos already created for it, such as on-demand ones) across eligible channels by `channels.allocation_weight` and `channels.allowed_formats`, rotating long-form by least-recent (FR-301–303); creates `videos` in `planned`; records `no_eligible_channels` and notifies; writes planned slots to `Content-Calendar/YYYY-MM.json` per channel (FR-305).
  - Verify: covered by T056.
  - Done: three total slots per day, not per channel.
  - Implemented (Milestone 3): `plan_day()` + `workflows/main/main-daily-plan.json` (authorization check first, timezone refusal with notification, calendars written to `/work` and stored in `Content-Calendar`). Tests: `tests/e2e/test_scheduling.py`, `tests/db/test_scheduling_functions.py`.

- [X] T050 [US2] Build the per-video stage runner (stage map, stage runs, outcome handling incl. `waiting` and `send_back`, retry with backoff, lease renewal, 45-minute limit) in workflows/main/main-advance-video.json
  - Depends: T027, T019, T026
  - Files: `workflows/main/main-advance-video.json`
  - Do: next stage from `videos.current_stage` and the stage order in data-model.md `stage_name`; call stage workflow by ID from `settings.stage_workflows`; create a `stage_runs` row per attempt (inserted `pending`, set `running` when the stage workflow is called); apply outcomes per plan.md section 11 (retryable → `next_attempt_at = now + base × 2^(attempt−1)` up to `max_attempts`; `send_back` → earlier stage with feedback, counted against that stage's attempts; `budget_blocked`, `failed`, `skipped` set the video status and reason); renew lease each stage; stop at `waiting`, terminal outcomes, `ready_for_review`, or 45 minutes.
  - Verify: covered by T056 and T101.
  - Done: stages can be chained.
  - Implemented (Milestone 3): `stage_begin()` / `stage_finish()` / `video_release()` + `workflows/main/main-advance-video.json`. Tests: `tests/db/test_scheduling_functions.py` (success, retry with backoff then failure, non-retryable failure, invalid outcome, skipped, budget-blocked, waiting and resume after `poll_after`, send-back with feedback, interrupted run, lease) and `tests/e2e/test_scheduling.py` (topic selection and research, crashing stage workflow → retryable `stage_crashed`, lease required). The 45-minute limit is implemented, not exercised by a test.

- [X] T051 [US2] Build the production tick (daily-plan catch-up, lease claims with SKIP LOCKED, start gate by estimated cost, polling waiting stages) in workflows/main/main-production-tick.json
  - Depends: T049, T050
  - Files: `workflows/main/main-production-tick.json`
  - Do: Schedule every 2 minutes; run `main-daily-plan` if today's plan is missing and start time has passed (both in `settings.timezone`; this is the plan's only trigger); claim up to `max_parallel_videos` videos in `planned`/`producing`/`approved`/`publishing` with free leases and due `next_attempt_at`; a `planned` video starts only if `budget_status` shows the format's estimated cost fits (BR-302), otherwise it is skipped with reason; waiting stages are re-entered when `poll_after` has passed.
  - Verify: covered by T056.
  - Done: production advances unattended.
  - Implemented (Milestone 3): `claim_videos()` + `workflows/main/main-production-tick.json` (schedule gated by `settings.scheduler_enabled`, off in the test stack). Tests: `tests/e2e/test_scheduling.py` (tick claims and runs a due video; paused channel ignored; two concurrent `claim_videos()` calls never share a video), `tests/db/test_scheduling_functions.py` (max parallel, lease blocks a second claim, budget skip).

- [X] T052 [P] [US2] Write topic selection, duplicate-judge, and research prompts in prompts/topic/candidates.v1.md, prompts/topic/duplicate-judge.v1.md, prompts/research/notes.v1.md, prompts/research/extract-sources.v1.md
  - Depends: T028
  - Files: as named
  - Do: candidates use the niche pillars, format, and channel language; research prompt requires citing facts and avoiding individualized medical, legal, or financial advice (BR-501).
  - Verify: T038 fixtures match the output schemas.
  - Done: prompts versioned v1.
  - Implemented (Milestone 3): `prompts/topic/candidates.v1.md`, `prompts/topic/duplicate_judge.v1.md`, `prompts/research/notes.v1.md`, `prompts/research/extract_sources.v1.md` (underscores, the prompt naming rule in prompts/README.md), with schemas; fixtures checked by `tests/lint/test_fixtures.py`.

- [X] T053 [US2] Build topic selection with YouTube interest signals and duplicate prevention in workflows/stage/stage-topic-select.json
  - Depends: T050, T040, T043, T052, T030
  - Files: `workflows/stage/stage-topic-select.json`
  - Do: generate candidates; reject those with `pg_trgm` similarity ≥ `topic_similarity_threshold` against the channel's topics from the last 365 days (used, in progress, rejected); judge 0.30–threshold with `cap-llm`; score top candidates with YouTube stats; save `topics`; assign `videos.sequence_no`; create the video Drive folder and `/work` dir; `skipped` with reason when nothing qualifies (FR-107, FR-109, FR-306).
  - Verify: covered by T056.
  - Done: each planned video has a unique topic or a recorded skip.
  - Implemented (Milestone 3): tested in `tests/e2e/test_scheduling.py` (topic saved with `sequence_no` and work folder; the next video's identical candidate is saved as `discarded` with "duplicate of … (similarity 1.00)").

- [X] T054 [US2] Build topic research with source collection and the two-domain rule in workflows/stage/stage-research.json
  - Depends: T053, T041
  - Files: `workflows/stage/stage-research.json`
  - Do: call `cap-web-research`; require ≥ 2 independent domains (BR-104) else `failed` (not retryable after the attempt limit); write `research_sources.json` per [contracts/artifacts.md](../../011-drive-assets/contracts/artifacts.md) via `int-drive-file`; store notes in `stage_runs.outputs` (FR-108).
  - Verify: covered by T056 and T077.
  - Done: AC-103 satisfied for produced videos.
  - Implemented (Milestone 3): fewer than two independent domains → `failed` with `insufficient_sources`, retryable until `max_attempts`. Tests: `tests/e2e/test_scheduling.py` (sources and `research_sources.json` stored as an asset; one-domain variant retried later).

- [X] T055 [US6] Add Operator actions for on-demand production and channel pause/resume in workflows/ui/ui-review-decision.json
  - Depends: T047, T051
  - Files: `workflows/ui/ui-review-decision.json` (buttons are in the web channel pages, T121)
  - Do: action `produce_now` (channel, format) creates a video for today with the next slot number only while today has fewer videos of that format than `daily_mix` allows (skipped excluded), otherwise refuses with a message; same budget and approval rules (FR-307); actions per [contracts/review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md); actions `pause_channel`/`resume_channel` (FR-208); each action logged as an event.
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

- [X] T121 [US8] Build channel management pages in web/src/app/channels/page.tsx and web/src/app/channels/[id]/page.tsx
  - Depends: T055, T118, T127
  - Files: as named, `web/src/server/queries/channels.ts`, `tests/web/test_channels.py`
  - Do: per [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md): status, `last_auth_check_at` / `last_auth_ok`, niche, allocation weight, Drive folder, today's videos and spend; verify, pause, resume, and produce-now (format) through `POST /api/actions`; "Register channel" links to the unchanged n8n form `http://localhost:5678/form/channel-onboarding` (FR-1702).
  - Verify: each action made in the web application produces the same rows and events as the webhook called directly; a full day's mix refuses produce-now with the message.
  - Done: responsibility 2 covered without SQL.
  - Completed (Milestone 3): Produce now works (T055); a full day's mix refuses it with the message (`tests/web/test_channels.py`).

---

## Phase 4: Milestone 4 — AI video production

**Purpose**: Media utilities in the renderer, image, clip, and voiceover capabilities, and the
stages from script to metadata.

**Checkpoint**: With mock providers, one Short and one long-form video complete every stage up
to and including metadata, with all intermediate artifacts stored in Drive.

- [X] T057 [P] Create mock media fixtures with known dimensions and durations in fixtures/image/, fixtures/video_clip/, fixtures/tts/
  - Depends: T001
  - Files: vertical and horizontal PNGs, 5-second clips in both orientations, per-scene MP3s with matching ElevenLabs-style alignment JSON, one deliberately long audio set for length-control tests
  - Do: small files (< 2 MB each); documented durations in `fixtures/README.md`.
  - Verify: renderer `/probe` (T058) reports the documented facts.
  - Done: deterministic media for tests.
  - Implemented (Milestone 4) with deviations: generated by `scripts/make-media-fixtures.py` (documented in `fixtures/README.md`); voice fixtures are 41 tones of known length (`tts/index.json`), and the mock writes the ElevenLabs-style alignment for the actual text instead of storing one per file; the long-audio case is the `settings.mock_media.tts` variant `slow` / `very_slow`, not a separate file set. Every file < 2 MB. Probe facts are asserted in `tests/e2e/test_caps_media.py` (clip 5 s at 1080x1920, tone length ±200 ms). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T058 [P] [US2] Implement renderer `/probe` and `/image-check` with tests in renderer/app/probe.py and renderer/tests/test_probe.py
  - Depends: T006
  - Files: `renderer/app/probe.py`, `renderer/app/main.py`, `renderer/tests/test_probe.py`
  - Do: per [contracts/renderer-api.yaml](../../010-rendering-and-quality/contracts/renderer-api.yaml): duration, dimensions, fps, codec, audio presence and duration, integrated loudness, longest silence, full-decode check, size, SHA-256; image-check for size and blank/near-uniform images; reject paths outside `/work`.
  - Verify: tests with fixtures, a corrupt file, and a path outside `/work`.
  - Done: probe matches the contract.
  - Implemented (Milestone 4): `renderer/app/probe.py`, `/probe` and `/image-check`; `renderer/tests/test_probe.py` covers fixtures, a corrupt file and paths outside `/work`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T059 [P] [US2] Implement renderer `/audio/concat` with loudness normalization and scene offsets in renderer/app/audio.py and renderer/tests/test_audio.py
  - Depends: T006
  - Files: `renderer/app/audio.py`, `renderer/tests/test_audio.py`
  - Do: join scene MP3s in order; normalize to `target_lufs` (default −14); return total duration and per-scene start offsets measured from the inputs.
  - Verify: offsets equal cumulative fixture durations within 20 ms; output loudness within ±1 LU.
  - Done: matches the contract.
  - Implemented (Milestone 4): `renderer/app/audio.py`; also returns `scene_durations_ms` (added to contracts/renderer-api.yaml). `renderer/tests/test_audio.py` checks offsets within 20 ms and loudness within ±1 LU. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T060 [P] [US2] Implement renderer `/captions` building SRT, VTT, JSON, and ASS from character alignments in renderer/app/captions.py and renderer/tests/test_captions.py
  - Depends: T006
  - Files: `renderer/app/captions.py`, `renderer/tests/test_captions.py`
  - Do: characters → words → cues; long-form ≤ 2 lines × 42 chars and ≤ 7 s; Shorts burn-in 1–3 words per cue with channel font and colors in ASS; scene offsets applied; return `max_offset_error_ms`; no cue past audio end (FR-704–705, BR-701).
  - Verify: fixture alignments produce valid SRT/VTT (parsed back), word timings equal alignment within 1 ms, error ≤ 300 ms.
  - Done: matches the contract.
  - Implemented (Milestone 4): `renderer/app/captions.py`; also returns `total_duration_ms`, `duration_ms` and `ass_path` (contracts/renderer-api.yaml). `renderer/tests/test_captions.py` parses SRT/VTT back and checks word timings and the error bound. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T061 [P] [US2] Implement renderer `/thumbnail` composition with bundled fonts in renderer/app/thumbnail.py, renderer/fonts/, renderer/tests/test_thumbnail.py
  - Depends: T006
  - Files: `renderer/app/thumbnail.py`, `renderer/fonts/*` (open licence, with licence files), `renderer/tests/test_thumbnail.py`
  - Do: Pillow composition: background crop to 1280×720, text with outline and brand colors, optional logo; output < 2 MB PNG/JPEG.
  - Verify: output size, dimensions, and byte limit asserted; long text wraps or is rejected per `maxLength`.
  - Done: matches the contract.
  - Implemented (Milestone 4) with a deviation: the default font is DejaVu Sans Bold from the image's Debian `fonts-dejavu-core` package (DejaVu licence, noted in `renderer/fonts/README.md`) instead of font files in `renderer/fonts/`; a channel font and logo are accepted as `branding.font_path` / `logo_path`. Also returns `lines`. `renderer/tests/test_thumbnail.py` asserts size, dimensions, the 2 MB limit and long-text handling. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T062 [US2] Build the renderer integration (sync endpoints, job submit and poll, error mapping) in workflows/int/int-renderer.json
  - Depends: T058, T059, T060, T061, T027
  - Files: `workflows/int/int-renderer.json`, `workflows/test/test-int-renderer.json`
  - Do: operations `probe`, `image_check`, `audio_concat`, `captions`, `thumbnail`, `submit_job`, `get_job`; timeouts (120 s sync); renderer errors mapped to the normalized error object (`out_of_resources`, `interrupted` retryable).
  - Verify: test-stack test for one success and one failure per operation group.
  - Done: stages can use the renderer.
  - Milestone 4 state (since completed): `workflows/int/int-renderer.json` has every operation, with a 120 s timeout for sync calls and renderer errors mapped to the normalized error object (no response → retryable `renderer_unavailable`). Tested in `tests/e2e/test_caps_media.py` and through every Milestone 4 stage. Not done: the renderer has no `/jobs` endpoints until Milestone 5 (T078–T080), so `submit_job` / `get_job` are untested and need a success and a failure test then. No separate `workflows/test/test-int-renderer.json` (tests go through `test-harness`).
  - Completed (Milestone 5): `submit_job`, `get_job` and `remove_scratch` have success and failure cases in `tests/e2e/test_caps_media.py` (through `test-harness`, no separate `test-int-renderer.json`). Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.

- [X] T063 [US2] Build the image capability (fal.ai synchronous endpoint, aspect ratios, budget, mock) in workflows/cap/cap-image.json
  - Depends: T039, T057
  - Files: `workflows/cap/cap-image.json`
  - Do: per contracts `cap-image` and research R7; credential `fal-api` created by the Operator; model from `provider_configs`; download result to `output_path` immediately; units `image`; refusal → `provider_refused`; explicit timeout.
  - Verify: covered by T066.
  - Done: returns the common envelope.
  - Implemented (Milestone 4), mock-verified in `tests/e2e/test_caps_media.py` (probed usable image, blank variant fails the image check, refusal and bad paths reserve nothing). **The live fal.ai call is unverified** (no key here; setup in docs/runbooks/provider-keys.md §4). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T064 [US2] Build the video clip capability with `submit` and `poll` operations (fal.ai queue, image-to-video, mock) in workflows/cap/cap-video-clip.json
  - Depends: T039, T057
  - Files: `workflows/cap/cap-video-clip.json`
  - Do: reserve at submit for `video_second` units; poll returns status; on `done` download and settle; on failure settle or release per provider charge rules (documented in the workflow description).
  - Verify: covered by T066.
  - Done: async clip jobs supported.
  - Implemented (Milestone 4), mock-verified in `tests/e2e/test_caps_media.py` (submit then poll stores and settles; running, failed (released) and refused jobs). The charge rule for failed jobs is an assumption, written in the workflow description and docs/runbooks/provider-keys.md §4. **The live fal.ai queue is unverified.** Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T065 [US2] Build the voiceover capability (ElevenLabs text-to-speech with timestamps, channel voice, continuity hints, mock) in workflows/cap/cap-tts.json
  - Depends: T039, T057
  - Files: `workflows/cap/cap-tts.json`
  - Do: per contracts `cap-tts` and research R8; credential `elevenlabs-api` created by the Operator; writes MP3 and alignment JSON; units `tts_1k_chars`; request size kept within the model's character limit (error if exceeded).
  - Verify: covered by T066.
  - Done: returns audio, alignment, duration.
  - Implemented (Milestone 4), mock-verified in `tests/e2e/test_caps_media.py` (alignment, speed and slow variant, `text_too_long`, `voice_not_configured` before any reservation). **The live ElevenLabs call is unverified** (no key here; setup in docs/runbooks/provider-keys.md §5). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T066 [US2] Add media capability tests including provider switch by configuration only in workflows/test/test-cap-media.json and tests/e2e/test_caps_media.py
  - Depends: T063, T064, T065, T013
  - Files: as named
  - Do: success and failure per capability with mocks; clip submit → poll → done across two ticks; switching the active `tts` config from `mock` to a second mock provider changes `provider` in results with no workflow edits (SC-009, FR-702); budget refusal stops before the request.
  - Verify: passes in the test stack.
  - Done: constitution VI checks for media capabilities.
  - Implemented (Milestone 4): `tests/e2e/test_caps_media.py` through the `test-harness` workflow (no separate `test-cap-media.json`). Clip submit and poll are two separate calls, as in two ticks; a second mock provider row (`mock_alt`) for one channel changes `provider` and the price with no workflow edit; budget refusal reserves nothing and writes no file. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T067 [P] [US2] Write script, script-check, storyboard, thumbnail, and metadata prompts in prompts/script/, prompts/storyboard/, prompts/thumbnail/, prompts/metadata/
  - Depends: T028
  - Files: `prompts/script/write.v1.md`, `prompts/script/check.v1.md`, `prompts/storyboard/plan.v1.md`, `prompts/thumbnail/text.v1.md`, `prompts/metadata/write.v1.md`
  - Do: word targets per BR-401 and Short hook per BR-402; check rubric covers facts-to-sources, hook, structure, clarity, length, and BR-501; storyboard marks clip-eligible high-value scenes (BR-502) and avoids real identifiable people and logos (BR-601); metadata must not misrepresent content (BR-801) and stays within limits.
  - Verify: T038 fixtures match each output schema.
  - Done: prompts versioned v1.
  - Implemented (Milestone 4): `prompts/script/write.v1.md`, `check.v1.md`, `prompts/storyboard/plan.v1.md`, `prompts/thumbnail/text.v1.md`, `prompts/metadata/write.v1.md`, each with a schema; fixtures checked by `tests/lint/test_fixtures.py`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T068 [US2] Build script generation with source-linked claims and format word targets in workflows/stage/stage-script-write.json
  - Depends: T054, T067
  - Files: `workflows/stage/stage-script-write.json`
  - Do: structured output (hook, sections, claims with source IDs); uses `feedback` from script check or voiceover length; writes `script.md` with `[sN]` markers and front matter per [contracts/artifacts.md](../../011-drive-assets/contracts/artifacts.md) (FR-501).
  - Verify: covered by T077.
  - Done: script stored in Drive and recorded as an asset.
  - Implemented (Milestone 4): `workflows/stage/stage-script-write.json` (generated by `scripts/wfgen/stages_m4a.py`); tested in `tests/e2e/test_production_m4.py`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T069 [US2] Build the script quality and fact check with send-back in workflows/stage/stage-script-check.json
  - Depends: T068
  - Files: `workflows/stage/stage-script-check.json`
  - Do: separate `cap-llm` call (route `script_check`, high effort) verifying each claim against stored sources; unsupported claims → `send_back` to `script_write` with issues; after 2 failed rewrites → `failed` with reasons (FR-502–503); updates `script.md` front matter `check_status`.
  - Verify: covered by T077 (fixture fail then pass; fail three times → failed).
  - Done: AC-501 enforced.
  - Implemented (Milestone 4): deterministic checks (word range, unknown source IDs) before the `cap-llm` check; tested in `tests/e2e/test_production_m4.py` (fail then pass with feedback, script stored as version 4; failing every check → video failed with `script_check_failed`). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T070 [US2] Build storyboard and shot planning with scene records and clip limit in workflows/stage/stage-storyboard.json
  - Depends: T069
  - Files: `workflows/stage/stage-storyboard.json`
  - Do: structured output to `scenes` rows and `storyboard.json`; consistent channel style; clip scenes ≤ `settings.clip_limit` for the format; narration of all scenes equals the checked script (AC-502); prompt version recorded (FR-504–506).
  - Verify: covered by T077.
  - Done: scenes ready for visuals and voiceover.
  - Implemented (Milestone 4): narration mismatch → retryable `storyboard_mismatch`; clip scenes over the limit become `image_motion`; saved through `storyboard_save()`. Schema addition: `scenes.content_updated_at` (migration 20261203000012) so images are only regenerated when a scene's content changes. Tested in `tests/e2e/test_production_m4.py`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T071 [US2] Build per-scene image generation with usability check and resumable progress in workflows/stage/stage-images.json
  - Depends: T070, T063, T062
  - Files: `workflows/stage/stage-images.json`
  - Do: skip scenes that already have a stored image; `cap-image` at the format's aspect ratio; renderer `image_check`; regenerate failures up to the configured limit; store `images/scene-NN.png` (FR-601, FR-604).
  - Verify: covered by T077 (resume after partial completion).
  - Done: every scene has an image.
  - Implemented (Milestone 4): `stage-images.json` plus the per-scene worker `stage-images-scene.json`; tested in `tests/e2e/test_production_m4.py` (resume: 1 generated, 4 reused; unusable images retried up to the limit, then retryable failure). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T072 [US2] Build asynchronous video clip generation with fallback to image motion in workflows/stage/stage-video-clips.json
  - Depends: T071, T064
  - Files: `workflows/stage/stage-video-clips.json`
  - Do: submit clip jobs for clip scenes (image-to-video from the scene image) and return `waiting` with job IDs; on later ticks poll; on failure, refusal, or budget refusal set `scenes.visual_type = image_motion` and continue; store `video_clips/scene-NN.mp4` (FR-602–603).
  - Verify: covered by T077 (one clip succeeds, one falls back).
  - Done: clip scenes resolved.
  - Implemented (Milestone 4): tested in `tests/e2e/test_production_m4.py` (one clip succeeds and one falls back with `fail_scene_04`; refusal falls back every clip scene). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T073 [US2] Build per-scene voiceover with duration control and joined voiceover in workflows/stage/stage-voiceover.json
  - Depends: T072, T065, T062
  - Files: `workflows/stage/stage-voiceover.json`
  - Do: `cap-tts` per scene with previous/next text; set `scenes.audio_duration_ms`; renderer `audio_concat` → `voiceover.mp3` + offsets; if total outside the format range by ≤ 15 % regenerate affected scenes at an adjusted speed, else `send_back` to `script_write` with a word target (FR-703); store `audio/` files and alignments.
  - Verify: covered by T077 (long-audio fixture triggers send-back).
  - Done: voiceover within range.
  - Implemented (Milestone 4): tested in `tests/e2e/test_production_m4.py` (`slow` → one speed-adjusted pass within range; `very_slow` → send-back with `word_target`). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T074 [US2] Build caption generation (SRT, VTT, JSON, plus ASS for Shorts) with timing check in workflows/stage/stage-captions.json
  - Depends: T073, T062
  - Files: `workflows/stage/stage-captions.json`
  - Do: renderer `captions` with alignments and offsets; fail if `max_offset_error_ms` > `caption_tolerance_ms`; store SRT, VTT, and JSON in the video folder and `captions.ass` under `intermediate/` (FR-704–705).
  - Verify: covered by T077.
  - Done: AC-701 files present.
  - Implemented (Milestone 4): tested in `tests/e2e/test_production_m4.py` (Short: `intermediate/captions.ass` plus SRT/VTT/JSON, timing error 0 ms with the mock). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T075 [US2] Build thumbnail generation (text + background image + brand composition) in workflows/stage/stage-thumbnail.json
  - Depends: T070, T063, T062
  - Files: `workflows/stage/stage-thumbnail.json`
  - Do: `cap-llm` short text (≤ 5 words); `cap-image` background 16:9 (Shorts also generate 9:16 copy for storage); renderer `thumbnail` with channel branding from `Brand/`; store `thumbnail.png` (FR-801, BR-802).
  - Verify: covered by T077.
  - Done: thumbnail ≤ 2 MB, 1280×720.
  - Milestone 4 state (since completed): text, 16:9 background, `thumbnail.png` 1280x720 under 2 MB, plus `thumbnail-9x16.png` for Shorts; channel colours from `branding` are used when they are hex values. Tested in `tests/e2e/test_production_m4.py`. Not done: the logo and font from the channel's `Brand/` folder are not fetched from Drive and passed to the renderer (the renderer already accepts `logo_path` / `font_path`).
  - Completed after Milestone 7: `int-brand-file` fetches the channel logo and font (restoring them from Drive `Brand/`) and `stage-thumbnail` passes them to the renderer; SVG logos are no longer accepted at onboarding. Tests: `tests/e2e/test_branding.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

- [X] T076 [US2] Build metadata generation with limit checks, audience setting, synthetic-content default, and `#Shorts` in workflows/stage/stage-metadata.json
  - Depends: T069, T040
  - Files: `workflows/stage/stage-metadata.json`
  - Do: structured output; Code node validates title ≤ 100, description ≤ 5,000, tags ≤ 500 total; regenerate or trim once on violation; `made_for_kids` from `channels.made_for_kids`; `contains_synthetic_media` default true; Shorts add `#Shorts`; source credits in the description; write `metadata.json`; set `videos.title` (FR-802–805).
  - Verify: covered by T077 (over-limit fixture trimmed).
  - Done: AC-801 limits enforced.
  - Implemented (Milestone 4): tested in `tests/e2e/test_production_m4.py` (over-limit fixture trimmed, `#Shorts`, source credits, `videos.title` set). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

- [X] T077 [US2] Add production tests from script to metadata for one Short and one long-form in workflows/test/test-production-m4.json and tests/e2e/test_production_m4.py
  - Depends: T068, T069, T070, T071, T072, T073, T074, T075, T076, T013
  - Files: as named
  - Do: both formats reach `metadata` succeeded with every artifact recorded and stored; script check send-back and failure paths; image resume after interruption; clip fallback; voiceover send-back; metadata trimming.
  - Verify: passes in the test stack.
  - Done: Milestone 4 checkpoint met.
  - Implemented (Milestone 4): `tests/e2e/test_production_m4.py` (11 tests) through the `test-harness` workflow (no separate `test-production-m4.json`). Both formats reach `metadata` succeeded with every asset recorded and stored, then stop at `render` (`stage_not_available` until Milestone 5). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).

---

## Phase 5: Milestone 5 — Rendering and archival

**Purpose**: FFmpeg render jobs and templates, audio and caption synchronization in the final
video, video validation, Drive archival, manifests, reports, and the review notification that
marks a video ready for review.

**Checkpoint**: With mock providers, both formats reach `ready_for_review` with a passing quality
report, complete Drive folder, reconciled cost report, and updated manifest.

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
  - Do: checks from [contracts/artifacts.md](../../011-drive-assets/contracts/artifacts.md) `quality_report.json`: dimensions and orientation, duration range, audio present and not silent, A/V length within 0.5 s, caption timing within tolerance, artifacts complete in Drive, script check passed, ≥ 2 source domains, metadata limits, duplicate topic, clip limit; first technical failure → `send_back` to `render` (FR-1005); otherwise `quality_failed` with reasons and notification; thresholds from `settings` (FR-1001–1006).
  - Verify: covered by T087.
  - Done: only passing videos continue (BR-1001).
  - Implemented (Milestone 5): `stage-validate`, 13 checks; failure paths in `tests/e2e/test_production_m5.py`. Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.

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

- [X] T086 [US3] Build the review request notification with Drive links and the local review address in workflows/stage/stage-review-request.json
  - Depends: T084, T025, T114
  - Files: `workflows/stage/stage-review-request.json`
  - Do: email with channel, title, format, cost, quality summary, Drive links, and the review address `<settings.web_base_url>/review/videos/<video_id>` (T114) (FR-1202); stage succeeds once recorded even if email fails (event + retry by housekeeping); on success it sets the video to `ready_for_review`.
  - Verify: covered by T087 and T093.
  - Done: Operator is told when a video is ready.
  - Milestone 5 state (since completed): `stage-review-request` sends the notification, records a failed email as an event and sets `ready_for_review` (tested in `tests/e2e/test_production_m5.py`). Since then: housekeeping resends undelivered notifications (T100) and the Milestone 6 tests are written.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

- [X] T087 [US2] Add end-to-end tests from planning to `ready_for_review` and quality-failure paths in workflows/test/test-production-m5.json and tests/e2e/test_production_m5.py
  - Depends: T082, T083, T084, T085, T086, T013
  - Files: as named
  - Do: Short and long-form complete to `ready_for_review` with a passing quality report, all files, and a recorded review notification (AC-1001, AC-1101); a 70-second Short fixture → one re-render then `quality_failed` (quickstart V7b); cost report matches the ledger; manifest and daily summary written.
  - Verify: passes in the test stack.
  - Done: US2 independently testable end to end (Milestone 5 checkpoint).
  - Implemented (Milestone 5): `tests/e2e/test_production_m5.py` through `test-harness` (no separate `test-production-m5.json`). Evidence (2026-12-05): `tests/e2e/test_caps_media.py` + `tests/e2e/test_production_m5.py` 23 passed on the test stack; workflow lint 49 files, 0 violations. The last full `scripts/run-tests.sh` was stopped at the user's request during the stack tests (lint, secret scan, 57 static, renderer and web image tests had passed; no failure shown up to about 72% of the stack tests), so full regression is still pending.

---

## Phase 6: Milestone 6 — Approval and publishing

**Purpose**: Review decisions for videos, private upload to the correct
channel, processing verification, applying the publish choice, and status tracking.

**Checkpoint**: With the mock adapter, an approved video is uploaded privately to its own
channel, processed, and made public, scheduled, or kept private as chosen; a rejected or changed
video is never published.

- [X] T088 [US3] Build the video review page with preview, captions, thumbnail, reports, hashes, and synthetic-content toggle in web/src/app/review/videos/[id]/page.tsx
  - Depends: T046, T084, T122, T127
  - Files: as named, `web/src/server/queries/review.ts`
  - Do: per [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md) `/review/videos/[id]` (replaces section 1 of the former n8n review page): preview player with captions track (T122), thumbnail, title, description, tags, duration, Drive links, cost vs cap, quality summary, synthetic-content toggle (default on); decision form posting the displayed `video_sha256` and `metadata_sha256` to `POST /api/decisions`; a `409 hash_mismatch` reloads the current version (FR-1708).
  - Verify: covered by T093 and T124.
  - Done: review package complete on one page (SC-007).
  - Implemented (Milestone 6): `web/src/app/review/videos/[id]/page.tsx`, `web/src/server/queries/review.ts`, `web/src/components/video-decision.tsx`; tests in `tests/web/test_review_flow.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

- [X] T089 [US3] Add video decisions (publish now, at a time, keep private, reject with reason) with hash re-check to workflows/ui/ui-review-decision.json
  - Depends: T088, T047
  - Files: `workflows/ui/ui-review-decision.json`
  - Do: per [contracts/review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md) `POST /webhook/ui/decision` (Header Auth, JSON): recompute hashes and refuse on mismatch with `409 hash_mismatch`; future `publish_at` converted from local time; write `approvals` (video) and set `approved` or `rejected` in one transaction; store the rejection reason on the topic (FR-1206); no default or automatic approval path (BR-1201).
  - Verify: covered by T093.
  - Done: FR-1201, FR-1203–1204 for videos.
  - Implemented (Milestone 6): video branch in `ui-review-decision` calling `record_video_decision()` (migration `20261205000014_publishing.sql`); tests in `tests/db/test_publishing.py`, `tests/e2e/test_publishing.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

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

- [X] T093 [US3] Add approval-gate and publishing tests (mock adapter) in workflows/test/test-publishing.json and tests/e2e/test_publishing.py
  - Depends: T086, T088, T089, T090, T091, T092, T013
  - Files: as named
  - Do: approve now → mock upload called with explicit private, then public; scheduled path (the mock upload request carries no `publishAt`; `stage-publish` sets it) and keep-private path; reject → never uploaded, reason stored; changed metadata after approval → approval void, publish refused, back to review (quickstart V5); stale hash on submit → refused; adapter returning another channel ID → `channel_mismatch`, nothing uploaded (quickstart V6, AC-202); no publish without approval (SC-002).
  - Verify: passes in the test stack.
  - Done: US3 acceptance scenarios 1–4 automated (Milestone 6 checkpoint).
  - Written (Milestone 6): `tests/e2e/test_publishing.py` through `test-harness` (no separate `test-publishing.json`).
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. No separate `test-publishing.json` (tests go through `test-harness`).

- [ ] T124 [US8] Add web review-flow tests in tests/web/test_review_flow.py
  - Depends: T088, T089, T093, T046
  - Files: as named
  - Do: against the test stack and the mock adapter: sign in; approve a niche and a channel link through the web; approve a video through `/api/decisions` → same `approvals` row and status as the n8n path, private upload, then the chosen visibility; stale hashes → 409 and nothing recorded; reject with reason → stored on the topic; unauthenticated and cross-origin decisions refused (US8 scenarios 1–3, AC-1702).
  - Verify: passes in `scripts/run-tests.sh`.
  - Done: US8 review path automated.
  - Written (Milestone 6): `tests/web/test_review_flow.py`.
  - `tests/web/test_review_flow.py` passed on the test stack on 2026-12-05; open until it passes within a clean `scripts/run-tests.sh` run, as its check requires.

- [ ] T129 [US8] Add web integration tests for database connectivity, n8n integration, channel isolation, approval enforcement, status updates, and regression of existing workflows in tests/web/test_integration.py
  - Depends: T124, T121, T123, T128, T122
  - Files: `tests/web/test_integration.py`, `tests/web/conftest.py`, `scripts/run-tests.sh`
  - Do: in the test stack with two mock channels and fixture videos (W4): (1) **PostgreSQL**: the web process is connected as `ytauto_web` (`pg_stat_activity.usename`); with `postgres` stopped, pages answer a generic error and `web` stays up; after restart pages recover without a web restart; (2) **n8n**: every `/api/decisions`, `/api/actions`, `/api/settings` call reaches its real `ui-` webhook and leaves an event with `data.source = "web"`; with n8n stopped → `503 orchestrator_unavailable` and no database change; (3) **channel isolation**: channel A's page shows none of channel B's videos, costs, or events; `produce_now` for A creates a video only on A; an action or decision pairing a video of B with channel A is refused (`channel_mismatch`) and records nothing; each preview and Drive link of a video points into its own channel's folder; (4) **approval enforcement**: `ytauto_web` cannot insert or update `approvals` or `videos`; a decision for a video not `ready_for_review` → `409 not_pending`; with a voided approval `stage-publish` still refuses (constitution V); (5) **status updates**: a stage outcome applied by n8n through the harness appears on the video and monitor pages on the next request, with its execution link; (6) **regression**: the existing smoke, db, and e2e suites run with `web` in the stack (T116) and stay green, and `scripts/export-workflows.sh --test` shows no diff for workflows the web work does not list in plan section 14.
  - Verify: passes in `scripts/run-tests.sh`.
  - Done: AC-1701–AC-1704 and the US8 independent test automated; existing automation proven unaffected.
  - Written (Milestone 6): `tests/web/test_integration.py`. Missing: the settings route (`ui-settings` arrives with T126), a channel/video mismatch case (the decision body carries no channel) and the workflow export comparison.
  - Added later: every write route (decision, action, settings) and a comparison of the imported workflows' nodes and wiring with the repository. A channel/video mismatch case is still not written because the decision body carries no channel.
  - `tests/web/test_integration.py` passed on the test stack on 2026-12-05; open for the missing channel/video mismatch case and a clean `scripts/run-tests.sh` run.

---

## Phase 7: Milestone 7 — Reliability and final testing

**Purpose**: Budget enforcement end to end, retries and failure handling, notifications,
duplicate upload prevention, backup and recovery, full end-to-end tests, and documentation.

**Checkpoint**: All quickstart scenarios V1–V13 pass; runbooks complete; system ready for daily
use.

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
  - Do: per [contracts/review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md) `POST /webhook/ui/settings` (Header Auth, JSON; replaces the planned n8n Form): rejects non-positive caps, caps above $10 per video or $30 per day, and allocations over the daily cap (FR-1406); warns when a cap is below $5 per video or $15 per day (allowed for test runs); provider configs, new price rows, and quotas validated by the existing constraints; no field accepts a key or token (FR-1707); changes apply to steps not yet started (FR-304, FR-1402); logs `settings_changed` with old and new values. Pages are T126.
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

- [X] T126 [US8] Build the settings and provider configuration pages in web/src/app/settings/page.tsx and web/src/app/settings/providers/page.tsx
  - Depends: T095, T118, T127
  - Files: as named, `web/src/server/queries/settings.ts`, `tests/web/test_settings.py`
  - Do: per [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md): schedule, mix, caps, thresholds, timezone, operator name, notify email; provider configs per capability and route, prices (new rows only), quotas with `confirmed`; saves through `POST /api/settings`; shows refusals and warnings returned by n8n; no input for API keys or tokens, with a note that keys are entered in n8n credentials (FR-1707).
  - Verify: a cap above the approved maximum is refused with its reason and the old value stays (US8 scenario 5); a new price row appears and is used by the next `budget_reserve`; the page HTML contains no secret.
  - Done: responsibility 11 covered.
  - Implemented (Milestone 7): `web/src/app/settings/`, `components/settings-form.tsx`, `server/queries/settings.ts`; tests `tests/web/test_settings.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

- [ ] T097 [P] [US4] Write the provider pricing runbook (where to read current prices, units per provider, how to enter and update rows, YouTube quota confirmation) in docs/runbooks/provider-pricing.md
  - Depends: T022
  - Files: `docs/runbooks/provider-pricing.md`
  - Do: one section per provider with the unit names from data-model.md `provider_pricing.unit`; SQL or settings-form steps; reminder that prices are never hardcoded (BR-1402).
  - Verify: used during T109.
  - Done: Operator can price every configured model.
  - Update (web application, 2026-12-02): entering prices and confirming quotas is done on the web Providers page (T126); SQL stays documented as the fallback.
  - Written (Milestone 7): `docs/runbooks/provider-pricing.md`; used during T109, which has not run.
  - Open: used during T109.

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

- [X] T102 [US5] Add duplicate-upload prevention tests (crash between upload and ID storage, adopt existing, quota deferral, re-run of a published video) in tests/e2e/test_upload_idempotency.py and workflows/test/test-upload-idempotency.json
  - Depends: T090, T093
  - Files: as named
  - Do: simulate failure after the mock adapter creates a video but before the ID is stored → retry adopts it, one publication (quickstart V7, US5 scenario 4); a video with `youtube_video_id` is never uploaded again (BR-1301); quota exhausted → deferred, notified; unique constraint rejects a second publication.
  - Verify: passes in the test stack.
  - Done: AC-1301 covered.
  - Written (Milestone 7): `tests/e2e/test_upload_idempotency.py` with `tests/e2e/test_publishing.py`; `stage-upload` now notifies when the quota defers an upload.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. No separate `test-upload-idempotency.json`.

- [X] T103 [P] [US1] Add the backup service with a daily dump loop for both databases and 14-day retention in docker-compose.yml and scripts/backup-loop.sh
  - Depends: T004
  - Files: `docker-compose.yml`, `scripts/backup-loop.sh`
  - Do: same pinned postgres image; `pg_dump -Fc` of `ytauto` and `n8n` at the configured time into `./backups` (host bind mount); keep 14; health check fails when the newest dump is older than 26 hours; failure logged and visible (FR-1506).
  - Verify: shortened interval in the test stack produces dumps and prunes old ones.
  - Done: daily backups outside Docker volumes.
  - Implemented (Milestone 7): `backup` service and `scripts/backup-loop.sh`; .
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. The production backup service is healthy and wrote a dump.

- [ ] T104 [US1] Write the restore script, backup/restore runbook, and an automated restore test in scripts/restore.sh, docs/runbooks/backup-restore.md, tests/smoke/test_restore.py
  - Depends: T103
  - Files: as named
  - Do: restore both databases into an empty stack; runbook covers `N8N_ENCRYPTION_KEY` and `.env` recovery and requires a new restore test after any migration that changes existing tables (constitution X); test restores a test-stack dump and compares row counts and a sample of channels, videos, approvals, costs (US1 scenario 3, AC-1502).
  - Verify: test passes; runbook has a "last restore test" line.
  - Done: restore proven before first production use.
  - Update (web application, 2026-12-02): `scripts/restore.sh` runs `scripts/setup-web-role.sh` after restoring (roles are not in `pg_dump`); the restore test also signs in to the web application and loads the overview.
  - Implemented (Milestone 7): `scripts/restore.sh` (`--verify` into scratch databases, `--yes` to replace), `docs/runbooks/backup-restore.md`, `tests/smoke/test_restore.py`. The test covers the verify mode only, not a full restore with web sign-in; the runbook has no passing restore record yet.
  - Tests passed on 2026-12-05 for the verify mode; still open: a full restore with web sign-in and a restore record in the runbook.

- [ ] T105 [P] [US5] Write failure recovery and credential rotation runbooks in docs/runbooks/failure-recovery.md and docs/runbooks/credential-rotation.md
  - Depends: T098
  - Files: as named
  - Do: diagnosing a failed video from events and stage runs; retry/abandon; renderer and Drive outages; re-authorizing a channel; rotating each provider key and the review Basic Auth; leaked-secret procedure (constitution III, FR-1508).
  - Verify: peer read-through; commands referenced exist.
  - Done: all runbooks in plan.md present.
  - Update (web application, 2026-12-02): credential rotation covers `WEB_N8N_API_KEY` (rotate in `.env`, re-run `scripts/setup-credentials.sh`, restart `web`), `WEB_SESSION_SECRET`, `WEB_DB_PASSWORD` (re-run `scripts/setup-web-role.sh`), and the Operator password (`scripts/set-web-password.sh`).
  - Written (Milestone 7): `docs/runbooks/failure-recovery.md`, `credential-rotation.md`; no read-through yet.
  - Open: no read-through yet.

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

---

## Phase 8: Operator admin dashboard (approved 2026-12-06)

**Purpose**: turn the web application into the Operator's admin dashboard: operations controls,
charts and trends, admin layout, and bulk recovery (spec FR-1712–FR-1716, AC-1705–AC-1707, US8
scenarios 6–8; constitution v1.2.0).

**Checkpoint**: on the test stack, the Operator pauses and resumes production, requests a backup,
retries several failed videos at once, and sees trends that match the stored records.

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

---

## Phase 9: Topic embeddings with pgvector (Operator decision 2026-12-06)

**Checkpoint**: on the test stack, a candidate that means the same as a recent topic is rejected even
when its wording differs, and topic selection still works without an embedding provider.

- [X] T138 Add PostgreSQL with pgvector and the embedding migration in db/postgres/Dockerfile, db/init/01-create-databases.sh, scripts/setup-extensions.sh, db/migrations/20261206000017_topic_embeddings.sql
  - Do: official `postgres:17.12-alpine` plus pgvector 0.8.7 from a pinned commit; extension created by the superuser; data-model.md "Topic embeddings".
  - Verify: tests/db/test_embeddings.py, tests/db/test_migrations.py.
  - Evidence (2026-12-06): on a fresh test stack with pgvector 0.8.7, database and smoke tests passed (220, including migrations up/down/up and backup/restore), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (18), web checks passed (88). Voyage AI not verified live; full-suite regression not run.

- [X] T139 Build the embedding capability in workflows/cap/cap-embed.json (scripts/wfgen/stages_m8.py) and the `voyage-api` credential placeholder in scripts/setup-credentials.sh
  - Do: contracts/capabilities.md `cap-embed`; mock provider; budget reservation.
  - Verify: tests/e2e/test_embeddings.py.
  - Evidence (2026-12-06): on a fresh test stack with pgvector 0.8.7, database and smoke tests passed (220, including migrations up/down/up and backup/restore), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (18), web checks passed (88). Voyage AI not verified live; full-suite regression not run.

- [X] T140 Add the meaning check to workflows/stage/stage-topic-select.json
  - Do: research R10 update; embeddings stored with topics; skipped without a provider.
  - Verify: tests/e2e/test_embeddings.py, tests/e2e/test_scheduling.py.
  - Evidence (2026-12-06): on a fresh test stack with pgvector 0.8.7, database and smoke tests passed (220, including migrations up/down/up and backup/restore), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (18), web checks passed (88). Voyage AI not verified live; full-suite regression not run.

- [X] T141 Add OpenAI as a second live embedding provider in scripts/wfgen/stages_m8.py (workflows/cap/cap-embed.json), db/migrations/20261206000018_openai_embeddings.sql and the `openai-api` placeholder in scripts/setup-credentials.sh; compare vectors only within one model in workflows/stage/stage-topic-select.json
  - Do: contracts/capabilities.md `cap-embed` (route mock / voyage / openai; Voyage host allowlist with the Atlas default; `text-embedding-3` models with `dimensions` 1024; settings checked before the budget reservation); research R10 update; provider-keys runbook 5b.
  - Verify: tests/db/test_embeddings.py, tests/db/test_migrations.py, tests/e2e/test_embeddings.py, tests/e2e/test_scheduling.py, workflow lint.
  - Not verified live: no OpenAI or Voyage AI call is made by the tests.
  - Evidence (2026-12-06): on a fresh test stack (credential placeholder created, all workflows imported and published), `tests/db/test_embeddings.py`, `tests/db/test_migrations.py` (up/down/up), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (27); static tests passed (58); workflow lint clean (59 files). Full-suite regression not run.

---

## Phase 10: Channel names per niche (Operator decision 2026-12-06)

**Checkpoint**: discovery stores suggested channel names; approving a niche on the web stores the
chosen name; onboarding without a typed display name registers the channel under that name.

- [ ] T142 Add the channel name columns and functions in db/migrations/20261206000020_niche_channel_names.sql
  - Do: data-model.md `niches` (FR-209); `niche/evaluate` version 2 in `settings.prompt_versions`.
  - Verify: tests/web/test_niches.py, tests/e2e/test_channels.py, tests/db/test_migrations.py.
- [ ] T143 Suggest channel names in niche discovery: prompts/niche/evaluate.v2.md and its schema, fixtures/llm/niche/evaluate.json, workflows/main/main-niche-discovery.json
  - Verify: tests/e2e/test_niche_discovery.py, tests/lint.
- [ ] T144 Take the channel name with a niche approval and add the `set_channel_name` action in workflows/ui/ui-review-decision.json; use the niche's name in workflows/ui/ui-channel-onboarding.json
  - Do: contracts/review-webhooks.md; onboarding fields Display name and Channel slug become optional.
  - Verify: tests/web/test_niches.py, tests/e2e/test_channels.py.
- [ ] T145 Choose and change the channel name in the web application: web/src/components/channel-name-picker.tsx, channel-name-form.tsx, decision-buttons.tsx, web/src/app/niches/, web/src/app/review/page.tsx, web/src/server/schemas.ts
  - Do: contracts/web-app.md `/niches`; slug preview matches `channel_slug()` (web/src/lib/channel-name.ts).
  - Verify: web/tests/schemas.test.ts, web/tests/channel-name.test.ts, tests/web/test_niches.py.
- [ ] T148 More AI channel names on request: db/migrations/20261206000021_niche_channel_name_requests.sql, prompts/niche/channel_names.v1.md and its schema, fixtures/llm/niche/channel_names.json, workflows/main/main-niche-names.json (scripts/wfgen/niche_names.py), the `suggest_channel_names` action in workflows/ui/ui-review-decision.json, web/src/components/suggest-names-button.tsx on the niche page
  - Do: FR-209; contracts/review-webhooks.md, contracts/web-app.md, data-model.md (at most 10 suggestions), prompts/README.md.
  - Verify: tests/web/test_niches.py (mock model), web/tests/schemas.test.ts, workflow lint.
  - Evidence (2026-12-06): functions checked in a rolled-back transaction (slug duplicates dropped, 5 per request, 10 kept, a second request refused while one runs); workflow lint clean; web unit tests passed (108). On the running stack the button on niche 1 returned 202, the page showed the request running and then 5 new names from the live model (cost 0.0041 USD on channel _global). tests/web/test_niches.py not run yet.

---

## Phase 11: Setup guide in the web application (Operator decision 2026-12-06)

**Checkpoint**: /setup shows the nine runbooks as tabs in installation order, unchanged, each with
live checks that link to the page doing the step.

- [ ] T146 Add the Setup page: web/src/app/setup/page.tsx, web/src/lib/setup-docs.ts, web/src/server/queries/setup.ts, web/src/components/markdown.tsx, code-block.tsx, the Setup nav item; `DOCS_DIR` in web/src/server/config.ts and the read-only `./docs/runbooks` mount in docker-compose.yml
  - Do: FR-1717; contracts/web-app.md `/setup` and `DOCS_DIR`; plan.md web mounts; react-markdown and remark-gfm in web/package.json. The runbook files are not changed.
  - Verify: web/tests/setup.test.tsx, web/tests/nav.test.tsx, tests/web/test_setup.py.
  - Evidence (2026-12-06): web unit tests passed (107), typecheck and lint clean; on the running stack every tab answered 200 with its runbook and checks, heading anchors and links between runbooks worked, no overflow at 375 px. tests/web/test_setup.py not run yet.
- [ ] T147 Show providers, prices and quotas as tabs of the settings page (web/src/components/provider-settings.tsx, web/src/app/settings/page.tsx; `/settings/providers` redirects to `?section=providers`); explain an empty channel budgets tab with the daily cap and the sum allocated; side tab labels wrap instead of overflowing
  - Do: contracts/web-app.md `/settings`.
  - Verify: tests/web/test_settings.py, web unit tests.
  - Evidence (2026-12-06): typecheck, lint and web unit tests clean; on the running stack no element overflowed at 1024 px or 375 px on the settings and setup pages, and `/settings/providers` opened the Providers tab. tests/web/test_settings.py not run yet.

---

## Phase 12: One time zone (Operator decision 2026-12-06)

**Checkpoint**: the `timezone` setting on the web Settings page is the only time zone; containers run
in UTC and nothing depends on their clock's zone.

- [ ] T149 Make `settings.timezone` the one time zone: db/migrations/20261206000022_one_timezone.sql (`local_now()`, `schedule_runs`, `claim_daily_run()`); 5-minute ticks with claims in workflows/ops/ops-auth-health.json (05:00) and ops-daily-summary (scripts/wfgen/stages_m5.py, 23:55); no instance time zone check in workflows/main/main-daily-plan.json (its date as text); scripts/backup-loop.sh takes BACKUP_TIME in the setting; docker-compose.yml runs every container and n8n in UTC; `.env.example` and scripts/init-env.sh drop TZ and GENERIC_TIMEZONE; web times in the setting (web/src/lib/format.ts, web/src/server/db.ts; calendar dates stay text); Postgres started with `timezone=UTC` and `log_timezone=UTC` in docker-compose.yml (an older data directory said America/Chicago); the scheduled-video email in workflows/stage/stage-publish.json (scripts/wfgen/stages_m6.py) shows the time in the setting; tests/lint/test_compose_config.py checks every container and Postgres run in UTC
  - Do: FR-1718; plan.md, data-model.md, research.md, quickstart.md.
  - Verify: tests/db/test_timezone.py, tests/e2e/test_scheduling.py, web/tests/format.test.ts, tests/lint.
  - Evidence (2026-12-06): migration applied; local_now() and claim_daily_run() checked in a rolled-back transaction (offset 14 h for Etc/GMT-14, one claim per job and day, none before the time or while unset); web unit tests passed (110); lint tests passed (65); workflow lint clean; stack recreated with n8n in UTC and every service healthy; the web showed event times in America/Chicago; the production tick created the 2026-12-06 plan (no eligible channels) and ops-auth-health claimed its local day once (23:43 Chicago). tests/db/test_timezone.py and tests/e2e/test_scheduling.py not run yet.
  - Also fixed: main-daily-plan refused every plan with "date must be YYYY-MM-DD" (budget_today() reached n8n as a date object from main-production-tick and from its own Load), so no daily plan had been made.
- [ ] T150 Web look: red logo without the "Operator console" line (web/src/components/brand.tsx, `--brand` in globals.css); form fields in the shadcn admin style (2026-12-07): transparent with a thin input-coloured border and a faint shadow, the border and a 1px ring in the theme colour on focus; checkboxes and radios drawn as bordered boxes and circles that fill with the theme colour (web/src/components/ui/input.tsx); channel name radios use the same control (web/src/components/channel-name-picker.tsx); Settings providers split into one tab per capability under a Providers group (web/src/components/provider-settings.tsx, settings-tabs.tsx group headings, settings-form.tsx grid layout); an approved niche shows only its approved channel name, the other suggestions and Suggest more names folded into Change the name (web/src/app/niches/[id]/page.tsx; tests/web/test_niches.py test_approved_niche_page_shows_only_the_approved_channel_name, not run)
  - Verify: web unit tests, a look at the settings, niche and review pages in both themes.
  - Evidence (2026-12-06): typecheck and lint clean; settings (general, providers) checked in the dark and light themes, focus visible. Visual review by the Operator pending.


## Phase 13: Lower AI cost (Operator decision 2026-12-07)

**Checkpoint**: web research runs on Claude Sonnet 5.5 and extraction on Claude Haiku 5.5; discovery
searches at most 3 times and skips candidates that mean the same as a known niche; research reuses the
channel's earlier research on similar topics; short answers reserve a small output budget.

- [ ] T151 Lower the AI cost of discovery and research: db/migrations/20261207000023_cost_routes_research_memory.sql (Sonnet 5.5 and Haiku 5.5 prices, web_research on Sonnet 5.5, llm route `extract`, `niches.embedding`, `research_memory()`, prompt research/notes v2); prompts/research/notes.v2.md; workflows/cap/cap-web-research.json (`known_sources`, cited ones kept as reused); workflows/stage/stage-research.json (reuse, 2 searches, extract route); workflows/main/main-niche-discovery.json (3 searches, extract route, name embeddings and the same-meaning check); smaller output budgets in scripts/wfgen/niche_names.py (4,000) and workflows/stage/stage-topic-select.json (duplicate judge 2,000)
  - Do: FR-111, FR-112, FR-1410; contracts/capabilities.md, contracts/artifacts.md, data-model.md, plan.md, research.md (R6, R10), prompts/README.md.
  - Verify: tests/db/test_research_memory.py; tests/e2e/test_caps_text.py (known sources); tests/e2e/test_niche_discovery.py (same-meaning candidate dropped); tests/lint.
  - Evidence (2026-12-07): baseline from the live run nd-20261206-202930-05de5f: $0.78 (web research $0.62 with 115k input tokens and 5 searches, evaluation $0.11, extraction $0.05).
  - Evidence (2026-12-07): migration applied on the stack (web_research on claude-sonnet-5-5, llm route extract on claude-haiku-5-5, both priced; research/notes v2; research_memory() answers); workflows imported; on a fresh test stack tests/db/test_research_memory.py, tests/db/test_embeddings.py, tests/e2e/test_niche_discovery.py and the cap-web-research tests in tests/e2e/test_caps_text.py passed (34); test stack removed; workflow lint clean; tests/lint passed (66).
  - Not yet verified: stage-research reusing earlier research end to end (needs two researched videos on one channel with topic embeddings), and any live call on the new models (no paid run made). Live reuse and the same-meaning check need an active embedding provider.
---

- [ ] T152 Register a niche's channel from its page: web/src/app/niches/[id]/page.tsx ("Register the channel (n8n form)" for an approved niche with a chosen name and no channel); web/src/server/queries/channels.ts (`onboardingFormUrl` with the niche, name and slug as query parameters); workflows/ui/ui-channel-onboarding.json (hidden field `niche`, Approved niches filtered by it, Niche from link? skips the Choose niche page).
  - Do: FR-209; contracts/review-webhooks.md (Forms kept in n8n), contracts/web-app.md (/niches/[id]).
  - Verify: web/tests/channels.test.ts; tests/web/test_niches.py (test_approved_niche_page_shows_only_the_approved_channel_name, link); the form opened from the link shows the name and slug and registers the channel without the niche page.

- [ ] T153 n8n form pages in the web theme (2026-12-07): workflows/ui/form-theme.css (black primary on white cards, Geist fallbacks, the red YouTube Automation mark, dark with the system; long forms in three columns from 900px so Register a channel fits a 1024×768 screen without scrolling) copied into every Form Trigger and Form node by scripts/apply-form-theme.py (options.customCss)
  - Do: contracts/review-webhooks.md (Forms kept in n8n); edit the CSS file, never a node's CSS.
  - Verify: tests/lint/test_scripts.py (test_every_form_page_uses_the_form_theme); the live forms at /form/channel-onboarding and /form/channel-verify.
  - Evidence (2026-12-07): the pages rendered with n8n 3.4.2's own templates and sanitizer at 1280×800, 1024×768 (no scrolling), 375 px and in dark mode; workflow imported and published on the stack; tests/lint passed.
  - Not yet verified: the live form pages in a browser (they need the form login).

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

- [ ] T156 Periods up to three years and date and time ranges (FR-1702, FR-1714, FR-1716, FR-1412; Operator decisions 2026-12-07): web/src/lib/charts.ts (`RANGES` 7, 30, 90, 365, 1095; `rangeLabel`, `rangePhrase`, `rangeParam`; grains hour, day, week, month: `grainFor`, `bucketStart`, `bucketRange`, `bucketTick`, `bucketName`), web/src/lib/period.ts (`dateTimeParam`, `periodChoice`, `periodQuery`, `periodGrain`, `withQuery`; at most 1,097 days), web/src/server/queries/period.ts (`resolvePeriod` in the production timezone, `bucketSql`), web/src/components/range-picker.tsx (presets and Custom tabs; From / To only for Custom), web/src/components/filter-form.tsx (`PeriodField`: Period dropdown with Custom range…), web/src/components/charts.tsx (axis, readout and table by bucket), web/src/server/queries/trends.ts (by timestamps; `periodSummary` shared with the Overview), web/src/app/trends/page.tsx, web/src/app/page.tsx (period totals), web/src/server/queries/usage.ts, web/src/app/usage/page.tsx, web/src/server/queries/events.ts, web/src/app/events/page.tsx (Period, From, To)
  - Do: contracts/web-app.md (/, /trends, /usage, /events; Periods), docs/runbooks/web-app.md.
  - Verify: web/tests/charts.test.ts, web/tests/period.test.ts; tests/web/test_admin.py (`test_trends_reach_back_three_years_by_month`, `test_overview_totals_follow_the_period`, `test_event_log_period_filter`, `test_a_date_and_time_range_filters_trends_overview_and_events`, `test_an_unusable_range_says_why`); tests/web/test_usage.py (`test_usage_ranges_reach_three_years`).
  - Evidence (2026-12-07): web typecheck, lint and web/tests (131) passed; the week and month bucket queries run on the stack database (weeks start Monday, as in `bucketStart`); every stored cost entry's budget day equals its reservation date in the production timezone, so presets by timestamp count the same entries as by budget day.
  - Stack (2026-12-07, web rebuilt): /trends with From/To over 3 days charts per hour, over 37 days per day, 3 years per month; 2026-12-06 14:00–14:59 (America/Chicago) on /trends and /usage shows the discovery run, $0.78; /?from=&to= shows period totals; a start after the end, a missing end and a 7-year range are refused with the reason.
  - Not yet verified: the Python web tests above (not run).

- [ ] T157 Numbered pages and filter forms (FR-1716; Operator decision 2026-12-07): web/src/components/filter-form.tsx (`FilterForm` keyed by the query string, so Clear empties every field), web/src/components/ui/filters.tsx, web/src/components/pager.tsx (first, previous, page numbers, next, last; rows X–Y of N), web/src/lib/format.ts (`pageWindow`; `pageParam` up to 100,000), list queries returning rows and a total: web/src/server/queries/events.ts, status.ts (`listVideos`, which also no longer skips the 51st video of each page), content.ts (`listTopics`), niches.ts (`listNiches`, `reviewQueue` totals), usage.ts (runs, 50 per page); pages web/src/app/{events,videos,topics,niches,review,usage}/page.tsx
  - Do: contracts/web-app.md (Pages, /review, /videos, /topics), docs/runbooks/web-app.md.
  - Verify: web/tests/period.test.ts (`pageWindow`, `pageParam`); tests/web/test_admin.py (`test_events_pages_are_numbered_with_a_total`, `test_event_log_filters_and_pages`).
  - Evidence (2026-12-07): web typecheck, lint and web/tests passed.
  - Stack (2026-12-07): /events shows "1–50 of 366 events" over 8 numbered pages, page 3 "101–150"; /events with From/To for 2026-12-07 lists 5 events; /videos, /topics, /niches, /review and /usage answer 200.
  - Stack (2026-12-07, after the layout pass): Clear on /events (after a custom range, level and text) and on /videos (status, format, stopped only) leaves every field empty and the full list; /events Period → Custom range… shows From and To and filters by them; the Overview Custom tab opens From / To with the period shown; the Overview totals are one row of figures and Run niche discovery sits in the header.
  - Not yet verified: the Python web tests above (not run).

- [ ] T159 One per-channel table on the Overview (FR-1702, FR-1714, FR-1406; Operator decision 2026-12-07): web/src/app/page.tsx (Spend by channel removed; the Totals for the period table lists every channel with status, period figures, its own budget and what is left of it now), web/src/server/queries/trends.ts (`periodSummary` rows carry id, slug, status), web/src/server/queries/overview.ts (channel budgets without the day's video count)
- [ ] T161 Overview redesign (FR-1702; Operator decision 2026-12-07): web/src/app/page.tsx (no Run niche discovery button; headline cards for awaiting review, needing attention, pending decisions and active channels; today's production with a status bar beside the daily budget meter; recent publications beside the 10 latest events), web/src/components/overview.tsx (Panel, StatusBar, BudgetMeter), web/src/components/status-badge.tsx (`statusTone`), web/src/server/queries/overview.ts (system channel not named on events); tests/web/test_pages.py, web/tests/overview.test.tsx
  - Do: contracts/web-app.md (/), spec.md (FR-1714), docs/runbooks/web-app.md.
  - Verify: tests/web/test_pages.py (`test_overview_counts_equal_direct_sql`).
  - Not yet verified: tests/web/test_pages.py (not run).

- [ ] T160 Channel workflow from the niche page and Force change name (FR-209, FR-210; Operator decision 2026-12-07): db/migrations/20261207000026_channel_workflow.sql (niche `adapter_*` columns; `niche_channel_name_problem(.., force)` locks the name once the workflow or channel exists; `channel_workflow_plan()`, `record_channel_workflow()`; backfill from script-made channels), docker-compose.yml (n8n public API on, Swagger UI off), scripts/setup-credentials.sh (`n8n-api`: scoped owner API key), scripts/wfgen/channel_adapter.py → workflows/ui/ui-channel-adapter.json (credential, workflow from the embedded template, publish, record, archive the old one; undo on failure; `channel_workflow_failed`), workflows/ui/ui-review-decision.json (`create_channel_workflow`, `force_channel_name`; Name?/Suggest? replaced by the Route? switch), workflows/ui/ui-channel-onboarding.json (Adapter workflow ID defaults to the niche's; `credential_ref` from the niche), web/src/app/niches/[id]/page.tsx (Channel section: Create workflow / Workflow created, locked name, Force change name…, Register only once the workflow exists), web/src/components/channel-name-form.tsx (`force`), web/src/server/schemas.ts, web/src/server/queries/niches.ts, web/src/server/queries/channels.ts (`n8nUrl`, workflow ID in the form link).
  - Do: spec.md (decision, FR-209, FR-210), data-model.md, contracts/review-webhooks.md, contracts/web-app.md (/niches), plan.md (D15), docs/runbooks/channel-onboarding.md, installation.md (`n8n-api`), web-app.md.
  - Verify: tests/db/test_channel_workflow.py, tests/web/test_niches.py (channel workflow tests), tests/lint/test_channel_adapter_flow.py, web/tests/schemas.test.ts, web/tests/channels.test.ts.
  - Not yet verified: tests/web/test_niches.py (not run).

- [x] T158 Links to n8n open in a new tab (FR-1716; Operator request 2026-12-07): web/src/app/channels/page.tsx (Register channel), web/src/app/niches/[id]/page.tsx (Register the channel); execution links (web/src/components/execution-link.tsx) and the Setup n8n check already did.
  - Do: contracts/web-app.md (Links to n8n).
  - Evidence (2026-12-07): on the stack both register buttons carry `target="_blank"` and `rel="noreferrer noopener"`; web typecheck and lint passed.

- [ ] T162 Accounts with per-task permissions (FR-1719, AC-1708; Operator decision 2026-12-07; plan D13 amended): db/migrations/20261207000027_web_users.sql (`web_users`, `web_user_sign_up()`, `web_user_update()`), scripts/wfgen/users.py → workflows/ui/ui-users.json (sign_up / update; no execution data kept), web/src/lib/permissions.ts (8 task permissions, `permissionFor`, `roleLabel`), web/src/server/session.ts (`sub` per account, v1 cookies read as the Operator, sign-out per account), web/src/server/auth.ts (`checkLogin`, `currentViewer`, `refuseUnless`), web/src/server/forward.ts (403 `forbidden` before n8n), web/src/proxy.ts (disabled accounts signed out), web/src/server/account-schemas.ts, web/src/server/queries/users.ts, web/src/app/api/{signup,users,login,logout}/route.ts, web/src/app/{signup,users}/, web/src/components/{viewer,user-access,user-menu,nav}.tsx, and write controls hidden or read only without the permission (action-button, decision-buttons, video-decision, suggest-names-button, channel-name-form, operations-controls, video-table, settings-form, the Register links on /channels and /niches/[id])
  - Do: spec.md (decision, FR-1719, BR-1702, AC-1708, Assumptions, Out of Scope, Key Entities), plan.md (D13), data-model.md, contracts/web-app.md, contracts/review-webhooks.md (`ui-users`), docs/runbooks/web-app.md.
  - Verify: web/tests/accounts.test.ts, web/tests/auth.test.ts, web/tests/nav.test.tsx; tests/web/test_accounts.py.
  - Evidence (2026-12-07): web typecheck, lint and web/tests (150) passed; tests/lint passed. Stack: migration 27 applied after a backup (`ytauto_web` may SELECT `web_users`, not INSERT); `ui-users` imported and published; a new sign-up got 201 with no permissions, read all 13 pages (200; /users 404), saw its name and "Viewer (read only)" in the sidebar, no write buttons and read-only settings, and got 403 `forbidden` on discovery, channel names, Create workflow, Produce now, a niche decision, settings, operations and /api/users; sign-out and sign-in again worked; the web log holds no password or hash. The throwaway account was deleted afterwards.
  - Not yet verified: the Operator's side on the stack (Users page, granting a task, disabling an account; covered only by web/tests/accounts.test.ts) and tests/web/test_accounts.py (not run).

## Dependencies & Execution Order

### Milestone dependencies

```text
M1 Local foundation
 └─► M2 Channel & storage setup
      ├─► W1 Foundation (T111 done → T112–T116, T127)
      │    └─► W2 Integration (T117, T118, T128, T125)
      │         └─► W3 pages on existing data (T119, T120, T122, T123)
      │              needed by T046, T121 (M3), T088 (M6), T126 (M7); W4 tests T124, T129 (M6)
      └─► M3 Niche discovery & scheduling  (caps + orchestration engine)
           └─► M4 AI video production
                └─► M5 Rendering & archival      ← US2 complete (MVP production)
                     └─► M6 Approval & publishing ← US3 complete (MVP end to end)
                          └─► M7 Reliability & final testing
```

- Budget functions exist from M2 (T021) and are enforced by capabilities from M3 (T039–T040),
  so no real-provider call can bypass the budget; M7 completes Operator-facing budget handling.
- `int-notify` (T025) and `ops-error-handler` (T026) arrive in M2 because every later workflow
  depends on them; M7 adds de-duplication and housekeeping.
- Renderer media utilities (T058–T061) are in M4 because voiceover, captions, and thumbnails need
  them; full rendering is M5.

### Web milestone map

| Web milestone | Tasks | Where | Requires from the pipeline |
| ------------- | ----- | ----- | -------------------------- |
| W1 Next.js foundation | T111 ✔, T112, T113, T114, T115, T116, T127 | Phase 2W | M2 (done) |
| W2 Application integration | T117, T118, T128, T125 | Phase 2W | — |
| W3 UI functionality | T119 overview + budget, T120 monitoring/history, T122 preview, T123 topics/scripts/storyboards | Phase 2W | — (fixture data) |
| | T046 niche review, T121 channel management | M3 | T047, T055 |
| | T088 video, caption, thumbnail review + decision (private upload vs public publishing) | M6 | T084, T089 |
| | T126 settings, budget, providers | M7 | T095 |
| W4 Integration testing | T124 review flow, T129 connectivity / n8n / isolation / approvals / status / regression | M6 | T089–T093 |
| W5 Admin dashboard | T130–T137 operations controls, trends, bulk recovery, admin layout | Phase 8 | M7 (T098, T103) |

### User story completion

| Story | Completed by | Independent test |
| ----- | ------------ | ---------------- |
| US1 Install and run locally (P1) | T014, T104, T108 | Fresh install healthy; restart keeps data; restore from backup |
| US2 Produce a review-ready video (P1) | T087 | One Short and one long-form to `ready_for_review` with complete Drive folder |
| US3 Review, approve, publish (P1) | T093 | Approve → private upload → chosen visibility; reject/change never published |
| US4 Budget (P2) | T096 | Low cap blocks paid steps; ledger and reports reconcile |
| US5 Failure recovery (P2) | T101, T102 | Kill mid-stage → resume without re-billing; no duplicate uploads |
| US6 Daily multi-channel production (P2) | T056, T093 (wrong-channel), T106 | Exactly 3 slots across channels; isolation holds |
| US7 Niche discovery and channel setup (P3) | T037, T048 | Ranked niches with evidence; approval gates activation; onboarding verified |
| US8 Local web application (P2) | T117–T120, T124, T126, T129 | Signed-out requests refused; web decision produces the same records as the n8n path; history matches the database |

### Within each milestone

- Migrations before workflows that use their tables.
- Templates (T027) before stage and integration workflows.
- Capabilities before the stages that call them; stages before their milestone test task.
- A milestone's test task closes the milestone.

## Parallel Opportunities

- **M1**: T002, T003, T006, T009, T011 in parallel after T001; T010 and T015 after T008.
- **M2**: T024 and T028 in parallel; T036 (runbook) alongside T037.
- **W1–W3**: T112, T113, T114 in parallel (T111 done); T127 alongside T113–T116; after T128,
  T119, T120, T122 in parallel; T125 alongside W3. Phase 2W can run alongside M3 back-end work
  (T038–T045, T049–T054); T046 and T121 need both.
- **M3**: T038, T043, T044, T052 in parallel; niche discovery (T043–T048) and scheduling
  (T049–T056) can proceed in parallel once T039–T042 are done.
- **M4**: T057–T061 and T067 in parallel; T063, T064, T065 in parallel after T039; T075 and T076
  can run alongside T071–T074.
- **M5**: renderer work (T078–T081) in parallel with nothing else blocked except T082.
- **M7**: T097, T103, T105 in parallel with budget and resilience tasks.

### Parallel example: Milestone 4

```bash
Task: "T058 Implement renderer /probe and /image-check in renderer/app/probe.py"
Task: "T059 Implement renderer /audio/concat in renderer/app/audio.py"
Task: "T060 Implement renderer /captions in renderer/app/captions.py"
Task: "T061 Implement renderer /thumbnail in renderer/app/thumbnail.py"
Task: "T067 Write script, storyboard, thumbnail, metadata prompts in prompts/"
```

### Parallel example: Milestone 3

```bash
Task: "T043 Build public YouTube research access in workflows/int/int-youtube-research.json"
Task: "T044 Write niche discovery prompts in prompts/niche/"
Task: "T052 Write topic and research prompts in prompts/topic/ and prompts/research/"
```

## Implementation Strategy

### MVP first: a working pipeline on mock providers

1. M1 → M2 → M3 → M4 → M5: stop at T087 and validate US2 (a review-ready Short and long-form
   with zero AI spend).
2. M6: stop at T093 and validate US3 (approval and private publishing with the mock adapter).
   This is the end-to-end MVP.
3. M7: harden (budget handling, retries, notifications, backups), then T109 runs the same flow
   with real providers on a private test channel.

### Incremental delivery

- After M2: channels can be onboarded and verified.
- After W: the Operator signs in to the web application and sees the overview and history.
- After M3: niche recommendations can be reviewed; daily plans and topic research run.
- After M5: daily review-ready videos (with real providers, once pricing is entered).
- After M6: approved videos publish.
- After M7: unattended daily operation with backups and recovery.

### Deferred (not in this task list, per spec Open Questions)

Background music, approving from a phone, automatic refill of failed slots, intermediate-file
deletion policy beyond `/work` cleanup, and additional languages beyond per-channel settings.

## Requirements Coverage

| Spec feature | Tasks |
| ------------ | ----- |
| F1 Niche discovery and topic research (FR-101–112) | T041, T043–T045, T048, T052–T054, T151 |
| F2 Multiple channels (FR-201–209) | T018, T032–T037, T055, T142–T145, T148, T152, T153 |
| F3 Daily scheduling (FR-301–307) | T049, T051, T053, T055, T056 |
| F4 Shorts and long-form (FR-401–404) | T019, T050, T067, T079, T083 |
| F5 Script and storyboard (FR-501–506) | T028, T067–T070 |
| F6 Images and clips (FR-601–605) | T063, T064, T066, T071, T072 |
| F7 Voiceover and captions (FR-701–705) | T059, T060, T065, T066, T073, T074 |
| F8 Thumbnail and metadata (FR-801–805) | T061, T075, T076 |
| F9 Rendering (FR-901–906) | T006, T007, T078–T082, T100 |
| F10 Quality validation (FR-1001–1006) | T058, T083, T087 |
| F11 Drive organization (FR-1101–1106) | T029–T031, T035, T084, T085 |
| F12 Human approval (FR-1201–1207) | T046, T047, T086–T089, T091, T093, T100, T124 |
| F13 Upload and publishing (FR-1301–1307) | T033, T090–T093, T102 |
| F14 Budget and cost (FR-1401–1412) | T021, T022, T039, T084, T085, T094–T097, T151, T154, T155, T156 |
| F15 Local Docker (FR-1501–1508) | T001–T015, T103–T105, T108 |
| F16 Failure handling (FR-1601–1607) | T024, T026, T050, T051, T098–T102 |
| F17 Web application (FR-1701–1719) | T111–T137, T146, T147, T149, T046, T047, T088, T089, T092, T095, T154, T155, T156, T157, T162 |
| Success criteria SC-001–SC-012 | T014, T066, T085, T093, T096, T101, T102, T106, T109 |

## Story approval (2026-12-09, FR-1722–FR-1727)

- [x] S1 Migrations for `story_review`, the approval columns, `story_action()` and `daily_plan_enabled`
- [x] S2 `ui-stories` workflow; tick runs the daily plan only when enabled; script check counts rewrites since a change request
- [x] S3 Web: Stories list and story page, create / approve / request changes / reject, navigation, statuses
- [x] S4 Database and web unit tests
- [ ] S5 Run the end-to-end and web stack tests (`scripts/run-tests.sh`) and check the pages in a browser

## Notes

- [P] tasks touch different files and have no unfinished dependencies.
- Story labels map tasks to spec.md user stories for traceability.
- Commit after each task; export workflows before committing.
- No task creates real credentials, channel IDs, or provider prices; those come from the Operator.
- Stop at each milestone checkpoint and run `scripts/run-tests.sh`.
