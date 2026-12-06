<!--
Sync Impact Report
- Version change: 1.1.0 → 1.2.0 (MINOR)
- Reason: the Operator approved an admin dashboard in the web application on 2026-12-06
  (PROJECT_REQUIREMENTS.md "Operator Admin Dashboard — Approved Update"). Guidance in XII is
  materially expanded and the out-of-scope list is narrowed. Nothing is removed or redefined
  incompatibly; every deployment compliant with 1.1.0 stays compliant.
- Modified principles:
  - XII. Local Web Application (Interface Only): adds the Operator admin dashboard (operations
    controls, charts over at most 90 days, admin layout, bulk retry/abandon of at most 50 stopped
    videos) and read-only health probes of n8n and the renderer; write path, read-only role, single
    sign-in and secret rules unchanged; approvals stay one subject per request (stronger wording)
- Added sections: none
- Modified sections: Scope, Stack & Production Constraints (out of scope narrowed)
- Removed sections: none
- NON-NEGOTIABLE principles III, IV, V, VII: unchanged
- Dependent artifacts (not changed by this command):
  ⚠ PROJECT_REQUIREMENTS.md: record the approved update; "extensive administration dashboards"
  ⚠ specs/001-youtube-automation-pipeline/spec.md, plan.md, tasks.md, contracts/web-app.md:
    dashboard requirements, Constitution Check, tasks
  ✅ .specify/templates/*: read the constitution at run time; no change needed
- Deferred TODOs: none
-->
# AI-Powered YouTube Automation Platform Constitution

This constitution governs a locally hosted, single-operator n8n automation system that researches,
produces, and (after human approval) publishes videos to multiple YouTube channels, with a local
Next.js web application as the Operator's interface. It is not a SaaS product. Every rule below is
meant to be checked against a workflow export, a migration file, the Compose file, the database,
or a test run.

Keywords: **MUST** / **MUST NOT** are mandatory. **SHOULD** is the default; deviating requires a
written justification in the feature's `plan.md` Complexity Tracking table.

## Core Principles

### I. Modular n8n Workflow Design

n8n is the single orchestration layer. Workflows are small, single-purpose, and composed.

- No other component orchestrates. The web application (XII) MAY start or affect work only by
  calling an authenticated `ui-` webhook workflow; it MUST NOT call stage, capability, or
  integration workflows, provider APIs, or the renderer directly.

- Each pipeline stage (research, script, storyboard, images, clips, voiceover, captions,
  thumbnail, metadata, render, validation, review, upload, tracking) MUST be its own workflow,
  invoked from an orchestrator via the Execute Workflow node.
- Every sub-workflow MUST declare a documented input and output contract (JSON field list with
  types) in its workflow description, and MUST accept `video_id` and `channel_id` where the stage
  concerns a video.
- A workflow SHOULD NOT exceed 40 nodes; above 40 it MUST be split or justified in `plan.md`.
- Code nodes MUST be limited to data shaping and validation. They MUST NOT make network calls,
  read secrets, run FFmpeg, or exceed 100 lines; longer logic moves to a sub-workflow or to the
  rendering service.
- Video assembly and rendering MUST run in the dedicated FFmpeg service, never inside n8n.
- All workflows MUST be exported as JSON into the repository (`workflows/`) and committed; the
  repository copy is the source of truth, not the n8n UI.
- Workflow names MUST follow one documented naming convention that marks the workflow's role
  (orchestrator, stage, integration, operations).

Rationale: small workflows can be retried, tested, and replaced independently; a monolithic
canvas cannot.

### II. Maintainable, Reusable Integrations

Each external system (Google Drive, YouTube, PostgreSQL, rendering service, notification channel,
each AI capability) is reached through a reusable integration sub-workflow.

- Any operation used by more than one workflow (e.g. "upload file to Drive folder", "record cost",
  "update video status") MUST exist as exactly one shared sub-workflow; copies are not permitted.
- Every HTTP/API call MUST set an explicit timeout and MUST map failures to a normalized error
  object: `{ retryable: bool, code, message, provider }`.
- Provider rate limits and quotas (notably the YouTube Data API daily quota) MUST be recorded in
  configuration and checked before the call, not discovered by failure.
- Integration configuration (base URLs, model names, limits, folder roots) MUST come from
  environment variables or PostgreSQL configuration tables, never from values hardcoded in nodes.
- Prefer built-in n8n nodes; a community node or custom service needs a justification in
  `plan.md`.

Rationale: one implementation per integration means one place to fix, test, and rotate.

### III. Secure Credential Handling (NON-NEGOTIABLE)

- API keys and OAuth tokens MUST live only in the n8n encrypted credential store or in the
  git-ignored `.env` file. They MUST NOT appear in workflow JSON, Code nodes, PostgreSQL
  application tables, Google Drive, logs, notifications, or git history.
- `N8N_ENCRYPTION_KEY` MUST be set explicitly in `.env` and MUST be backed up separately from the
  database backups; losing it makes stored credentials unrecoverable.
- PostgreSQL MAY store a credential reference (n8n credential name or ID) per channel, never the
  secret itself.
- Each YouTube channel MUST have its own OAuth credential. OAuth scopes MUST be the minimum needed
  (YouTube upload/manage and readonly; Drive `drive.file` unless a broader scope is justified).
- `.env.example` MUST list every required variable with placeholder values; `.env` MUST be in
  `.gitignore`.
- Workflow exports MUST be checked for secrets before commit; an automated secret scanner SHOULD
  run as a pre-commit hook.
- The n8n editor and the web application MUST require login and MUST be bound to `127.0.0.1`
  unless remote access is explicitly documented and protected.
- The web application MUST NOT accept, store, or display provider API keys or OAuth tokens; they
  are entered only as n8n credentials.
- Secrets used by the web application (database password, n8n webhook secret, session secret,
  Operator password hash) MUST live only in `.env` (and, for the webhook secret, the matching n8n
  credential). They MUST be read only by server-side code and MUST NOT appear in browser-delivered
  code, HTML, URLs, or logs; environment variables exposed to the browser (e.g. `NEXT_PUBLIC_*`)
  MUST NOT hold secrets. An automated test MUST scan the built browser assets for secret values.
- The Operator password MUST be stored only as a slow, salted hash (argon2id or equivalent).
- A leaked or suspected-leaked secret MUST be rotated, and the rotation recorded in the runbook.

### IV. Channel Data & Asset Isolation (NON-NEGOTIABLE)

- Every video, asset, cost entry, approval, and upload record MUST carry a non-null `channel_id`
  foreign key. Records without a channel are rejected by the database.
- Each channel MUST have its own Google Drive folder tree
  (`YouTube-Automation/Channels/<Channel>/...`); a video's files MUST live only in its own
  `Daily-Production/YYYY-MM-DD/video-NNN-<topic>/` directory.
- Channel branding, voice, language, and content preferences MUST be read from that channel's
  configuration record; there are no implicit cross-channel defaults.
- Before any YouTube API write, the upload workflow MUST resolve the OAuth credential from the
  video's channel record and verify that the authenticated channel ID equals the stored
  `youtube_channel_id`; on mismatch it MUST abort and notify.
- Local scratch files on the renderer MUST be namespaced by channel and video and deleted after
  the artifacts are stored in Drive.
- Cross-channel reads are allowed only for global scheduling, budget, and summary reporting.
- New channels are added only through the documented channel-onboarding procedure; the system
  MUST NOT assume channels can be created through the YouTube API.

### V. Human Approval Before Public Exposure (NON-NEGOTIABLE)

- Human approval MUST be recorded before: activating a niche, associating a niche with a channel,
  and changing any video's YouTube privacy to public (or scheduling it to become public).
- Uploads MUST default to `private`. No code path, timeout, or fallback may auto-approve.
- An approval record MUST store: entity, decision, approver, timestamp, and a hash or version of
  the reviewed artifacts (final video file ID and metadata). If the video or its metadata changes
  after approval, the approval is void and review repeats.
- The publish step MUST read the approval record from PostgreSQL immediately before the privacy
  change and refuse to run without a matching, valid approval.
- Approval records MUST be written only by the n8n decision workflow, after it re-checks that the
  hashes the reviewer was shown equal the current ones. The web application MUST NOT write
  approvals or statuses itself, and MUST NOT offer bulk, default, or timed approval.
- An approval request MUST give the reviewer the preview link, title/description/tags, thumbnail,
  `quality_report.json`, and `cost_report.json`.
- Only videos that passed automated quality validation (see Production Constraints) may be sent
  for review.

### VI. AI Provider Abstraction

- Each AI capability (text/LLM, image, video clip, text-to-speech, transcription/alignment) MUST be
  called through one capability sub-workflow with a provider-neutral contract. Pipeline workflows
  MUST NOT call a provider API directly.
- Each capability response MUST include `provider`, `model`, usage units, and `cost_usd` (estimated
  and, where available, actual).
- The active provider and model per capability (and optionally per channel) MUST be selected by
  configuration. Switching providers, including replacing ElevenLabs for TTS, MUST require no edits
  to pipeline or orchestrator workflows.
- Each capability MUST have a zero-cost mock provider usable in tests and dry runs.
- Prompt templates MUST be versioned files in the repository (or versioned rows in PostgreSQL), and
  the prompt version used MUST be recorded with each generated artifact.
- Fallback to another provider or a cheaper model MAY happen only if that alternative is listed
  as approved in configuration.

### VII. Budget & Cost Enforcement (NON-NEGOTIABLE)

- Provider pricing MUST be stored in configuration (PostgreSQL), never hardcoded.
- The per-video cap (approved range $5–$10) and the global daily cap (approved range $15–$30)
  MUST be configuration values. The sum of channel allocations MUST NOT exceed the global daily
  cap; the configuration write is rejected otherwise.
- Every paid operation MUST run a pre-flight check: `spent_today + reserved + estimate` ≤ daily cap
  and `video_spent + estimate` ≤ per-video cap. If either fails, the operation MUST NOT run.
- Every paid call MUST write a cost-ledger row (provider, model, channel, video, stage, attempt
  number, estimated cost, actual cost when known). Retries are separate rows and count toward caps.
- On a budget breach the video MUST move to a `budget_blocked` status, the run MUST stop or switch
  to a pre-approved alternative, and a notification MUST be sent.
- The budget day boundary MUST use one explicitly configured timezone.
- Each video's `cost_report.json` MUST reconcile with its ledger rows.
- The daily production target (3 videos; 2 Shorts + 1 long-form) is a ceiling, not a quota: the
  scheduler MUST skip a slot rather than produce content that fails quality checks or the budget.

### VIII. Retries, Idempotency & Failure Recovery

- Every video MUST have a stable production key (`channel_id`, production date, slot), enforced
  unique in PostgreSQL, so a re-triggered schedule cannot create a second video for the same slot.
- Each stage MUST record its status (`pending`, `running`, `succeeded`, `failed`, `skipped`) and
  output references in PostgreSQL. A stage whose output already exists and is recorded as
  `succeeded` MUST NOT be re-run or re-billed on resume.
- Retries MUST apply only to errors flagged `retryable`, with exponential backoff and a configured
  maximum (default 3 attempts). Authentication, validation, and budget errors MUST NOT be retried.
- Concurrent runs for the same video MUST be prevented by a database lock or unique constraint.
- YouTube upload MUST be idempotent: record upload intent before calling the API, store the
  returned `youtube_video_id` immediately, and never upload a video that already has one.
- Every production workflow MUST have an n8n Error Workflow assigned that records the failure and
  sends a notification containing `video_id`, `channel_id`, stage, and n8n execution ID.
- A failed run MUST be resumable from its last succeeded stage after a container restart or
  provider outage, using a documented recovery procedure.

### IX. PostgreSQL Data Integrity

- Application data MUST live in its own database (or schema) separate from n8n's internal tables.
- Schema changes MUST be made only through versioned, ordered SQL migration files committed to
  the repository. Manual schema edits on the running database are prohibited.
- Tables MUST use primary keys, foreign keys, `NOT NULL` where a value is required, and `CHECK`
  constraints or enum types for statuses. Uniqueness rules (production key, Drive file IDs,
  `youtube_video_id`) MUST be database constraints, not workflow logic alone.
- Multi-row state changes (e.g. status change + cost ledger + approval) MUST run in a single
  transaction.
- Timestamps MUST be `timestamptz` stored in UTC; money MUST use `numeric`, never floating point.
- Drive folder IDs, file IDs, video status, and workflow execution state MUST be tracked in
  PostgreSQL; Drive is storage, not the system of record.
- Migrations MUST apply cleanly to an empty database before merge.
- The web application MUST connect with a dedicated read-only role (`SELECT` on application tables,
  no access to n8n's database, no DML or DDL). No function that writes data may be
  `SECURITY DEFINER` where that role can execute it. Data the web application shows MUST come from
  the application tables; it MUST NOT keep its own copy of production, approval, cost, or workflow
  state.

### X. Docker Deployment & Operational Reliability

- The whole system MUST run from a single Docker Compose file: n8n, PostgreSQL, the FFmpeg
  rendering service, and the Next.js web application. One-shot or helper containers (migrations,
  backups) are allowed when justified in `plan.md`. Redis is added only if n8n queue mode is
  adopted with a documented reason; the default is n8n regular execution mode.
- Image tags MUST be pinned to explicit versions; `latest` is prohibited.
- Every service MUST define a health check, `restart: unless-stopped`, persistent named volumes
  for state, and memory/CPU limits (the renderer at minimum).
- Only the n8n port and the web application port MAY be published, each bound to `127.0.0.1`.
  PostgreSQL and the renderer MUST be reachable only on the internal Compose network. The web
  application reaches n8n over the internal network.
- Container logs MUST use size-capped rotation; n8n execution-data pruning MUST be enabled with a
  documented retention period.
- PostgreSQL MUST be backed up at least daily with `pg_dump`, keeping at least 7 daily copies, and
  at least one copy MUST be stored off the Docker host's data volume. A restore MUST be tested
  before first production use and after any migration that changes existing tables.
- From a clean checkout, following the documented setup steps MUST bring all services to healthy.

### XI. Testing, Documentation & Observability

- Critical paths MUST have automated tests that run against mock providers at zero AI cost:
  budget pre-flight and breach handling, duplicate-run and duplicate-upload prevention, the
  approval gate, channel-credential verification, render output validation, and resume after
  failure.
- Each integration sub-workflow MUST have at least one success-path and one failure-path test.
- The rendering service MUST have automated tests for its job contract and output validation.
- The web application MUST have automated tests proving that every page and API refuses requests
  without a session and cross-origin state changes, that a decision made through it produces the
  same approval records as the n8n path (and is refused when the reviewed version changed), and
  that no secret value reaches browser-delivered files.
- A workflow change MUST pass its tests before it is imported into the instance used for real
  production.
- Every workflow MUST have a description stating purpose, inputs, outputs, credentials used, and
  failure behavior.
- The repository MUST contain runbooks for: installation and startup, adding and authorizing a
  channel, rotating credentials (including the web application's secrets), backup and restore
  (including recreating the web application's database role), recovering a failed run, and using
  the web application.
- Every stage execution MUST be traceable by `video_id`, `channel_id`, stage, n8n execution ID,
  status, start/end time, and cost, queryable from PostgreSQL.
- A daily production manifest per channel and a global daily summary (videos produced, skipped,
  failed, cost vs. caps) MUST be generated.

### XII. Local Web Application (Interface Only)

The Next.js + TypeScript web application is the Operator's interface: production overview, niche
and channel-link review, video review and approval, channel management, topic and content views,
workflow monitoring and production history, schedule, budget, and provider settings, and the
Operator admin dashboard described below.

- It reads state from PostgreSQL through the read-only role (IX) and changes state only by calling
  authenticated n8n `ui-` webhooks (I). Each webhook MUST authenticate the caller with a shared
  secret credential before any node runs, MUST validate input again, and MUST record the change as
  an event.
- Calls to n8n MUST be made from server-side code over the internal network; browser code MUST
  NOT call n8n or hold any credential (III).
- Long-running work (research, generation, rendering, upload) MUST NOT run in the web application.
- State changes MUST use non-GET requests from the application's own origin, behind the Operator
  session. There is one Operator sign-in; user accounts and roles are out of scope.
- Files shown for preview MUST be limited to recorded assets inside the working volume, mounted
  read-only.
- The Operator admin dashboard MAY provide: operations controls (pause and resume all production,
  run today's plan, run housekeeping, check every channel's authorization, request a backup);
  charts and trends over at most the last 90 days, computed on request from the existing tables
  (no second copy of the data, IX); an admin layout (navigation, dark mode, automatic refresh,
  searchable paged tables); and bulk retry or abandon of stopped videos, at most 50 per request,
  each video handled by exactly the rules of the single action. Every dashboard control is an
  authenticated `ui-` webhook call like any other change.
- Approvals, rejections and publish decisions MUST stay one subject per request; no bulk or
  default decision exists (V).
- The web server MAY read the health endpoints of n8n and the renderer over the internal network
  (GET, no production data). It MUST NOT call any other renderer endpoint.

Rationale: a thin, read-mostly interface keeps n8n the only place where work and rules run, so the
interface cannot become a second, unreviewed path around approvals, budgets, or credentials.

## Scope, Stack & Production Constraints

**Fixed stack**: self-hosted n8n, PostgreSQL, Google Drive for assets, a dedicated FFmpeg rendering
service, a Next.js + TypeScript web application as the Operator interface, Docker Compose on a
local machine. Replacing any of these is a MAJOR amendment.

**Out of scope** unless a later amendment justifies it: commercial SaaS features, multi-tenant
design, multiple user accounts, enterprise RBAC, business-intelligence tooling beyond the admin
dashboard's charts (XII), data export to or external analytics services, additional microservices,
Kubernetes or cloud orchestration, and paid observability or secrets SaaS. New web application features MUST
stay within XII and be justified in the feature's `plan.md`.

**Simplicity**: each new service, container, or external dependency MUST be justified in the
feature's `plan.md` Complexity Tracking table, including the simpler alternative rejected.

**Automated quality validation** — a video MUST pass all of these before review:

- Shorts: 9:16 vertical (1080×1920), 30–60 seconds. Long-form: 16:9 (1920×1080), 5–10 minutes.
- Audio track present, non-silent, and the same length as the video within 0.5 seconds.
- Captions present in SRT, VTT, and JSON; cue timing within 300 ms of the voiceover alignment.
- Every expected artifact exists in the video's Drive folder and its file ID is recorded.
- Script passed the factual/quality check stage, with sources saved in `research_sources.json`.
- Topic is not a duplicate or near-duplicate of the channel's prior videos (similarity check
  against stored topics/titles with a configured threshold).

Results MUST be written to `quality_report.json`. Thresholds are configuration values.

## Development Workflow & Quality Gates

1. Features follow the Spec Kit flow: specify → clarify (as needed) → plan → tasks → implement.
2. Every `plan.md` MUST complete the Constitution Check against Principles I–XII. Each failed gate
   is either fixed or recorded in Complexity Tracking with a justification.
3. A change is mergeable only when:
   - workflow JSON exports, migrations, and Compose changes are committed together;
   - affected tests pass against mock providers;
   - no secrets are present in the diff;
   - runbooks and workflow descriptions reflect the change.
4. Real-provider test runs MUST go through the budget pre-flight like production runs.
5. Changes to the approval gate, budget enforcement, credential handling, upload idempotency, or
   the web application's authentication or write path require the operator's explicit review
   before import into the production instance.

## Governance

This constitution supersedes other project practices. Where a spec, plan, or task conflicts with
it, the constitution wins until it is amended.

**Amendments**: proposed by editing this file (via `/speckit-constitution`), with a Sync Impact
Report listing changed principles, the version bump, and any migration steps for existing
workflows or data. Amendments take effect when committed.

**Versioning** (semantic):

- MAJOR: a principle is removed or redefined incompatibly, or a fixed stack component changes.
- MINOR: a principle or section is added, or guidance is materially expanded.
- PATCH: clarifications and wording fixes with no change in meaning.

**Compliance review**: every `plan.md` Constitution Check and every merge verifies compliance.
Non-negotiable principles (III, IV, V, VII) cannot be waived through Complexity Tracking; they
change only by amendment. The operator SHOULD review this constitution against the running system
at least once per quarter and after any incident involving cost overrun, wrong-channel upload,
unapproved publication, or credential exposure.

**Version**: 1.2.0 | **Ratified**: 2026-12-02 | **Last Amended**: 2026-12-06
