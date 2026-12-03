---

description: "Task list for the end-to-end AI YouTube production and publishing automation"
---

# Tasks: End-to-End AI YouTube Production and Publishing Automation

**Input**: Design documents from `specs/001-youtube-automation-pipeline/` — [spec.md](spec.md),
[plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/](contracts/), [quickstart.md](quickstart.md); constitution v1.0.0.

**Prerequisites**: plan.md and spec.md (required); all other design documents are available.

**Tests**: Included. The constitution (XI) and the spec (FR-1508, acceptance criteria) require
automated tests for critical workflows; each task carries its own validation requirement.

**Organization**: Phases follow the seven milestones requested for implementation. Inside each
milestone, tasks carry a user-story label from spec.md so coverage stays traceable:
US1 install and run locally · US2 produce a review-ready video · US3 review, approve, publish ·
US4 budget · US5 failure recovery · US6 daily multi-channel scheduling · US7 niche discovery and
channel setup. Shared infrastructure tasks have no story label.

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
`prompts/`, `renderer/`, `fixtures/`, `scripts/`, `tests/`, `docs/runbooks/`.

---

## Phase 1: Milestone 1 — Local foundation

**Purpose**: Repository structure, Docker Compose, n8n, PostgreSQL, environment configuration,
secrets handling, logging, and health checks.

**Checkpoint**: `docker compose up -d` brings postgres, n8n, and renderer to healthy; services
restart automatically; nothing but n8n is published, and only on `127.0.0.1`.

- [ ] T001 Create the repository layout from plan.md "Project Structure" with `.gitkeep` files and extend `.gitignore` in /.gitignore
  - Depends: none
  - Files: `db/{init,migrations,seeds}/`, `workflows/{main,stage,cap,int,ui,ops,templates,test}/`, `prompts/`, `renderer/{app,fonts,tests}/`, `fixtures/`, `scripts/`, `tests/{db,e2e,lint,smoke}/`, `docs/runbooks/`, `.gitignore`
  - Do: create directories; ignore `.env`, `backups/`, `work/`, `__pycache__/`, `.venv/`, `.pytest_cache/`; keep the existing `.DS_Store` rule.
  - Verify: `git status` shows only intended new paths; `git check-ignore .env backups/x` reports both ignored.
  - Done: layout matches plan.md; committed.

- [ ] T002 [P] Write the environment template with every variable and placeholder values in /.env.example
  - Depends: T001
  - Files: `.env.example`
  - Do: variables for `N8N_ENCRYPTION_KEY`, Postgres superuser and two app roles (`n8n`, `ytauto`) with passwords, database names, `TZ`, `GENERIC_TIMEZONE`, n8n host/port bound to `127.0.0.1`, execution pruning (`EXECUTIONS_DATA_PRUNE=true`, 14-day max age), `N8N_DEFAULT_BINARY_DATA_MODE=filesystem`, `N8N_BLOCK_ENV_ACCESS_IN_NODE=true`, `N8N_RESTRICT_FILE_ACCESS_TO=/work;/data/prompts;/data/fixtures`, concurrency limit 4, backup time and retention; each with a one-line comment. No provider keys (those live in n8n credentials, research R4/R6).
  - Verify: gitleaks finds nothing; every variable used by later compose files exists here (re-checked in T013).
  - Done: file committed; no real secret values.

- [ ] T003 [P] Create the PostgreSQL first-start script that creates databases `n8n` and `ytauto` with separate least-privilege roles in db/init/01-create-databases.sh
  - Depends: T001
  - Files: `db/init/01-create-databases.sh`
  - Do: create roles from env vars; each role owns only its database; enable `pg_trgm` in `ytauto`; idempotent guards.
  - Verify: on a fresh volume, `psql` as the `ytauto` role cannot connect to `n8n` and vice versa.
  - Done: both databases exist after first start.

- [ ] T004 Define the `postgres` service, networks (`backend` internal, `egress`), named volumes, and a shared logging anchor (json-file, 10 MB × 5) in docker-compose.yml
  - Depends: T001, T002, T003
  - Files: `docker-compose.yml`
  - Do: pinned `postgres:17.x` tag; `pgdata` volume; `db/init` mounted read-only; `pg_isready` health check; `restart: unless-stopped`; 1 GB memory limit; no published ports; `backend` network only.
  - Verify: `docker compose config` valid; `docker compose up -d postgres` becomes healthy; `docker port` shows nothing.
  - Done: postgres healthy with both databases.

- [ ] T005 Add the one-shot `migrate` service (pinned dbmate image) and the first migration enabling extensions in docker-compose.yml and db/migrations/20261202000001_extensions.sql
  - Depends: T004
  - Files: `docker-compose.yml`, `db/migrations/20261202000001_extensions.sql`
  - Do: dbmate runs `up` against `ytauto` after postgres is healthy; migration enables `pg_trgm` (if not done in init) and records in `schema_migrations`; `migrate` on `backend` only.
  - Verify: `docker compose run --rm migrate` exits 0 twice in a row (idempotent); `schema_migrations` has one row.
  - Done: migration path works end to end.

- [ ] T006 [P] Create the renderer service skeleton with a `/health` endpoint reporting FFmpeg version in renderer/Dockerfile, renderer/requirements.txt, renderer/app/main.py
  - Depends: T001
  - Files: `renderer/Dockerfile`, `renderer/requirements.txt`, `renderer/app/main.py`, `renderer/tests/test_health.py`
  - Do: `python:3.12-slim` base with Debian `ffmpeg` and an open-licence font package; FastAPI + uvicorn on port 8080; non-root user; `/work` as the only writable data path.
  - Verify: pytest `test_health.py` passes in the container; `/health` returns `status: ok` and an FFmpeg version string ([contracts/renderer-api.yaml](contracts/renderer-api.yaml) `/health`).
  - Done: image builds on arm64 and amd64.

- [ ] T007 Add the `renderer` service (backend network only, `work` volume, health check, 3 CPUs / 4 GB limits) in docker-compose.yml
  - Depends: T004, T006
  - Files: `docker-compose.yml`
  - Do: build from `./renderer`; `restart: unless-stopped`; logging anchor; no published ports; no `egress` network.
  - Verify: service healthy; `docker compose exec renderer python -c "import urllib.request; urllib.request.urlopen('https://example.com', timeout=5)"` fails (no internet).
  - Done: renderer healthy and isolated.

- [ ] T008 Add the `n8n` service (pinned tag, env from T002, `127.0.0.1:5678`, volumes `n8n_data`, `work`, `./prompts:ro`, `./fixtures:ro`, networks backend + egress) in docker-compose.yml
  - Depends: T004, T005
  - Files: `docker-compose.yml`
  - Do: `DB_TYPE=postgresdb` with the `n8n` database and role; depends on postgres healthy and migrate completed; `/healthz` health check; 2 GB limit; `restart: unless-stopped`; owner account created at first login (documented in T015).
  - Verify: `curl -s http://127.0.0.1:5678/healthz` ok; port not reachable on the LAN address; `docker compose restart n8n` returns to healthy with workflows intact.
  - Done: n8n healthy, login required.

- [ ] T009 [P] Add secret scanning: gitleaks configuration and a pre-commit hook installer in .gitleaks.toml, .githooks/pre-commit, scripts/install-git-hooks.sh
  - Depends: T001
  - Files: `.gitleaks.toml`, `.githooks/pre-commit`, `scripts/install-git-hooks.sh`
  - Do: hook runs `gitleaks protect --staged`; allowlist only `.env.example` placeholders and fixtures; installer sets `core.hooksPath`.
  - Verify: staging a file with a fake key pattern blocks the commit; a clean commit passes.
  - Done: hook active after running the installer (constitution III).

- [ ] T010 [P] Create workflow import/export scripts that keep stable workflow IDs and folder layout in scripts/import-workflows.sh and scripts/export-workflows.sh
  - Depends: T008
  - Files: `scripts/import-workflows.sh`, `scripts/export-workflows.sh`
  - Do: use the n8n CLI inside the container (`import:workflow --separate`, `export:workflow --separate`); map workflows to `workflows/<prefix>/` by name prefix; strip volatile fields (timestamps, execution data); never export credentials; `--project ytauto-test` option for the test stack; skip `workflows/test/` unless `--with-tests`.
  - Verify: export → import into an empty n8n → export again produces no diff.
  - Done: round-trip is lossless.

- [ ] T011 [P] Implement the workflow linter enforcing constitution I/III rules in scripts/check_workflows.py with tests in tests/lint/test_check_workflows.py
  - Depends: T001
  - Files: `scripts/check_workflows.py`, `tests/lint/test_check_workflows.py`, `tests/lint/fixtures/*.json`
  - Do: fail when a workflow has > 40 nodes, a Code node > 100 lines or using `fetch`/`$http`/`require('http')`/`child_process`, no Error Workflow setting (except `int-`, `cap-`, `test-` called sub-workflows that propagate errors), no description, a name without an allowed prefix (`main-`, `stage-`, `cap-`, `int-`, `ui-`, `ops-`, `test-`), or secret-like strings.
  - Verify: one passing and one failing fixture per rule.
  - Done: linter exits non-zero on any violation; tests pass.

- [ ] T012 Create the test-stack override (project `ytauto-test`, port 5679, separate volumes, test seeds forcing mock providers and mock Drive/YouTube modes) in docker-compose.test.yml
  - Depends: T007, T008
  - Files: `docker-compose.test.yml`, `db/seeds/test/01-mock-mode.sql` (applied by the test runner)
  - Do: separate volume names; `GENERIC_TIMEZONE` fixed for deterministic tests; no SMTP (notifications recorded as events only); `fixtures/` mounted.
  - Verify: production and test stacks run at the same time without sharing volumes or ports.
  - Done: test stack comes up healthy.

- [ ] T013 Create the single test entry point running lint, gitleaks, pytest suites, and the test stack in scripts/run-tests.sh
  - Depends: T009, T011, T012
  - Files: `scripts/run-tests.sh`, `tests/requirements.txt`, `tests/conftest.py`
  - Do: steps in order with clear failure output; creates a Python venv; brings the test stack up and down; checks `.env.example` contains every variable referenced in compose files.
  - Verify: runs green on the current repository (lint has no workflows yet).
  - Done: one command runs every automated check.

- [ ] T014 Add stack smoke tests for health, restart policy, published ports, and log rotation in tests/smoke/test_stack_health.py
  - Depends: T007, T008, T013
  - Files: `tests/smoke/test_stack_health.py`
  - Do: assert all long-running services healthy, `restart: unless-stopped`, logging anchor applied, only `127.0.0.1:5678` published; restart the stack and assert healthy within 10 minutes (SC-006).
  - Verify: test passes on the test stack.
  - Done: spec US1 scenarios 1–2 covered by automation.

- [ ] T015 [P] Write the first installation and startup/shutdown runbooks in docs/runbooks/installation.md and docs/runbooks/startup-shutdown.md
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

- [ ] T016 Create all enum types in db/migrations/20261202000002_enums.sql
  - Depends: T005
  - Files: `db/migrations/20261202000002_enums.sql`
  - Do: the 13 enum types exactly as listed in data-model.md "Enum types" (`niche_status`, `channel_status`, `video_format`, `video_status`, `stage_name`, `stage_status`, `topic_status`, `visual_type`, `approval_subject`, `approval_decision`, `publication_status`, `cost_status`, `event_level`); shared `set_updated_at()` trigger function.
  - Verify: migration up and down on an empty database.
  - Done: types present.

- [ ] T017 Create configuration tables in db/migrations/20261202000003_config.sql
  - Depends: T016
  - Files: `db/migrations/20261202000003_config.sql`
  - Do: tables per data-model.md: `settings.key`, `settings.value` (per-key CHECKs); `provider_configs.capability`, `provider_configs.route`, `provider_configs.channel_id` (FK added in T018), `provider_configs.provider`, `provider_configs.model`, `provider_configs.params`, `provider_configs.is_active` (partial unique active per capability/route/channel), `provider_configs.fallback_for`; `provider_pricing.provider`, `provider_pricing.model`, `provider_pricing.unit`, `provider_pricing.usd_per_unit`, `provider_pricing.effective_from`; `provider_quotas.provider`, `provider_quotas.bucket`, `provider_quotas.method`, `provider_quotas.unit_cost`, `provider_quotas.daily_limit`, `provider_quotas.reset_timezone`; `quota_usage.provider`, `quota_usage.bucket`, `quota_usage.usage_date`, `quota_usage.units_used`.
  - Verify: constraint tests in T023 (negative price, duplicate active config rejected).
  - Done: migration applies cleanly.

- [ ] T018 Create discovery and channel tables, the reserved `_global` channel row, and the allocation trigger in db/migrations/20261202000004_channels.sql
  - Depends: T017
  - Files: `db/migrations/20261202000004_channels.sql`
  - Do: per data-model.md: `niches.name`, `niches.status`, `niches.scores` (five criteria CHECK), `niches.overall_score`, `niches.risk_flags`, `niches.content_pillars` (3–7 items), `niches.example_topics` (≥ 3), `niches.discovery_run_key`, `niches.approved_at`; `niche_evidence.niche_id`, `niche_evidence.url`, `niche_evidence.title`, `niche_evidence.summary`, `niche_evidence.source_type`, `niche_evidence.metrics`, `niche_evidence.retrieved_at`; `channels.slug`, `channels.display_name`, `channels.status`, `channels.niche_id`, `channels.youtube_channel_id`, `channels.adapter_workflow_id`, `channels.credential_ref`, `channels.language`, `channels.voice`, `channels.branding`, `channels.made_for_kids`, `channels.allowed_formats`, `channels.allocation_weight`, `channels.daily_budget_usd` (sum trigger vs `settings` daily cap, FR-1406), `channels.drive_root_folder_id`, `channels.last_auth_check_at`, `channels.last_auth_ok`; `drive_folders.channel_id`, `drive_folders.path`, `drive_folders.drive_folder_id`, `drive_folders.parent_id`; add FK `provider_configs.channel_id`. Insert `_global` with `status = system`.
  - Verify: T023 tests: active channel without niche, YouTube ID, or adapter rejected; allocation sum over cap rejected; `_global` cannot become active.
  - Done: migration applies; `_global` present.

- [ ] T019 Create production tables with the production key, transition trigger, and concurrency index in db/migrations/20261202000005_production.sql
  - Depends: T018
  - Files: `db/migrations/20261202000005_production.sql`
  - Do: per data-model.md: `daily_plans.plan_date`, `daily_plans.status`, `daily_plans.total_slots`, `daily_plans.mix`, `daily_plans.allocations`, `daily_plans.notes`; `topics.channel_id`, `topics.pillar_key`, `topics.title`, `topics.summary`, `topics.normalized_text` (GIN trigram index), `topics.status`, `topics.selection_score`, `topics.rejection_reason`; `videos.channel_id`, `videos.production_date`, `videos.slot_number`, `videos.sequence_no`, `videos.format`, `videos.topic_id`, `videos.status` (transition trigger per the state diagram), `videos.current_stage`, `videos.next_attempt_at`, `videos.lease_owner`, `videos.lease_expires_at`, `videos.drive_folder_id`, `videos.work_dir`, `videos.title`, `videos.skip_reason`, `videos.failure_reason`, `videos.estimated_cost_usd`, `videos.spent_usd`; `scenes.video_id`, `scenes.scene_no`, `scenes.narration`, `scenes.planned_duration_ms`, `scenes.audio_duration_ms`, `scenes.visual_type`, `scenes.visual_prompt`, `scenes.motion`, `scenes.onscreen_text`, `scenes.shot`; `stage_runs.video_id`, `stage_runs.stage`, `stage_runs.attempt`, `stage_runs.status`, `stage_runs.n8n_execution_id`, `stage_runs.external_job_id`, `stage_runs.poll_after`, `stage_runs.started_at`, `stage_runs.finished_at`, `stage_runs.error_code`, `stage_runs.error_message`, `stage_runs.retryable`, `stage_runs.outputs`, `stage_runs.feedback` (partial unique on running/waiting per video and stage).
  - Verify: T023 tests: duplicate production key rejected; illegal status transition rejected; second running stage run for the same stage rejected.
  - Done: migration applies.

- [ ] T020 Create assets, approvals, publications, and events with channel-consistency and approval-void triggers in db/migrations/20261202000006_control.sql
  - Depends: T019
  - Files: `db/migrations/20261202000006_control.sql`
  - Do: per data-model.md: `assets.video_id`, `assets.channel_id` (must equal the video's channel), `assets.scene_id`, `assets.asset_type`, `assets.relative_path`, `assets.drive_file_id`, `assets.sha256`, `assets.bytes`, `assets.mime_type`, `assets.duration_ms`, `assets.width`, `assets.height`, `assets.provider`, `assets.model`, `assets.prompt_version`, `assets.version`, `assets.stored_at`; `approvals.subject_type`, `approvals.niche_id`, `approvals.video_id`, `approvals.channel_id`, `approvals.decision`, `approvals.publish_at`, `approvals.contains_synthetic_media`, `approvals.reviewer`, `approvals.reason`, `approvals.video_sha256`, `approvals.metadata_sha256`, `approvals.is_void`, `approvals.decided_at`; `publications.video_id`, `publications.channel_id`, `publications.status`, `publications.upload_intent_at`, `publications.youtube_video_id`, `publications.youtube_url`, `publications.privacy`, `publications.publish_at`, `publications.processed_at`, `publications.published_at`, `publications.captions_uploaded`, `publications.thumbnail_applied`, `publications.last_error`, `publications.attempts`; `events.occurred_at`, `events.level`, `events.type`, `events.channel_id`, `events.video_id`, `events.stage`, `events.n8n_execution_id`, `events.message`, `events.data`, `events.notified_at`. Trigger: replacing a `final_video` or `metadata` asset sets `approvals.is_void = true` and returns an approved video to `ready_for_review`.
  - Verify: T023 tests: cross-channel asset rejected; approval without required fields rejected; second non-void approval rejected; asset replacement voids approval.
  - Done: migration applies.

- [ ] T021 Create budget tables and functions `budget_reserve`, `budget_settle`, `budget_release`, `budget_status` in db/migrations/20261202000007_budget.sql
  - Depends: T020
  - Files: `db/migrations/20261202000007_budget.sql`
  - Do: per data-model.md: `budget_days.budget_date`, `budget_days.daily_cap_usd`, `budget_days.reserved_usd`, `budget_days.spent_usd`; `cost_entries.budget_date`, `cost_entries.channel_id`, `cost_entries.video_id`, `cost_entries.stage_run_id`, `cost_entries.capability`, `cost_entries.provider`, `cost_entries.model`, `cost_entries.attempt`, `cost_entries.units_estimated`, `cost_entries.units_actual`, `cost_entries.estimated_usd`, `cost_entries.actual_usd`, `cost_entries.is_estimated_actual`, `cost_entries.status`, `cost_entries.settled_at`. Functions per data-model.md "Budget functions"; budget date from `settings.timezone`; caps read from current `settings` on every call (mid-day changes apply to later steps) and the day row's `daily_cap_usd` refreshed for reporting; raise `pricing_missing` when any unit lacks a price (fail closed); lock the day row `FOR UPDATE`; maintain `videos.spent_usd`.
  - Verify: basic pytest in `tests/db/test_budget_functions.py`: reserve → settle moves amounts; over-cap reserve raises; missing price raises (full matrix in T096).
  - Done: functions callable by the `ytauto` role.

- [ ] T022 Seed default settings, provider configurations, quota placeholders, and zero-cost mock pricing in db/migrations/20261202000008_seed_defaults.sql
  - Depends: T021
  - Files: `db/migrations/20261202000008_seed_defaults.sql`
  - Do: insert data-model.md seeded `settings` keys with defaults (caps $5 Short / $10 long-form / $30 day, mix 2+1, etc.), `timezone` left null (planning refuses until set); `provider_configs` for anthropic (`claude-opus-5-5`, effort per route per research R6), fal, elevenlabs, and `mock`; `provider_quotas` rows for YouTube methods with `daily_limit`/`unit_cost` marked "confirm at setup"; `provider_pricing` rows only for `mock` at 0 — no invented real prices; `ON CONFLICT DO NOTHING`.
  - Verify: re-running is a no-op; a reserve for a non-mock provider fails with `pricing_missing` until the Operator adds prices.
  - Done: defaults present.

- [ ] T023 Add database migration and constraint tests for every table in tests/db/test_migrations.py and tests/db/test_constraints.py
  - Depends: T022, T013
  - Files: `tests/db/conftest.py`, `tests/db/test_migrations.py`, `tests/db/test_constraints.py`
  - Do: apply all migrations to an empty database; one test per rule listed in data-model.md "Validation rules from the spec" and the T017–T020 Verify lines.
  - Verify: tests fail on a deliberately broken constraint (spot check) and pass otherwise.
  - Done: included in `scripts/run-tests.sh` (constitution IX).

- [ ] T024 [P] Build the structured event logger workflow in workflows/int/int-event-log.json
  - Depends: T020, T010
  - Files: `workflows/int/int-event-log.json`
  - Do: input `{level, type, channel_id (default _global), video_id, stage, message, data}`; adds `n8n_execution_id`; inserts into `events`; returns the event ID.
  - Verify: `workflows/test/test-int-event-log.json` writes one row with all fields; invalid level returns a normalized error.
  - Done: other workflows can log events (FR-1607).

- [ ] T025 [P] Build the outbound notification workflow (SMTP email; test stack records only) in workflows/int/int-notify.json
  - Depends: T024
  - Files: `workflows/int/int-notify.json`, `workflows/test/test-int-notify.json`
  - Do: input `{subject, body_text, body_html, channel_id, video_id, kind}`; SMTP credential named `notify-smtp` (created by the Operator); in mock mode records an event instead of sending; records `notified_at`; normalized error on failure.
  - Verify: test-stack test asserts the `notification_sent` event; failure path (missing credential) returns `retryable: false`.
  - Done: notifications available for review requests and failures.

- [ ] T026 Build the Error Workflow that records failures, marks the open stage run failed (retryable), releases the video lease, and notifies in workflows/ops/ops-error-handler.json
  - Depends: T024, T025
  - Files: `workflows/ops/ops-error-handler.json`, `workflows/test/test-ops-error-handler.json`
  - Do: Error Trigger; resolves video and stage from the failed execution's input; updates `stage_runs` and `videos.lease_*`; logs `stage_failed`; calls `int-notify` (dedupe added in T099).
  - Verify: test forces an error in a dummy stage; asserts event, stage run `failed`, lease cleared.
  - Done: set as Error Workflow for every `main-`, `stage-`, `ops-`, `ui-` workflow from here on (FR-1603).

- [ ] T027 [P] Create stage and integration workflow templates implementing the contract envelope and normalized error object in workflows/templates/stage.template.json and workflows/templates/int.template.json
  - Depends: T026
  - Files: `workflows/templates/stage.template.json`, `workflows/templates/int.template.json`, `docs/workflow-conventions.md`
  - Do: Execute Workflow Trigger; input validation against [contracts/stage-workflow.schema.json](contracts/stage-workflow.schema.json); try/catch pattern producing `{retryable, code, message, provider, http_status}`; Error Workflow preset; naming and description conventions documented.
  - Verify: linter passes both templates; a copy with an invalid input returns `invalid_input`.
  - Done: templates used by every later stage and integration.

- [ ] T028 [P] Build the prompt loader and document prompt conventions in workflows/int/int-prompt.json and prompts/README.md
  - Depends: T010
  - Files: `workflows/int/int-prompt.json`, `prompts/README.md`, `workflows/test/test-int-prompt.json`
  - Do: reads `/data/prompts/<area>/<name>.v<N>.md` using the active version from `settings.prompt_versions`; fills `{{variables}}`; fails on missing variables; returns `{text, prompt_version}` (FR-506).
  - Verify: tests for a valid fill and a missing-variable failure.
  - Done: prompt versions traceable.

- [ ] T029 Build Drive folder resolution with cache and mock mode in workflows/int/int-drive-folder.json
  - Depends: T020, T027
  - Files: `workflows/int/int-drive-folder.json`
  - Do: input `{channel_id, path}`; per segment: `drive_folders` cache → Drive search by name and parent → create; Google Drive OAuth2 credential `drive-main` (scope `drive.file`, research R4); mock mode writes under `/work/_mock_drive/` with deterministic IDs; normalized errors (rate limit retryable).
  - Verify: covered by T031.
  - Done: idempotent folder paths (FR-1101, FR-204).

- [ ] T030 Build Drive file store/replace/download with asset recording and SHA-256 in workflows/int/int-drive-file.json
  - Depends: T029
  - Files: `workflows/int/int-drive-file.json`
  - Do: operations `store` (by `video_id, asset_type, relative_path`: update in place when `drive_file_id` exists, else create; increments `assets.version`; sets `assets.stored_at`, size, hash, mime) and `download` (to `/work/...`); mock mode as in T029.
  - Verify: covered by T031.
  - Done: FR-1103, FR-1105, FR-1106 behavior available.

- [ ] T031 Add Drive integration tests (success and failure paths) in workflows/test/test-int-drive.json and tests/e2e/test_int_drive.py
  - Depends: T030, T013
  - Files: `workflows/test/test-int-drive.json`, `tests/e2e/test_int_drive.py`
  - Do: ensure the same path twice → one folder; store twice → one asset row, version 2, same Drive ID; download restores a deleted `/work` file; simulated Drive error → normalized error, no `stored_at`.
  - Verify: passes in the test stack.
  - Done: constitution XI success + failure test for Drive.

- [ ] T032 [US7] Create the per-channel YouTube adapter template (operations `api_request`, `upload_video`; channel-ID check first) and a mock adapter in workflows/templates/int-youtube-adapter.template.json and workflows/int/int-youtube-adapter--mock.json
  - Depends: T027
  - Files: `workflows/templates/int-youtube-adapter.template.json`, `workflows/int/int-youtube-adapter--mock.json`
  - Do: every call first runs `channels.list?mine=true` and aborts with `channel_mismatch` when the ID differs from the expected `youtube_channel_id` passed in; scopes `youtube.upload` + `youtube.force-ssl`; no other logic (research R3). Mock adapter returns a configurable channel ID and fake video IDs.
  - Verify: covered by T037 and T093.
  - Done: template ready for onboarding.

- [ ] T033 [US6] Build the YouTube router with quota accounting and error normalization in workflows/int/int-youtube.json
  - Depends: T032, T017
  - Files: `workflows/int/int-youtube.json`
  - Do: look up `channels.adapter_workflow_id` and `youtube_channel_id`; check and increment `quota_usage` against `provider_quotas` in one transaction (defer with `quota_exhausted`, retryable after reset, FR-1306); call the adapter by ID; map HTTP errors (401/403 auth → not retryable, 5xx/429 → retryable).
  - Verify: test-stack test with the mock adapter: quota exhausted path; mismatch path.
  - Done: all YouTube calls go through this workflow.

- [ ] T034 [US6] Build the authorization health check that verifies every channel adapter and the Drive credential and sets eligibility in workflows/ops/ops-auth-health.json
  - Depends: T033, T030
  - Files: `workflows/ops/ops-auth-health.json`
  - Do: for each non-system channel call the adapter channel check; update `channels.last_auth_check_at`, `channels.last_auth_ok`, status `auth_failed` on failure; Drive check lists the root folder; notify with re-authorization steps on failure (FR-207); callable for one channel (onboarding "verify").
  - Verify: test: mock adapter returning a wrong ID → channel `auth_failed` + notification event.
  - Done: eligibility reflects real authorization.

- [ ] T035 [US7] Build the channel onboarding form that registers a channel, uploads brand assets, and creates the channel Drive tree in workflows/ui/ui-channel-onboarding.json
  - Depends: T034, T030
  - Files: `workflows/ui/ui-channel-onboarding.json`
  - Do: n8n Form (Basic Auth credential `review-basic-auth`) with fields from [contracts/review-webhooks.md](contracts/review-webhooks.md) "Forms"; only approved niches selectable; creates `Channels/<Name>/{Brand,Content-Calendar,Daily-Production}`; stores logo/font in `Brand/` via `int-drive-file`; channel stays `onboarding` until "verify" runs `ops-auth-health` successfully, then `active` (FR-203–206).
  - Verify: covered by T037.
  - Done: a channel can be onboarded without SQL.

- [ ] T036 [P] [US7] Write the channel onboarding runbook (Google Cloud project, OAuth app "In production" unverified, per-channel credential, adapter duplication, verify, re-authorization) in docs/runbooks/channel-onboarding.md
  - Depends: T035
  - Files: `docs/runbooks/channel-onboarding.md`
  - Do: steps per plan.md section 5 and clarification Q5; warns that files added to Drive by hand are invisible (`drive.file`); confirm YouTube quota numbers in the Cloud Console and update `provider_quotas`; never states real IDs or secrets.
  - Verify: a reviewer can follow it end to end on a test channel (done during T109).
  - Done: FR-206 satisfied.

- [ ] T037 [US7] Add onboarding tests (mock adapter) in workflows/test/test-ui-channel-onboarding.json and tests/e2e/test_onboarding.py
  - Depends: T035, T013
  - Files: `workflows/test/test-ui-channel-onboarding.json`, `tests/e2e/test_onboarding.py`
  - Do: onboard → verify → `active` with three Drive folders recorded; wrong channel ID → stays ineligible; unapproved niche not selectable.
  - Verify: passes in the test stack.
  - Done: US7 channel acceptance scenario 3 automated.

---

## Phase 3: Milestone 3 — Niche discovery and scheduling

**Purpose**: Budget wrapper and text AI capabilities, niche discovery and evaluation, niche
approval, the orchestration engine, the daily three-video scheduler with channel allocation,
topic selection with duplicate prevention, and topic research.

**Checkpoint**: Mock niche discovery produces ranked, evidenced recommendations; approval gates
activation; a daily plan creates exactly three slots across eligible channels; the tick advances
videos through topic selection and research.

- [ ] T038 [P] Create mock fixtures for text and web research capabilities in fixtures/llm/ and fixtures/web_research/
  - Depends: T001
  - Files: `fixtures/llm/*.json` (one per route: niche candidates, niche scoring, topic candidates, script, script check pass/fail, storyboard short/long, thumbnail text, metadata), `fixtures/web_research/*.json`
  - Do: each fixture validates against the route's output schema; at least one failing script check and one refusal fixture.
  - Verify: `tests/lint/test_fixtures.py` validates every fixture against its schema.
  - Done: deterministic mock outputs.

- [ ] T039 [US4] Build the budget wrapper workflow calling `budget_reserve`/`budget_settle`/`budget_release`/`budget_status` in workflows/int/int-budget.json
  - Depends: T021, T027
  - Files: `workflows/int/int-budget.json`, `workflows/test/test-int-budget.json`
  - Do: maps database exceptions to `budget_exceeded_video|day|channel` and `pricing_missing` (not retryable); returns remaining amounts.
  - Verify: test: reserve within cap ok; over cap returns `budget_exceeded_day`; missing price returns `pricing_missing`.
  - Done: capabilities can enforce the budget (FR-1403–1405).

- [ ] T040 [US2] Build the text capability (Claude Messages over HTTP, structured output, effort per route, server-side refusal fallback, usage → units, mock branch) in workflows/cap/cap-llm.json
  - Depends: T039, T038, T028
  - Files: `workflows/cap/cap-llm.json`
  - Do: per [contracts/capabilities.md](contracts/capabilities.md) `cap-llm` and research R6: `anthropic-version: 2026-10-21`; credential `anthropic-api` (header auth, created by the Operator); `output_config.format` when a schema is given; no temperature or prefill; reserve before, settle after with token and cache units; 429/500/529/timeouts retryable; refusal → `provider_refused`; `max_tokens` stop → one larger retry; explicit timeout.
  - Verify: covered by T042.
  - Done: returns the common envelope.

- [ ] T041 [US2] Build the web research capability (Claude with `web_search_20260209`, sources from result blocks, `pause_turn` continuation, mock) in workflows/cap/cap-web-research.json
  - Depends: T040
  - Files: `workflows/cap/cap-web-research.json`
  - Do: per contracts `cap-web-research`; sources de-duplicated by URL with domain; free-text notes call followed by structured extraction via `cap-llm`; web-search units priced per 1,000 searches.
  - Verify: covered by T042.
  - Done: research returns notes and sources.

- [ ] T042 [US2] Add capability tests for text and research (success, refusal, budget refusal, missing price) in workflows/test/test-cap-llm.json, workflows/test/test-cap-web-research.json, tests/e2e/test_caps_text.py
  - Depends: T041, T013
  - Files: as named
  - Do: mock success writes one settled cost entry at $0; refusal fixture → `provider_refused`, no retry; daily cap set to 0 with a non-zero mock price → `budget_exceeded_day` and no request sent.
  - Verify: passes in the test stack.
  - Done: constitution VI/VII checks for text capabilities.

- [ ] T043 [P] [US7] Build public YouTube research data access (API key; search, video and channel statistics; quota accounting; mock) in workflows/int/int-youtube-research.json
  - Depends: T017, T027
  - Files: `workflows/int/int-youtube-research.json`, `fixtures/youtube_research/*.json`
  - Do: credential `youtube-api-key` (query auth, created by the Operator); quota per `provider_quotas`; when the quota is reached return `quota_exhausted` with partial results flagged (FR-110).
  - Verify: test-stack test with fixtures; quota-exhausted path.
  - Done: discovery and topic selection can read public stats.

- [ ] T044 [P] [US7] Write niche discovery prompts (candidates, evaluation with five criteria, pillars, example topics, risk flags) in prompts/niche/candidates.v1.md and prompts/niche/evaluate.v1.md
  - Depends: T028
  - Files: `prompts/niche/candidates.v1.md`, `prompts/niche/evaluate.v1.md`
  - Do: no fixed niche list; criteria from FR-102; feasibility for AI-visual + voiceover-only production; flag on-camera and high-risk advice niches (BR-102); output schemas matching data-model.md `niches` fields.
  - Verify: fixture outputs from T038 match the schemas.
  - Done: prompts versioned v1.

- [ ] T045 [US7] Build niche discovery and evaluation in workflows/main/main-niche-discovery.json
  - Depends: T041, T043, T044, T025
  - Files: `workflows/main/main-niche-discovery.json`
  - Do: triggers: review-page action and an optional schedule (disabled by default, FR-106); generate candidates; gather YouTube stats per candidate; evaluate; require ≥ 3 evidence sources and ≥ 3 example topics per saved niche (AC-101); save `recommended` niches and evidence under one `discovery_run_key`; costs charged to `_global` and stopped at `niche_discovery_cap_usd`; partial results marked; notify the Operator (FR-105).
  - Verify: covered by T048.
  - Done: ranked recommendations stored.

- [ ] T046 [US7] Build the local review page with niche and channel-link sections and Basic Auth in workflows/ui/ui-review-page.json
  - Depends: T020
  - Files: `workflows/ui/ui-review-page.json`
  - Do: `GET /webhook/review` per [contracts/review-webhooks.md](contracts/review-webhooks.md) sections 2–4 (videos section added in T088); plain HTML, no external assets; "run niche discovery" button.
  - Verify: page renders with fixture data; request without Basic Auth → 401.
  - Done: Operator can see pending niches and links.

- [ ] T047 [US7] Build the decision handler for niche and channel-link approvals in workflows/ui/ui-review-decision.json
  - Depends: T046
  - Files: `workflows/ui/ui-review-decision.json`
  - Do: `POST /webhook/review/decision` for `subject_type` `niche` and `channel_link`; writes `approvals` (channel `_global` for niches) and status changes in one transaction; 303 back to the page; 400/409 per contract; `POST /webhook/review/action` routing skeleton with `run_niche_discovery` (FR-1201).
  - Verify: covered by T048.
  - Done: niche activation requires a recorded approval.

- [ ] T048 [US7] Add niche discovery and approval tests in workflows/test/test-niche-discovery.json and tests/e2e/test_niche_discovery.py
  - Depends: T045, T047, T013
  - Files: as named
  - Do: mock run produces ranked niches with five scores, pillars, examples, evidence; unapproved niche cannot be linked or used; approval recorded with reviewer and time; rejected niche never produces content (US7 scenarios 1–2).
  - Verify: passes in the test stack.
  - Done: US7 discovery acceptance automated.

- [ ] T049 [US6] Build the daily planner (eligibility, allocation with weights and long-form rotation, production keys, skips, content calendar) in workflows/main/main-daily-plan.json
  - Depends: T034, T019, T030
  - Files: `workflows/main/main-daily-plan.json`
  - Do: runs `ops-auth-health` first; refuses to plan when `settings.timezone` is unset; inserts `daily_plans` row (one per date, BR-303); allocates `daily_total` slots with `daily_mix` across eligible channels by `channels.allocation_weight` and `channels.allowed_formats`, rotating long-form by least-recent (FR-301–303); creates `videos` in `planned`; records `no_eligible_channels` and notifies; writes planned slots to `Content-Calendar/YYYY-MM.json` per channel (FR-305).
  - Verify: covered by T056.
  - Done: three total slots per day, not per channel.

- [ ] T050 [US2] Build the per-video stage runner (stage map, stage runs, outcome handling incl. `waiting` and `send_back`, retry with backoff, lease renewal, 45-minute limit) in workflows/main/main-advance-video.json
  - Depends: T027, T019, T026
  - Files: `workflows/main/main-advance-video.json`
  - Do: next stage from `videos.current_stage` and the stage order in data-model.md `stage_name`; call stage workflow by ID from `settings.stage_workflows`; create `stage_runs` row per attempt; apply outcomes per plan.md section 11 (retryable → `next_attempt_at = now + base × 2^(attempt−1)` up to `max_attempts`; `send_back` → earlier stage with feedback, counted against that stage's attempts; `budget_blocked`, `failed`, `skipped` set the video status and reason); renew lease each stage; stop at `waiting`, terminal outcomes, `ready_for_review`, or 45 minutes.
  - Verify: covered by T056 and T101.
  - Done: stages can be chained.

- [ ] T051 [US2] Build the production tick (daily-plan catch-up, lease claims with SKIP LOCKED, start gate by estimated cost, polling waiting stages) in workflows/main/main-production-tick.json
  - Depends: T049, T050
  - Files: `workflows/main/main-production-tick.json`
  - Do: Schedule every 2 minutes; run `main-daily-plan` if today's plan is missing and start time has passed; claim up to `max_parallel_videos` videos in `planned`/`producing`/`approved`/`publishing` with free leases and due `next_attempt_at`; a `planned` video starts only if `budget_status` shows the format's estimated cost fits (BR-302), otherwise it is skipped with reason; waiting stages are re-entered when `poll_after` has passed.
  - Verify: covered by T056.
  - Done: production advances unattended.

- [ ] T052 [P] [US2] Write topic selection, duplicate-judge, and research prompts in prompts/topic/candidates.v1.md, prompts/topic/duplicate-judge.v1.md, prompts/research/notes.v1.md, prompts/research/extract-sources.v1.md
  - Depends: T028
  - Files: as named
  - Do: candidates use the niche pillars, format, and channel language; research prompt requires citing facts and avoiding individualized medical, legal, or financial advice (BR-501).
  - Verify: T038 fixtures match the output schemas.
  - Done: prompts versioned v1.

- [ ] T053 [US2] Build topic selection with YouTube interest signals and duplicate prevention in workflows/stage/stage-topic-select.json
  - Depends: T050, T040, T043, T052, T030
  - Files: `workflows/stage/stage-topic-select.json`
  - Do: generate candidates; reject those with `pg_trgm` similarity ≥ `topic_similarity_threshold` against the channel's topics from the last 365 days (used, in progress, rejected); judge 0.30–threshold with `cap-llm`; score top candidates with YouTube stats; save `topics`; assign `videos.sequence_no`; create the video Drive folder and `/work` dir; `skipped` with reason when nothing qualifies (FR-107, FR-109, FR-306).
  - Verify: covered by T056.
  - Done: each planned video has a unique topic or a recorded skip.

- [ ] T054 [US2] Build topic research with source collection and the two-domain rule in workflows/stage/stage-research.json
  - Depends: T053, T041
  - Files: `workflows/stage/stage-research.json`
  - Do: call `cap-web-research`; require ≥ 2 independent domains (BR-104) else `failed` (not retryable after the attempt limit); write `research_sources.json` per [contracts/artifacts.md](contracts/artifacts.md) via `int-drive-file`; store notes in `stage_runs.outputs` (FR-108).
  - Verify: covered by T056 and T077.
  - Done: AC-103 satisfied for produced videos.

- [ ] T055 [US6] Add Operator actions for on-demand production and channel pause/resume in workflows/ui/ui-review-decision.json and workflows/ui/ui-review-page.json
  - Depends: T047, T051
  - Files: `workflows/ui/ui-review-decision.json`, `workflows/ui/ui-review-page.json`
  - Do: action `produce_now` (channel, format) creates an extra slot for today with the next slot number, subject to the same budget and approval rules (FR-307); actions `pause_channel`/`resume_channel` (FR-208); each action logged as an event.
  - Verify: covered by T056.
  - Done: Operator can trigger and pause production without SQL.

- [ ] T056 [US6] Add scheduling, allocation, lease, and duplicate-topic tests in workflows/test/test-scheduling.json and tests/e2e/test_scheduling.py
  - Depends: T051, T053, T054, T055, T013
  - Files: as named
  - Do: two channels → exactly 3 slots (2 Short, 1 long) total; second plan run adds nothing; paused or `auth_failed` channel gets no slot; one channel gets all 3; no channels → `no_eligible_channels` + notification; long-form rotates over consecutive days; two concurrent ticks claim a video once; a near-duplicate topic is rejected; video advances through research with mock providers (US6 scenarios 1–2, AC-301–302, AC-102).
  - Verify: passes in the test stack.
  - Done: Milestone 3 checkpoint met.

---

## Phase 4: Milestone 4 — AI video production

**Purpose**: Media utilities in the renderer, image, clip, and voiceover capabilities, and the
stages from script to metadata.

**Checkpoint**: With mock providers, one Short and one long-form video complete every stage up
to and including metadata, with all intermediate artifacts stored in Drive.

- [ ] T057 [P] Create mock media fixtures with known dimensions and durations in fixtures/image/, fixtures/video_clip/, fixtures/tts/
  - Depends: T001
  - Files: vertical and horizontal PNGs, 5-second clips in both orientations, per-scene MP3s with matching ElevenLabs-style alignment JSON, one deliberately long audio set for length-control tests
  - Do: small files (< 2 MB each); documented durations in `fixtures/README.md`.
  - Verify: renderer `/probe` (T058) reports the documented facts.
  - Done: deterministic media for tests.

- [ ] T058 [P] [US2] Implement renderer `/probe` and `/image-check` with tests in renderer/app/probe.py and renderer/tests/test_probe.py
  - Depends: T006
  - Files: `renderer/app/probe.py`, `renderer/app/main.py`, `renderer/tests/test_probe.py`
  - Do: per [contracts/renderer-api.yaml](contracts/renderer-api.yaml): duration, dimensions, fps, codec, audio presence and duration, integrated loudness, longest silence, full-decode check, size, SHA-256; image-check for size and blank/near-uniform images; reject paths outside `/work`.
  - Verify: tests with fixtures, a corrupt file, and a path outside `/work`.
  - Done: probe matches the contract.

- [ ] T059 [P] [US2] Implement renderer `/audio/concat` with loudness normalization and scene offsets in renderer/app/audio.py and renderer/tests/test_audio.py
  - Depends: T006
  - Files: `renderer/app/audio.py`, `renderer/tests/test_audio.py`
  - Do: join scene MP3s in order; normalize to `target_lufs` (default −14); return total duration and per-scene start offsets measured from the inputs.
  - Verify: offsets equal cumulative fixture durations within 20 ms; output loudness within ±1 LU.
  - Done: matches the contract.

- [ ] T060 [P] [US2] Implement renderer `/captions` building SRT, VTT, JSON, and ASS from character alignments in renderer/app/captions.py and renderer/tests/test_captions.py
  - Depends: T006
  - Files: `renderer/app/captions.py`, `renderer/tests/test_captions.py`
  - Do: characters → words → cues; long-form ≤ 2 lines × 42 chars and ≤ 7 s; Shorts burn-in 1–3 words per cue with channel font and colors in ASS; scene offsets applied; return `max_offset_error_ms`; no cue past audio end (FR-704–705, BR-701).
  - Verify: fixture alignments produce valid SRT/VTT (parsed back), word timings equal alignment within 1 ms, error ≤ 300 ms.
  - Done: matches the contract.

- [ ] T061 [P] [US2] Implement renderer `/thumbnail` composition with bundled fonts in renderer/app/thumbnail.py, renderer/fonts/, renderer/tests/test_thumbnail.py
  - Depends: T006
  - Files: `renderer/app/thumbnail.py`, `renderer/fonts/*` (open licence, with licence files), `renderer/tests/test_thumbnail.py`
  - Do: Pillow composition: background crop to 1280×720, text with outline and brand colors, optional logo; output < 2 MB PNG/JPEG.
  - Verify: output size, dimensions, and byte limit asserted; long text wraps or is rejected per `maxLength`.
  - Done: matches the contract.

- [ ] T062 [US2] Build the renderer integration (sync endpoints, job submit and poll, error mapping) in workflows/int/int-renderer.json
  - Depends: T058, T059, T060, T061, T027
  - Files: `workflows/int/int-renderer.json`, `workflows/test/test-int-renderer.json`
  - Do: operations `probe`, `image_check`, `audio_concat`, `captions`, `thumbnail`, `submit_job`, `get_job`; timeouts (120 s sync); renderer errors mapped to the normalized error object (`out_of_resources`, `interrupted` retryable).
  - Verify: test-stack test for one success and one failure per operation group.
  - Done: stages can use the renderer.

- [ ] T063 [US2] Build the image capability (fal.ai synchronous endpoint, aspect ratios, budget, mock) in workflows/cap/cap-image.json
  - Depends: T039, T057
  - Files: `workflows/cap/cap-image.json`
  - Do: per contracts `cap-image` and research R7; credential `fal-api` created by the Operator; model from `provider_configs`; download result to `output_path` immediately; units `image`; refusal → `provider_refused`; explicit timeout.
  - Verify: covered by T066.
  - Done: returns the common envelope.

- [ ] T064 [US2] Build the video clip capability with `submit` and `poll` operations (fal.ai queue, image-to-video, mock) in workflows/cap/cap-video-clip.json
  - Depends: T039, T057
  - Files: `workflows/cap/cap-video-clip.json`
  - Do: reserve at submit for `video_second` units; poll returns status; on `done` download and settle; on failure settle or release per provider charge rules (documented in the workflow description).
  - Verify: covered by T066.
  - Done: async clip jobs supported.

- [ ] T065 [US2] Build the voiceover capability (ElevenLabs text-to-speech with timestamps, channel voice, continuity hints, mock) in workflows/cap/cap-tts.json
  - Depends: T039, T057
  - Files: `workflows/cap/cap-tts.json`
  - Do: per contracts `cap-tts` and research R8; credential `elevenlabs-api` created by the Operator; writes MP3 and alignment JSON; units `tts_1k_chars`; request size kept within the model's character limit (error if exceeded).
  - Verify: covered by T066.
  - Done: returns audio, alignment, duration.

- [ ] T066 [US2] Add media capability tests including provider switch by configuration only in workflows/test/test-cap-media.json and tests/e2e/test_caps_media.py
  - Depends: T063, T064, T065, T013
  - Files: as named
  - Do: success and failure per capability with mocks; clip submit → poll → done across two ticks; switching the active `tts` config from `mock` to a second mock provider changes `provider` in results with no workflow edits (SC-009, FR-702); budget refusal stops before the request.
  - Verify: passes in the test stack.
  - Done: constitution VI checks for media capabilities.

- [ ] T067 [P] [US2] Write script, script-check, storyboard, thumbnail, and metadata prompts in prompts/script/, prompts/storyboard/, prompts/thumbnail/, prompts/metadata/
  - Depends: T028
  - Files: `prompts/script/write.v1.md`, `prompts/script/check.v1.md`, `prompts/storyboard/plan.v1.md`, `prompts/thumbnail/text.v1.md`, `prompts/metadata/write.v1.md`
  - Do: word targets per BR-401 and Short hook per BR-402; check rubric covers facts-to-sources, hook, structure, clarity, length, and BR-501; storyboard marks clip-eligible high-value scenes (BR-502) and avoids real identifiable people and logos (BR-601); metadata must not misrepresent content (BR-801) and stays within limits.
  - Verify: T038 fixtures match each output schema.
  - Done: prompts versioned v1.

- [ ] T068 [US2] Build script generation with source-linked claims and format word targets in workflows/stage/stage-script-write.json
  - Depends: T054, T067
  - Files: `workflows/stage/stage-script-write.json`
  - Do: structured output (hook, sections, claims with source IDs); uses `feedback` from script check or voiceover length; writes `script.md` with `[sN]` markers and front matter per [contracts/artifacts.md](contracts/artifacts.md) (FR-501).
  - Verify: covered by T077.
  - Done: script stored in Drive and recorded as an asset.

- [ ] T069 [US2] Build the script quality and fact check with send-back in workflows/stage/stage-script-check.json
  - Depends: T068
  - Files: `workflows/stage/stage-script-check.json`
  - Do: separate `cap-llm` call (route `script_check`, high effort) verifying each claim against stored sources; unsupported claims → `send_back` to `script_write` with issues; after 2 failed rewrites → `failed` with reasons (FR-502–503); updates `script.md` front matter `check_status`.
  - Verify: covered by T077 (fixture fail then pass; fail three times → failed).
  - Done: AC-501 enforced.

- [ ] T070 [US2] Build storyboard and shot planning with scene records and clip limit in workflows/stage/stage-storyboard.json
  - Depends: T069
  - Files: `workflows/stage/stage-storyboard.json`
  - Do: structured output to `scenes` rows and `storyboard.json`; consistent channel style; clip scenes ≤ `settings.clip_limit` for the format; narration of all scenes equals the checked script (AC-502); prompt version recorded (FR-504–506).
  - Verify: covered by T077.
  - Done: scenes ready for visuals and voiceover.

- [ ] T071 [US2] Build per-scene image generation with usability check and resumable progress in workflows/stage/stage-images.json
  - Depends: T070, T063, T062
  - Files: `workflows/stage/stage-images.json`
  - Do: skip scenes that already have a stored image; `cap-image` at the format's aspect ratio; renderer `image_check`; regenerate failures up to the configured limit; store `images/scene-NN.png` (FR-601, FR-604).
  - Verify: covered by T077 (resume after partial completion).
  - Done: every scene has an image.

- [ ] T072 [US2] Build asynchronous video clip generation with fallback to image motion in workflows/stage/stage-video-clips.json
  - Depends: T071, T064
  - Files: `workflows/stage/stage-video-clips.json`
  - Do: submit clip jobs for clip scenes (image-to-video from the scene image) and return `waiting` with job IDs; on later ticks poll; on failure, refusal, or budget refusal set `scenes.visual_type = image_motion` and continue; store `video_clips/scene-NN.mp4` (FR-602–603).
  - Verify: covered by T077 (one clip succeeds, one falls back).
  - Done: clip scenes resolved.

- [ ] T073 [US2] Build per-scene voiceover with duration control and joined voiceover in workflows/stage/stage-voiceover.json
  - Depends: T072, T065, T062
  - Files: `workflows/stage/stage-voiceover.json`
  - Do: `cap-tts` per scene with previous/next text; set `scenes.audio_duration_ms`; renderer `audio_concat` → `voiceover.mp3` + offsets; if total outside the format range by ≤ 15 % regenerate affected scenes at an adjusted speed, else `send_back` to `script_write` with a word target (FR-703); store `audio/` files and alignments.
  - Verify: covered by T077 (long-audio fixture triggers send-back).
  - Done: voiceover within range.

- [ ] T074 [US2] Build caption generation (SRT, VTT, JSON, plus ASS for Shorts) with timing check in workflows/stage/stage-captions.json
  - Depends: T073, T062
  - Files: `workflows/stage/stage-captions.json`
  - Do: renderer `captions` with alignments and offsets; fail if `max_offset_error_ms` > `caption_tolerance_ms`; store all caption files (FR-704–705).
  - Verify: covered by T077.
  - Done: AC-701 files present.

- [ ] T075 [US2] Build thumbnail generation (text + background image + brand composition) in workflows/stage/stage-thumbnail.json
  - Depends: T070, T063, T062
  - Files: `workflows/stage/stage-thumbnail.json`
  - Do: `cap-llm` short text (≤ 5 words); `cap-image` background 16:9 (Shorts also generate 9:16 copy for storage); renderer `thumbnail` with channel branding from `Brand/`; store `thumbnail.png` (FR-801, BR-802).
  - Verify: covered by T077.
  - Done: thumbnail ≤ 2 MB, 1280×720.

- [ ] T076 [US2] Build metadata generation with limit checks, audience setting, synthetic-content default, and `#Shorts` in workflows/stage/stage-metadata.json
  - Depends: T069, T040
  - Files: `workflows/stage/stage-metadata.json`
  - Do: structured output; Code node validates title ≤ 100, description ≤ 5,000, tags ≤ 500 total; regenerate or trim once on violation; `made_for_kids` from `channels.made_for_kids`; `contains_synthetic_media` default true; Shorts add `#Shorts`; source credits in the description; write `metadata.json`; set `videos.title` (FR-802–805).
  - Verify: covered by T077 (over-limit fixture trimmed).
  - Done: AC-801 limits enforced.

- [ ] T077 [US2] Add production tests from script to metadata for one Short and one long-form in workflows/test/test-production-m4.json and tests/e2e/test_production_m4.py
  - Depends: T068, T069, T070, T071, T072, T073, T074, T075, T076, T013
  - Files: as named
  - Do: both formats reach `metadata` succeeded with every artifact recorded and stored; script check send-back and failure paths; image resume after interruption; clip fallback; voiceover send-back; metadata trimming.
  - Verify: passes in the test stack.
  - Done: Milestone 4 checkpoint met.

---

## Phase 5: Milestone 5 — Rendering and archival

**Purpose**: FFmpeg render jobs and templates, audio and caption synchronization in the final
video, video validation, Drive archival, manifests, and reports.

**Checkpoint**: With mock providers, both formats reach `ready_for_review` with a passing quality
report, complete Drive folder, reconciled cost report, and updated manifest.

- [ ] T078 [US2] Implement the renderer job engine (single worker, file-backed job state, idempotency key, restart handling) in renderer/app/jobs.py and renderer/tests/test_jobs.py
  - Depends: T058
  - Files: `renderer/app/jobs.py`, `renderer/app/main.py`, `renderer/tests/test_jobs.py`
  - Do: `POST /jobs` (202, 409 for an existing `idempotency_key`), `GET /jobs/{id}`; state in `/work/jobs/<id>.json`; on startup mark `running` jobs `failed` with `interrupted` (retryable); logs to `/work/jobs/<id>.log`.
  - Verify: tests for queueing, duplicate key, and restart behavior.
  - Done: async jobs match the contract.

- [ ] T079 [US2] Implement per-scene segment rendering templates for both formats (image motion, clip trim/loop, scale/pad, fades, on-screen text, logo) in renderer/app/segments.py and renderer/app/templates.py
  - Depends: T078
  - Files: `renderer/app/segments.py`, `renderer/app/templates.py`, `renderer/tests/test_segments.py`
  - Do: templates `short` (1080×1920) and `long` (1920×1080) at 30 fps; motions `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `none`; segments cached by input hash so retries re-render only changed scenes (FR-903, FR-905).
  - Verify: each motion renders a segment of the exact requested duration (± 1 frame) and size.
  - Done: segments reusable across retries.

- [ ] T080 [US2] Implement final assembly (concat, voiceover mux, Shorts caption burn-in, encoding, fast start) in renderer/app/render.py
  - Depends: T079, T060
  - Files: `renderer/app/render.py`, `renderer/app/main.py`
  - Do: concat demuxer; mux `voiceover.mp3`; burn `captions.ass` for Shorts only (FR-904); H.264 CRF 20 yuv420p + AAC 192 kbps; `+faststart`; job result includes a probe; temporary files removed after success (FR-906).
  - Verify: covered by T081.
  - Done: full render job works.

- [ ] T081 [US2] Add render tests for both formats, A/V sync, and repeatability in renderer/tests/test_render.py
  - Depends: T080
  - Files: `renderer/tests/test_render.py`
  - Do: Short and long fixtures render with correct dimensions; video length equals voiceover within 0.5 s (AC-901); audio present; captions burned only for Shorts (frame sample check); second render of the same spec reuses segments and yields equal duration and dimensions (FR-905).
  - Verify: passes in CI-local run (`scripts/run-tests.sh`).
  - Done: renderer meets the contract.

- [ ] T082 [US2] Build the asynchronous render stage (render spec from scenes and assets, submit, poll, store final video) in workflows/stage/stage-render.json
  - Depends: T080, T062, T077
  - Files: `workflows/stage/stage-render.json`
  - Do: build `RenderSpec` from `scenes`, `assets`, channel branding, and format; `idempotency_key` = video + attempt + input hash; return `waiting`; on poll success store `final_video.mp4` via `int-drive-file`; failure mapped to the normalized error (FR-901–902).
  - Verify: covered by T086.
  - Done: final video stored and recorded.

- [ ] T083 [US2] Build quality validation with one automatic fix and the quality report in workflows/stage/stage-validate.json
  - Depends: T082, T058
  - Files: `workflows/stage/stage-validate.json`
  - Do: checks from [contracts/artifacts.md](contracts/artifacts.md) `quality_report.json`: dimensions and orientation, duration range, audio present and not silent, A/V length within 0.5 s, caption timing within tolerance, artifacts complete in Drive, script check passed, ≥ 2 source domains, metadata limits, duplicate topic, clip limit; first technical failure → `send_back` to `render` (FR-1005); otherwise `quality_failed` with reasons and notification; thresholds from `settings` (FR-1001–1006).
  - Verify: covered by T086.
  - Done: only passing videos continue (BR-1001).

- [ ] T084 [US2] Build packaging: remaining uploads, reconciled cost report, manifest update, and `ready_for_review` in workflows/stage/stage-package.json
  - Depends: T083, T030, T021
  - Files: `workflows/stage/stage-package.json`
  - Do: ensure every FR-1101 file is stored; build `cost_report.json` from `cost_entries` and fail if totals differ by ≥ $0.01 (AC-1402); rewrite the channel `manifest.json` for the date; set status `ready_for_review` (FR-1102–1105, FR-1408).
  - Verify: covered by T086.
  - Done: complete Drive folder per video.

- [ ] T085 [US2] Build the daily summary and manifest finalization with 7-day cost warning and approval rate in workflows/ops/ops-daily-summary.json
  - Depends: T084
  - Files: `workflows/ops/ops-daily-summary.json`
  - Do: schedule 23:55 local; write `Daily-Summaries/YYYY-MM-DD.json` per contract (planned, produced, skipped with reasons, failed, awaiting review, published, spend by provider/model/channel/video vs caps); warn when the 7-day average cost per video exceeds the format target (FR-1409); include approval rate (SC-012); finalize manifests (FR-1104).
  - Verify: covered by T086.
  - Done: AC-1102 satisfied.

- [ ] T086 [US2] Add end-to-end tests from planning to `ready_for_review` and quality-failure paths in workflows/test/test-production-m5.json and tests/e2e/test_production_m5.py
  - Depends: T082, T083, T084, T085, T013
  - Files: as named
  - Do: Short and long-form complete to `ready_for_review` with a passing quality report and all files (AC-1001, AC-1101); a 70-second Short fixture → one re-render then `quality_failed` (quickstart V7b); cost report matches the ledger; manifest and daily summary written.
  - Verify: passes in the test stack.
  - Done: US2 independently testable end to end (Milestone 5 checkpoint).

---

## Phase 6: Milestone 6 — Approval and publishing

**Purpose**: Review notification and decisions for videos, private upload to the correct
channel, processing verification, applying the publish choice, and status tracking.

**Checkpoint**: With the mock adapter, an approved video is uploaded privately to its own
channel, processed, and made public, scheduled, or kept private as chosen; a rejected or changed
video is never published.

- [ ] T087 [US3] Build the review request notification with Drive links and the local review address in workflows/stage/stage-review-request.json
  - Depends: T084, T025
  - Files: `workflows/stage/stage-review-request.json`
  - Do: email with channel, title, format, cost, quality summary, Drive links, `http://127.0.0.1:5678/webhook/review` (FR-1202); stage succeeds once recorded even if email fails (event + retry by housekeeping).
  - Verify: covered by T093.
  - Done: Operator is told when a video is ready.

- [ ] T088 [US3] Add the videos-awaiting-review section with hashes and synthetic-content toggle to workflows/ui/ui-review-page.json
  - Depends: T046, T084
  - Files: `workflows/ui/ui-review-page.json`
  - Do: section 1 of [contracts/review-webhooks.md](contracts/review-webhooks.md): inline thumbnail, metadata, Drive links, cost vs cap, quality summary, decision form embedding current `video_sha256` and `metadata_sha256`.
  - Verify: covered by T093.
  - Done: review package complete on one page (SC-007).

- [ ] T089 [US3] Add video decisions (publish now, at a time, keep private, reject with reason) with hash re-check to workflows/ui/ui-review-decision.json
  - Depends: T088, T047
  - Files: `workflows/ui/ui-review-decision.json`
  - Do: per contract: recompute hashes and refuse on mismatch; future `publish_at` converted from local time; write `approvals` (video) and set `approved` or `rejected` in one transaction; store the rejection reason on the topic (FR-1206); no default or automatic approval path (BR-1201).
  - Verify: covered by T093.
  - Done: FR-1201, FR-1203–1204 for videos.

- [ ] T090 [US3] Build the private upload stage with channel verification, upload intent, adopt-existing guard, captions, and thumbnail in workflows/stage/stage-upload.json
  - Depends: T089, T033
  - Files: `workflows/stage/stage-upload.json`
  - Do: per plan.md section 5 and research R5: quota check; adapter channel check (FR-1302); create `publications` with `upload_intent_at`; if a prior intent has no video ID, list recent uploads and adopt a matching private video; else `upload_video` with `privacyStatus=private` always explicit, `publishAt` when scheduled, `selfDeclaredMadeForKids`, `containsSyntheticMedia` from the approval; store `youtube_video_id` and URL immediately (FR-1304); `captions.insert`; `thumbnails.set` (Shorts failure tolerated); status `publishing` (FR-1301).
  - Verify: covered by T093 and T102.
  - Done: one private upload per approved video.

- [ ] T091 [US3] Build the publish stage (poll processing, re-check approval and hashes, apply the choice, notify) in workflows/stage/stage-publish.json
  - Depends: T090
  - Files: `workflows/stage/stage-publish.json`
  - Do: `waiting` until processing succeeds or fails; re-validate the approval immediately before any privacy change (BR-1302); `approve_publish_now` → public; `approve_publish_at` → confirm `publishAt`, status `scheduled`; `approve_keep_private` → status `private`; set `published_at`, video `published`; notify (FR-1303, FR-1307); processing failure → `failed` + notification.
  - Verify: covered by T093.
  - Done: AC-1201 enforced at publish time.

- [ ] T092 [US3] Add publication status tracking to manifests, the daily summary, the review page, and the status history in workflows/stage/stage-publish.json, workflows/ops/ops-daily-summary.json, workflows/ui/ui-review-page.json
  - Depends: T091, T085
  - Files: as named
  - Do: every `publications.status` change logs an event with timestamp (FR-1305); manifests show YouTube URL and status; daily summary counts published, scheduled, private; review page lists recent publications with links.
  - Verify: covered by T093.
  - Done: AC-1302 visible to the Operator.

- [ ] T093 [US3] Add approval-gate and publishing tests (mock adapter) in workflows/test/test-publishing.json and tests/e2e/test_publishing.py
  - Depends: T087, T088, T089, T090, T091, T092, T013
  - Files: as named
  - Do: approve now → mock upload called with explicit private, then public; scheduled and keep-private paths; reject → never uploaded, reason stored; changed metadata after approval → approval void, publish refused, back to review (quickstart V5); stale hash on submit → refused; adapter returning another channel ID → `channel_mismatch`, nothing uploaded (quickstart V6, AC-202); no publish without approval (SC-002).
  - Verify: passes in the test stack.
  - Done: US3 acceptance scenarios 1–4 automated (Milestone 6 checkpoint).

---

## Phase 7: Milestone 7 — Reliability and final testing

**Purpose**: Budget enforcement end to end, retries and failure handling, notifications,
duplicate upload prevention, backup and recovery, full end-to-end tests, and documentation.

**Checkpoint**: All quickstart scenarios V1–V13 pass; runbooks complete; system ready for daily
use.

- [ ] T094 [US4] Complete budget-blocked handling: video status, reasons, notification, and optional resume on the next budget day in workflows/main/main-advance-video.json and workflows/main/main-production-tick.json
  - Depends: T050, T051, T039, T025
  - Files: as named
  - Do: `budget_blocked` outcome sets video status and `failure_reason`, logs `budget_blocked`, notifies once per video (FR-1407); blocked videos reconsidered on a new budget day only when `resume_budget_blocked` is true; pre-approved fallbacks from `provider_configs.fallback_for` tried before blocking (BR-1403).
  - Verify: covered by T096.
  - Done: budget limits stop production cleanly.

- [ ] T095 [US4] Build the settings form for caps, mix, start time, timezone, allocations, and thresholds with validation in workflows/ui/ui-settings.json
  - Depends: T046, T022
  - Files: `workflows/ui/ui-settings.json`
  - Do: per [contracts/review-webhooks.md](contracts/review-webhooks.md) "Forms"; rejects non-positive caps and allocations over the daily cap (FR-1406); warns when caps are outside $5–$10 per video or $15–$30 per day; changes apply to steps not yet started (FR-304, FR-1402); logs `settings_changed`.
  - Verify: covered by T096.
  - Done: Operator changes configuration without SQL.

- [ ] T096 [US4] Add the full budget test matrix (database and end to end) in tests/db/test_budget_functions.py, workflows/test/test-budget.json, tests/e2e/test_budget.py
  - Depends: T094, T095, T021, T013
  - Files: as named
  - Do: per-format caps; daily cap with reservations from two parallel videos (no overspend under concurrency); channel allocation; retries create separate entries counted toward caps (FR-1405); missing price fails closed; mid-day cap change affects only later steps; quickstart V3 end to end; daily summary shows spend vs caps (US4 scenarios 1–3, AC-1401).
  - Verify: passes.
  - Done: constitution VII verified.

- [ ] T097 [P] [US4] Write the provider pricing runbook (where to read current prices, units per provider, how to enter and update rows, YouTube quota confirmation) in docs/runbooks/provider-pricing.md
  - Depends: T022
  - Files: `docs/runbooks/provider-pricing.md`
  - Do: one section per provider with the unit names from data-model.md `provider_pricing.unit`; SQL or settings-form steps; reminder that prices are never hardcoded (BR-1402).
  - Verify: used during T109.
  - Done: Operator can price every configured model.

- [ ] T098 [US5] Complete retry policy and Operator recovery actions (retry from failed stage, abandon) with a needs-attention section in workflows/main/main-advance-video.json, workflows/ui/ui-review-decision.json, workflows/ui/ui-review-page.json
  - Depends: T050, T089
  - Files: as named
  - Do: classify errors per research R6 and the contract codes (FR-1601); exhausted retries → `failed` with reason; actions `retry_video` (resets attempts for the failed stage) and `abandon_video`; needs-attention list of failed, quality-failed, budget-blocked videos (FR-1606).
  - Verify: covered by T101.
  - Done: every failure is either retried or visible to the Operator.

- [ ] T099 [US5] Add failure notifications with one-hour de-duplication and a 5-minute delivery target in workflows/ops/ops-error-handler.json and workflows/int/int-notify.json
  - Depends: T026, T025
  - Files: as named
  - Do: permanent failures and exhausted retries notify immediately; same `type` + `video_id` suppressed for 1 hour; failures still recorded when email is down and listed in the daily summary (FR-1603, AC-1602).
  - Verify: covered by T101.
  - Done: SC-011 measurable from event timestamps.

- [ ] T100 [US5] Build housekeeping: review reminders, expired leases, `/work` cleanup, disk-space check, and retrying failed notifications in workflows/ops/ops-housekeeping.json
  - Depends: T051, T025
  - Files: `workflows/ops/ops-housekeeping.json`
  - Do: hourly; reminder when review pending > `review_reminder_hours` (FR-1205); clear expired leases; delete `/work` folders of published videos after `work_retention_days` (FR-906); stop production and notify when free disk < 10 GB (edge case); resend unsent review notifications.
  - Verify: covered by T101.
  - Done: system stays tidy unattended.

- [ ] T101 [US5] Add resilience tests: kill n8n mid-stage, renderer restart mid-job, Drive unavailable, duplicate triggers in tests/e2e/test_resilience.py and workflows/test/test-resilience.json
  - Depends: T098, T099, T100, T086
  - Files: as named
  - Do: stop n8n during `images` and restart → resumes at `images`, no duplicate cost entries for completed stages (quickstart V4, AC-1601, US5 scenario 2); restart renderer during a job → retry reuses segments; mock Drive failure → stage not completed, retried; two plan triggers and two ticks → no duplicates (US5 scenario 3); temporary provider error retried with backoff (US5 scenario 1); permanent failure notified within 5 minutes.
  - Verify: passes in the test stack.
  - Done: SC-006 checked on this hardware.

- [ ] T102 [US5] Add duplicate-upload prevention tests (crash between upload and ID storage, adopt existing, quota deferral, re-run of a published video) in tests/e2e/test_upload_idempotency.py and workflows/test/test-upload-idempotency.json
  - Depends: T090, T093
  - Files: as named
  - Do: simulate failure after the mock adapter creates a video but before the ID is stored → retry adopts it, one publication (quickstart V7, US5 scenario 4); a video with `youtube_video_id` is never uploaded again (BR-1301); quota exhausted → deferred, notified; unique constraint rejects a second publication.
  - Verify: passes in the test stack.
  - Done: AC-1301 covered.

- [ ] T103 [P] [US1] Add the backup service with a daily dump loop for both databases and 14-day retention in docker-compose.yml and scripts/backup-loop.sh
  - Depends: T004
  - Files: `docker-compose.yml`, `scripts/backup-loop.sh`
  - Do: same pinned postgres image; `pg_dump -Fc` of `ytauto` and `n8n` at the configured time into `./backups` (host bind mount); keep 14; health check fails when the newest dump is older than 26 hours; failure logged and visible (FR-1506).
  - Verify: shortened interval in the test stack produces dumps and prunes old ones.
  - Done: daily backups outside Docker volumes.

- [ ] T104 [US1] Write the restore script, backup/restore runbook, and an automated restore test in scripts/restore.sh, docs/runbooks/backup-restore.md, tests/smoke/test_restore.py
  - Depends: T103
  - Files: as named
  - Do: restore both databases into an empty stack; runbook covers `N8N_ENCRYPTION_KEY` and `.env` recovery; test restores a test-stack dump and compares row counts and a sample of channels, videos, approvals, costs (US1 scenario 3, AC-1502).
  - Verify: test passes; runbook has a "last restore test" line.
  - Done: restore proven before first production use.

- [ ] T105 [P] [US5] Write failure recovery and credential rotation runbooks in docs/runbooks/failure-recovery.md and docs/runbooks/credential-rotation.md
  - Depends: T098
  - Files: as named
  - Do: diagnosing a failed video from events and stage runs; retry/abandon; renderer and Drive outages; re-authorizing a channel; rotating each provider key and the review Basic Auth; leaked-secret procedure (constitution III, FR-1508).
  - Verify: peer read-through; commands referenced exist.
  - Done: all runbooks in plan.md present.

- [ ] T106 Add the full-day end-to-end test across two channels with timing measurement in tests/e2e/test_full_day.py and workflows/test/test-full-day.json
  - Depends: T092, T101
  - Files: as named
  - Do: mock providers; daily plan → three videos to `ready_for_review` → approve all (one now, one scheduled, one keep private) → published states; record elapsed time from start to the third review-ready video (SC-001 target 6 h at real speeds; mock run must finish within 30 minutes); every record attributable to exactly one channel (AC-201).
  - Verify: passes; timing written to the test report.
  - Done: whole pipeline proven end to end.

- [ ] T107 Write the requirements traceability document mapping every FR and acceptance criterion to tasks and tests in docs/traceability.md
  - Depends: T106
  - Files: `docs/traceability.md`
  - Do: table FR/AC/SC → implementing workflow or file → test; flag anything without a test.
  - Verify: no FR-101–FR-1607 or AC entry left unmapped.
  - Done: coverage visible for future changes.

- [ ] T108 [P] Write the project README and finalize installation and startup runbooks in README.md, docs/runbooks/installation.md, docs/runbooks/startup-shutdown.md
  - Depends: T104
  - Files: as named
  - Do: overview, architecture diagram link, quick commands, where everything lives, links to all runbooks; installation updated with migrations, workflow import, credentials list (names only), settings form, timezone.
  - Verify: a fresh clone following README → installation reaches a healthy stack.
  - Done: FR-1508 documentation complete.

- [ ] T109 Run real-provider validation on one private test channel (quickstart V8–V13) and record results in docs/validation/2026-real-provider-run.md
  - Depends: T097, T104, T106, T036
  - Files: `docs/validation/2026-real-provider-run.md`
  - Do: Operator supplies accounts and credentials (none created or invented by the implementation); low test caps; niche discovery, onboarding, one Short produced, approved "keep private", verified on YouTube, backup and restore; record costs vs caps and timings; adjust `provider_quotas` and pricing rows from what was observed.
  - Verify: each V-step marked pass or fail with notes.
  - Done: SC-010 measured; system ready for daily use.

- [ ] T110 Run the final quality gate (lint, gitleaks, full test suite, workflow export with no diff, spec checklist) and record the result in docs/validation/final-gate.md
  - Depends: T107, T108, T109
  - Files: `docs/validation/final-gate.md`
  - Do: `scripts/run-tests.sh` green; `scripts/export-workflows.sh` leaves no diff; every workflow has an Error Workflow and passes lint; constitution check from plan.md re-confirmed.
  - Verify: gate record lists versions (n8n, PostgreSQL, renderer image) and results.
  - Done: implementation complete.

---

## Dependencies & Execution Order

### Milestone dependencies

```text
M1 Local foundation
 └─► M2 Channel & storage setup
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

### User story completion

| Story | Completed by | Independent test |
| ----- | ------------ | ---------------- |
| US1 Install and run locally (P1) | T014, T104, T108 | Fresh install healthy; restart keeps data; restore from backup |
| US2 Produce a review-ready video (P1) | T086 | One Short and one long-form to `ready_for_review` with complete Drive folder |
| US3 Review, approve, publish (P1) | T093 | Approve → private upload → chosen visibility; reject/change never published |
| US4 Budget (P2) | T096 | Low cap blocks paid steps; ledger and reports reconcile |
| US5 Failure recovery (P2) | T101, T102 | Kill mid-stage → resume without re-billing; no duplicate uploads |
| US6 Daily multi-channel production (P2) | T056, T093 (wrong-channel), T106 | Exactly 3 slots across channels; isolation holds |
| US7 Niche discovery and channel setup (P3) | T037, T048 | Ranked niches with evidence; approval gates activation; onboarding verified |

### Within each milestone

- Migrations before workflows that use their tables.
- Templates (T027) before stage and integration workflows.
- Capabilities before the stages that call them; stages before their milestone test task.
- A milestone's test task closes the milestone.

## Parallel Opportunities

- **M1**: T002, T003, T006, T009, T011 in parallel after T001; T010 and T015 after T008.
- **M2**: T024 and T028 in parallel; T036 (runbook) alongside T037.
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

1. M1 → M2 → M3 → M4 → M5: stop at T086 and validate US2 (a review-ready Short and long-form
   with zero AI spend).
2. M6: stop at T093 and validate US3 (approval and private publishing with the mock adapter).
   This is the end-to-end MVP.
3. M7: harden (budget handling, retries, notifications, backups), then T109 runs the same flow
   with real providers on a private test channel.

### Incremental delivery

- After M2: channels can be onboarded and verified.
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
| F1 Niche discovery and topic research (FR-101–110) | T041, T043–T045, T048, T052–T054 |
| F2 Multiple channels (FR-201–208) | T018, T032–T037, T055 |
| F3 Daily scheduling (FR-301–307) | T049, T051, T053, T055, T056 |
| F4 Shorts and long-form (FR-401–404) | T019, T050, T067, T079, T083 |
| F5 Script and storyboard (FR-501–506) | T028, T067–T070 |
| F6 Images and clips (FR-601–605) | T063, T064, T066, T071, T072 |
| F7 Voiceover and captions (FR-701–705) | T059, T060, T065, T066, T073, T074 |
| F8 Thumbnail and metadata (FR-801–805) | T061, T075, T076 |
| F9 Rendering (FR-901–906) | T006, T007, T078–T082, T100 |
| F10 Quality validation (FR-1001–1006) | T058, T083, T086 |
| F11 Drive organization (FR-1101–1106) | T029–T031, T035, T084, T085 |
| F12 Human approval (FR-1201–1207) | T046, T047, T087–T089, T091, T093, T100 |
| F13 Upload and publishing (FR-1301–1307) | T033, T090–T093, T102 |
| F14 Budget and cost (FR-1401–1409) | T021, T022, T039, T084, T085, T094–T097 |
| F15 Local Docker (FR-1501–1508) | T001–T015, T103–T105, T108 |
| F16 Failure handling (FR-1601–1607) | T024, T026, T050, T051, T098–T102 |
| Success criteria SC-001–SC-012 | T014, T066, T085, T093, T096, T101, T102, T106, T109 |

## Notes

- [P] tasks touch different files and have no unfinished dependencies.
- Story labels map tasks to spec.md user stories for traceability.
- Commit after each task; export workflows before committing.
- No task creates real credentials, channel IDs, or provider prices; those come from the Operator.
- Stop at each milestone checkpoint and run `scripts/run-tests.sh`.
