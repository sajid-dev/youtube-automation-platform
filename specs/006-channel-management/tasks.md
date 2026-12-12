# Tasks: Channel management

**Feature ID**: 006 · **Original IDs**: F2, US7 · **Status**: 7 of 9 tasks checked, 2 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 2: Milestone 2 — Channel and storage setup

- [X] T018 Create discovery and channel tables, the reserved `_global` channel row, and the allocation trigger in db/migrations/20261202000004_channels.sql
  - Depends: T017
  - Files: `db/migrations/20261202000004_channels.sql`
  - Do: per data-model.md: `niches.name`, `niches.status`, `niches.scores` (five criteria CHECK), `niches.overall_score`, `niches.risk_flags`, `niches.content_pillars` (3–7 items), `niches.example_topics` (≥ 3), `niches.discovery_run_key`, `niches.approved_at`; `niche_evidence.niche_id`, `niche_evidence.url`, `niche_evidence.title`, `niche_evidence.summary`, `niche_evidence.source_type`, `niche_evidence.metrics`, `niche_evidence.retrieved_at`; `channels.slug`, `channels.display_name`, `channels.status`, `channels.niche_id`, `channels.youtube_channel_id`, `channels.adapter_workflow_id`, `channels.credential_ref`, `channels.language`, `channels.voice`, `channels.branding`, `channels.made_for_kids`, `channels.allowed_formats`, `channels.allocation_weight`, `channels.daily_budget_usd` (sum trigger vs `settings` daily cap, FR-1406), `channels.drive_root_folder_id`, `channels.last_auth_check_at`, `channels.last_auth_ok`; `drive_folders.channel_id`, `drive_folders.path`, `drive_folders.drive_folder_id`, `drive_folders.parent_id`; add FK `provider_configs.channel_id`. Insert `_global` with `status = system`.
  - Verify: T023 tests: active channel without niche, YouTube ID, or adapter rejected; allocation sum over cap rejected; `_global` cannot become active.
  - Done: migration applies; `_global` present.
- [X] T032 [US7] Create the per-channel YouTube adapter template (operations `api_request`, `upload_video`; channel-ID check first) and a mock adapter in workflows/templates/int-youtube-adapter.template.json and workflows/int/int-youtube-adapter--mock.json
  - Depends: T027
  - Files: `workflows/templates/int-youtube-adapter.template.json`, `workflows/int/int-youtube-adapter--mock.json`
  - Do: every call first runs `channels.list?mine=true` and aborts with `channel_mismatch` when the ID differs from the expected `youtube_channel_id` passed in; scopes `youtube.upload` + `youtube.force-ssl`; no other logic (research R3). Mock adapter returns a configurable channel ID and fake video IDs.
  - Verify: covered by T037 and T093.
  - Done: template ready for onboarding.
  - Implemented (Milestone 2): adapter also has `channel_check`. The per-channel copy and its credential (scopes `youtube.upload` + `youtube.force-ssl`) are created by `scripts/new-channel-adapter.sh` instead of manual duplication. Live YouTube not verified.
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
  - Do: n8n Form (Basic Auth credential `review-basic-auth`) with fields from [contracts/review-webhooks.md](../012-human-approval-and-stories/contracts/review-webhooks.md) "Forms"; only approved niches selectable; creates `Channels/<Name>/{Brand,Content-Calendar,Daily-Production}`; stores logo/font in `Brand/` via `int-drive-file`; submitting records a pending niche-to-channel link for review; the channel stays `onboarding` until that link is approved on the review page and "verify" runs `ops-auth-health` successfully, then `active` (FR-203–206, FR-1201).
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

## Phase 3: Milestone 3 — Niche discovery and scheduling

- [X] T121 [US8] Build channel management pages in web/src/app/channels/page.tsx and web/src/app/channels/[id]/page.tsx
  - Depends: T055, T118, T127
  - Files: as named, `web/src/server/queries/channels.ts`, `tests/web/test_channels.py`
  - Do: per [contracts/web-app.md](../015-web-operator-console/contracts/web-app.md): status, `last_auth_check_at` / `last_auth_ok`, niche, allocation weight, Drive folder, today's videos and spend; verify, pause, resume, and produce-now (format) through `POST /api/actions`; "Register channel" links to the unchanged n8n form `http://localhost:5678/form/channel-onboarding` (FR-1702).
  - Verify: each action made in the web application produces the same rows and events as the webhook called directly; a full day's mix refuses produce-now with the message.
  - Done: responsibility 2 covered without SQL.
  - Completed (Milestone 3): Produce now works (T055); a full day's mix refuses it with the message (`tests/web/test_channels.py`).

## Phase 13: Lower AI cost (Operator decision 2026-12-07)

- [ ] T152 Register a niche's channel from its page: web/src/app/niches/[id]/page.tsx ("Register the channel (n8n form)" for an approved niche with a chosen name and no channel); web/src/server/queries/channels.ts (`onboardingFormUrl` with the niche, name and slug as query parameters); workflows/ui/ui-channel-onboarding.json (hidden field `niche`, Approved niches filtered by it, Niche from link? skips the Choose niche page).
  - Do: FR-209; contracts/review-webhooks.md (Forms kept in n8n), contracts/web-app.md (/niches/[id]).
  - Verify: web/tests/channels.test.ts; tests/web/test_niches.py (test_approved_niche_page_shows_only_the_approved_channel_name, link); the form opened from the link shows the name and slug and registers the channel without the niche page.
- [ ] T160 Channel workflow from the niche page and Force change name (FR-209, FR-210; Operator decision 2026-12-07): db/migrations/20261207000026_channel_workflow.sql (niche `adapter_*` columns; `niche_channel_name_problem(.., force)` locks the name once the workflow or channel exists; `channel_workflow_plan()`, `record_channel_workflow()`; backfill from script-made channels), docker-compose.yml (n8n public API on, Swagger UI off), scripts/setup-credentials.sh (`n8n-api`: scoped owner API key), scripts/wfgen/channel_adapter.py → workflows/ui/ui-channel-adapter.json (credential, workflow from the embedded template, publish, record, archive the old one; undo on failure; `channel_workflow_failed`), workflows/ui/ui-review-decision.json (`create_channel_workflow`, `force_channel_name`; Name?/Suggest? replaced by the Route? switch), workflows/ui/ui-channel-onboarding.json (Adapter workflow ID defaults to the niche's; `credential_ref` from the niche), web/src/app/niches/[id]/page.tsx (Channel section: Create workflow / Workflow created, locked name, Force change name…, Register only once the workflow exists), web/src/components/channel-name-form.tsx (`force`), web/src/server/schemas.ts, web/src/server/queries/niches.ts, web/src/server/queries/channels.ts (`n8nUrl`, workflow ID in the form link).
  - Do: spec.md (decision, FR-209, FR-210), data-model.md, contracts/review-webhooks.md, contracts/web-app.md (/niches), plan.md (D15), docs/runbooks/channel-onboarding.md, installation.md (`n8n-api`), web-app.md.
  - Verify: tests/db/test_channel_workflow.py, tests/web/test_niches.py (channel workflow tests), tests/lint/test_channel_adapter_flow.py, web/tests/schemas.test.ts, web/tests/channels.test.ts.
  - Not yet verified: tests/web/test_niches.py (not run).
