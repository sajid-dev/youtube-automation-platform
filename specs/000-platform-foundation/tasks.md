---

description: "Task list for the end-to-end AI YouTube production and publishing automation"
---

# Tasks: End-to-End AI YouTube Production and Publishing Automation

**Feature ID**: 000 · **Original IDs**: Shared; US2; SC-001–012 · **Status**: 14 of 15 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

**Input**: Design documents from `specs/001-youtube-automation-pipeline/` — [spec.md](../README.md),
[plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/](contracts-index.md), [quickstart.md](quickstart.md); constitution v1.1.0.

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

- [X] T010 [P] Create workflow import/export scripts that keep stable workflow IDs and folder layout in scripts/import-workflows.sh and scripts/export-workflows.sh
  - Depends: T008
  - Files: `scripts/import-workflows.sh`, `scripts/export-workflows.sh`
  - Do: use the n8n CLI inside the container (`import:workflow --separate`, `export:workflow --separate`); map workflows to `workflows/<prefix>/` by name prefix; strip volatile fields (timestamps, execution data); never export credentials; `--project ytauto-test` option for the test stack; skip `workflows/test/` unless `--with-tests`.
  - Verify: export → import into an empty n8n → export again produces no diff.
  - Done: round-trip is lossless.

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

- [X] T022 Seed default settings, provider configurations, quota placeholders, and zero-cost mock pricing in db/migrations/20261202000008_seed_defaults.sql
  - Depends: T021
  - Files: `db/migrations/20261202000008_seed_defaults.sql`
  - Do: insert data-model.md seeded `settings` keys with defaults (caps $5 Short / $10 long-form / $30 day, mix 2+1, etc.), `timezone` left null (planning refuses until set); `provider_configs` for anthropic (`claude-opus-5-5`, effort per route per research R6), fal, elevenlabs, and `mock`; `provider_quotas` rows for YouTube methods with `daily_limit`/`unit_cost` marked "confirm at setup"; `provider_pricing` rows only for `mock` at 0 — no invented real prices; `ON CONFLICT DO NOTHING`.
  - Verify: re-running is a no-op; a reserve for a non-mock provider fails with `pricing_missing` until the Operator adds prices.
  - Done: defaults present.
  - Implemented (Milestone 2): also seeds `operator_name` and `notify_email` (null until the Operator sets them) and `provider_quotas.confirmed = false`.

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

- [X] T027 [P] Create stage and integration workflow templates implementing the contract envelope and normalized error object in workflows/templates/stage.template.json and workflows/templates/int.template.json
  - Depends: T026
  - Files: `workflows/templates/stage.template.json`, `workflows/templates/int.template.json`, `docs/workflow-conventions.md`
  - Do: Execute Workflow Trigger; input validation against [contracts/stage-workflow.schema.json](contracts/stage-workflow.schema.json); try/catch pattern producing `{retryable, code, message, provider, http_status}`; Error Workflow preset; naming and description conventions documented.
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

---

## Phase 2W: Web application — W1 foundation, W2 integration, W3 pages without new back end (architecture update 2026-12-02)

**Purpose**: Add the Next.js + TypeScript web application to the existing stack as one Compose
service with sign-in, a read-only database role, an authenticated server-side path to n8n, the
workflow status read models, and the pages whose data already exists (spec F17, US8; plan section
14 "Delivery milestones"; [contracts/web-app.md](../015-web-operator-console/contracts/web-app.md)). No completed workflow or
table changes. Web milestones are named W1–W4 so they do not collide with pipeline milestones
M1–M7; W3 pages that need a webhook still to be built, and the W4 tests, sit in M3, M6, and M7
(see "Web milestone map" under Dependencies).

**Gate**: T111 (constitution amendment) is complete; every other web task depends on it.

**Checkpoint**: `docker compose up` brings `web` to healthy on `127.0.0.1:3000`; every page and API
refuses requests without a session; the overview and the history of a fixture video match the
database; no secret value appears in browser-delivered files.

### W1: Next.js foundation

### W2: Application integration

### W3: UI functionality (pages on existing data)

---

## Phase 3: Milestone 3 — Niche discovery and scheduling

**Purpose**: Budget wrapper and text AI capabilities, niche discovery and evaluation, niche
approval, the orchestration engine, the daily three-video scheduler with channel allocation,
topic selection with duplicate prevention, and topic research.

**Checkpoint**: Mock niche discovery produces ranked, evidenced recommendations; approval gates
activation; a daily plan creates exactly three slots across eligible channels; the tick advances
videos through topic selection and research.

- [X] T050 [US2] Build the per-video stage runner (stage map, stage runs, outcome handling incl. `waiting` and `send_back`, retry with backoff, lease renewal, 45-minute limit) in workflows/main/main-advance-video.json
  - Depends: T027, T019, T026
  - Files: `workflows/main/main-advance-video.json`
  - Do: next stage from `videos.current_stage` and the stage order in data-model.md `stage_name`; call stage workflow by ID from `settings.stage_workflows`; create a `stage_runs` row per attempt (inserted `pending`, set `running` when the stage workflow is called); apply outcomes per plan.md section 11 (retryable → `next_attempt_at = now + base × 2^(attempt−1)` up to `max_attempts`; `send_back` → earlier stage with feedback, counted against that stage's attempts; `budget_blocked`, `failed`, `skipped` set the video status and reason); renew lease each stage; stop at `waiting`, terminal outcomes, `ready_for_review`, or 45 minutes.
  - Verify: covered by T056 and T101.
  - Done: stages can be chained.
  - Implemented (Milestone 3): `stage_begin()` / `stage_finish()` / `video_release()` + `workflows/main/main-advance-video.json`. Tests: `tests/db/test_scheduling_functions.py` (success, retry with backoff then failure, non-retryable failure, invalid outcome, skipped, budget-blocked, waiting and resume after `poll_after`, send-back with feedback, interrupted run, lease) and `tests/e2e/test_scheduling.py` (topic selection and research, crashing stage workflow → retryable `stage_crashed`, lease required). The 45-minute limit is implemented, not exercised by a test.

---

## Phase 4: Milestone 4 — AI video production

**Purpose**: Media utilities in the renderer, image, clip, and voiceover capabilities, and the
stages from script to metadata.

**Checkpoint**: With mock providers, one Short and one long-form video complete every stage up
to and including metadata, with all intermediate artifacts stored in Drive.

---

## Phase 5: Milestone 5 — Rendering and archival

**Purpose**: FFmpeg render jobs and templates, audio and caption synchronization in the final
video, video validation, Drive archival, manifests, reports, and the review notification that
marks a video ready for review.

**Checkpoint**: With mock providers, both formats reach `ready_for_review` with a passing quality
report, complete Drive folder, reconciled cost report, and updated manifest.

---

## Phase 6: Milestone 6 — Approval and publishing

**Purpose**: Review decisions for videos, private upload to the correct
channel, processing verification, applying the publish choice, and status tracking.

**Checkpoint**: With the mock adapter, an approved video is uploaded privately to its own
channel, processed, and made public, scheduled, or kept private as chosen; a rejected or changed
video is never published.

---

## Phase 7: Milestone 7 — Reliability and final testing

**Purpose**: Budget enforcement end to end, retries and failure handling, notifications,
duplicate upload prevention, backup and recovery, full end-to-end tests, and documentation.

**Checkpoint**: All quickstart scenarios V1–V13 pass; runbooks complete; system ready for daily
use.

---

## Phase 8: Operator admin dashboard (approved 2026-12-06)

**Purpose**: turn the web application into the Operator's admin dashboard: operations controls,
charts and trends, admin layout, and bulk recovery (spec FR-1712–FR-1716, AC-1705–AC-1707, US8
scenarios 6–8; constitution v1.2.0).

**Checkpoint**: on the test stack, the Operator pauses and resumes production, requests a backup,
retries several failed videos at once, and sees trends that match the stored records.

---

## Phase 9: Topic embeddings with pgvector (Operator decision 2026-12-06)

**Checkpoint**: on the test stack, a candidate that means the same as a recent topic is rejected even
when its wording differs, and topic selection still works without an embedding provider.

---

## Phase 10: Channel names per niche (Operator decision 2026-12-06)

**Checkpoint**: discovery stores suggested channel names; approving a niche on the web stores the
chosen name; onboarding without a typed display name registers the channel under that name.

---

## Phase 11: Setup guide in the web application (Operator decision 2026-12-06)

**Checkpoint**: /setup shows the nine runbooks as tabs in installation order, unchanged, each with
live checks that link to the page doing the step.

---

## Phase 12: One time zone (Operator decision 2026-12-06)

**Checkpoint**: the `timezone` setting on the web Settings page is the only time zone; containers run
in UTC and nothing depends on their clock's zone.

- [ ] T149 Make `settings.timezone` the one time zone: db/migrations/20261206000022_one_timezone.sql (`local_now()`, `schedule_runs`, `claim_daily_run()`); 5-minute ticks with claims in workflows/ops/ops-auth-health.json (05:00) and ops-daily-summary (scripts/wfgen/stages_m5.py, 23:55); no instance time zone check in workflows/main/main-daily-plan.json (its date as text); scripts/backup-loop.sh takes BACKUP_TIME in the setting; docker-compose.yml runs every container and n8n in UTC; `.env.example` and scripts/init-env.sh drop TZ and GENERIC_TIMEZONE; web times in the setting (web/src/lib/format.ts, web/src/server/db.ts; calendar dates stay text); Postgres started with `timezone=UTC` and `log_timezone=UTC` in docker-compose.yml (an older data directory said America/Chicago); the scheduled-video email in workflows/stage/stage-publish.json (scripts/wfgen/stages_m6.py) shows the time in the setting; tests/lint/test_compose_config.py checks every container and Postgres run in UTC
  - Do: FR-1718; plan.md, data-model.md, research.md, quickstart.md.
  - Verify: tests/db/test_timezone.py, tests/e2e/test_scheduling.py, web/tests/format.test.ts, tests/lint.
  - Evidence (2026-12-06): migration applied; local_now() and claim_daily_run() checked in a rolled-back transaction (offset 14 h for Etc/GMT-14, one claim per job and day, none before the time or while unset); web unit tests passed (110); lint tests passed (65); workflow lint clean; stack recreated with n8n in UTC and every service healthy; the web showed event times in America/Chicago; the production tick created the 2026-12-06 plan (no eligible channels) and ops-auth-health claimed its local day once (23:43 Chicago). tests/db/test_timezone.py and tests/e2e/test_scheduling.py not run yet.
  - Also fixed: main-daily-plan refused every plan with "date must be YYYY-MM-DD" (budget_today() reached n8n as a date object from main-production-tick and from its own Load), so no daily plan had been made.

## Phase 13: Lower AI cost (Operator decision 2026-12-07)

**Checkpoint**: web research runs on Claude Sonnet 5.5 and extraction on Claude Haiku 5.5; discovery
searches at most 3 times and skips candidates that mean the same as a known niche; research reuses the
channel's earlier research on similar topics; short answers reserve a small output budget.

---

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

## Notes

- [P] tasks touch different files and have no unfinished dependencies.
- Story labels map tasks to spec.md user stories for traceability.
- Commit after each task; export workflows before committing.
- No task creates real credentials, channel IDs, or provider prices; those come from the Operator.
- Stop at each milestone checkpoint and run `scripts/run-tests.sh`.
