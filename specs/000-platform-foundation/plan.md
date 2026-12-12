# Implementation Plan: End-to-End AI YouTube Production and Publishing Automation

**Feature ID**: 000 · **Original IDs**: Shared; US2; SC-001–012 · **Status**: 14 of 15 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

**Branch**: `001-youtube-automation-pipeline` (spec directory; work is on `main`) | **Date**: 2026-12-02 |
**Spec**: [spec.md](../README.md)

**Input**: Feature specification from `specs/001-youtube-automation-pipeline/spec.md`, the
clarifications recorded there (session 2026-12-02), `PROJECT_REQUIREMENTS.md` (including the
"Next.js Web Application" architecture update and the "Operator Admin Dashboard" update of
2026-12-06), and the constitution v1.2.0 (amended 2026-12-02 for the web application and 2026-12-06
for the admin dashboard, principle XII).

**Companion documents**: [research.md](research.md) (decisions and alternatives),
[data-model.md](data-model.md) (tables), [contracts/](contracts-index.md) (interfaces),
[quickstart.md](quickstart.md) (validation guide).

## Summary

A locally hosted n8n system produces up to three videos a day (two Shorts, one long-form) across
several YouTube channels, holds each one for the Operator's approval, then publishes it. n8n
orchestrates everything; PostgreSQL holds all state, costs, and approvals; Google Drive holds every
generated file; a small dedicated rendering service runs FFmpeg; Docker Compose runs it all on the
Operator's Mac.

The core design choice is a **database state machine driven by a 2-minute tick**: each video moves
through 17 stages recorded in PostgreSQL, each stage is an independent n8n workflow with one input
and output contract, and long external jobs (video clips, rendering) are submitted and polled
rather than waited on. This gives restart recovery, retries, budget gating, and duplicate
prevention in one place. AI providers sit behind five capability workflows (text, web research,
image, video clip, voiceover) that also enforce the budget, so pipeline stages never call a
provider directly. First providers: Claude (text and research), fal.ai (images and clips),
ElevenLabs (voiceover).

**Architecture update (2026-12-02)**: a Next.js + TypeScript web application (`web` service) is
the Operator's interface. It **reads** state directly from PostgreSQL through a read-only role and
**writes nothing itself**: every decision, action, and settings change is a server-side call to an
n8n webhook protected by a shared header secret, so validation, approval rules, and event
recording stay in n8n and the database. The planned n8n HTML review page is replaced by web pages;
no completed workflow changes behavior. Details: section 14.

## Technical Context

**Language/Version**: n8n workflows (JSON exports; n8n image tag pinned at setup to the then-current
stable release); SQL for PostgreSQL 17; Python 3.12 for the rendering service and the test and lint
scripts; POSIX shell for operations scripts; TypeScript 5 on Node.js 24 LTS for the web
application (Next.js 16 App Router, React 19; exact versions pinned in `web/package.json` and the
`web/Dockerfile` base image at implementation time).

**Primary Dependencies**: n8n; PostgreSQL 17 with `pg_trgm`; dbmate (migrations); FFmpeg (Debian
package), FastAPI, uvicorn, Pillow (renderer); external services: Anthropic Messages API, fal.ai,
ElevenLabs, YouTube Data API v3, Google Drive API v3, SMTP (outbound email). Web application:
Next.js, `pg` (node-postgres), `iron-session` (sealed session cookie), Node's built-in `crypto.scrypt`
(password hash check), `zod` (input validation); Vitest for unit tests.

**Storage**: PostgreSQL databases `ytauto` (application) and `n8n` (n8n internals) on one server;
Google Drive (assets, system of record for files); Docker volume `work` (working copies, cache);
host folder `./backups` (database dumps).

**Testing**: pytest (renderer unit and contract tests, database constraint tests, end-to-end
workflow tests driven through the n8n CLI against a separate test stack with mock providers);
`scripts/check_workflows.py` (workflow lint); `gitleaks` pre-commit hook.

**Target Platform**: macOS host (the Operator's computer) with Docker Desktop; Linux containers
(arm64 or amd64).

**Project Type**: Workflow automation project: n8n workflows plus one small media service and one
local web application (UI and server-side application API only).

**Performance Goals**: 3 videos per day; Short render ≤ 10 minutes and long-form render ≤ 60
minutes on 3 CPUs; all three videos ready for review within 6 hours of the daily start (SC-001);
at most 2 minutes idle between consecutive stages of a video.

**Constraints**: Local only (n8n and the web application bound to `127.0.0.1`, no inbound internet); default caps $5 per
Short, $10 per long-form, $30 per day; YouTube API quotas; Docker Desktop with at least 4 CPUs and
8 GB RAM (6 CPUs / 10 GB recommended); CPU-only FFmpeg.

**Scale/Scope**: 1 Operator; 1–5 channels; about 90 videos a month; about 45 workflows plus one
adapter per channel; 20 application tables; Drive growth about 0.5–1 GB per day.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design (below).*

| Principle | How this plan complies | Status |
| --------- | ---------------------- | ------ |
| I. Modular n8n workflows | One workflow per stage; contracts in [contracts/stage-workflow.schema.json](contracts/stage-workflow.schema.json); orchestration split into tick, advance, daily plan; Code nodes only shape data; FFmpeg only in `renderer`; all workflows exported to `workflows/`; prefixes `main-`, `stage-`, `cap-`, `int-`, `ui-`, `ops-`, `test-`; lint enforces ≤ 40 nodes and ≤ 100-line Code nodes. The web application orchestrates nothing: it reads state and calls `ui-` webhooks, so n8n stays the single orchestration layer | Pass |
| II. Reusable integrations | One shared workflow per external operation (`int-drive-*`, `int-youtube`, `int-renderer`, `int-notify`, `int-budget`); every HTTP call has a timeout and returns the normalized error object; quotas in `provider_quotas`; configuration in tables and `.env` | Pass |
| III. Credentials (non-negotiable) | Secrets only in n8n credentials and `.env`; per-channel YouTube credential; `drive.file`, `youtube.upload`, `youtube.force-ssl` scopes; `N8N_ENCRYPTION_KEY` explicit and stored separately; editor on `127.0.0.1` with login; web application on `127.0.0.1` with Operator sign-in; `ui-` webhooks require the `web-api-auth` header secret held only in `.env` and the n8n credential store; no secret in browser code (`server-only` modules, no `NEXT_PUBLIC_` secrets, automated bundle scan); provider keys never entered in the web application; env access blocked in nodes; gitleaks + workflow lint | Pass |
| IV. Channel isolation (non-negotiable) | `channel_id NOT NULL` on videos, assets, cost entries, approvals, publications; per-channel Drive tree; adapter verifies authenticated channel ID before every YouTube write; work files under `/work/<channel>/<date>/<video>/`. Records that precede any channel (niche discovery costs, niche approvals) belong to a reserved system channel row (`_global`) that can never be eligible or upload | Pass (see Complexity Tracking) |
| V. Human approval (non-negotiable) | `approvals` with artifact hashes; `stage-publish` re-checks the approval and hashes immediately before any privacy change, and is the only step that sets public or `publishAt`; uploads always private; no auto-approve path; only validated videos reach review; web decisions go through the same `ui-review-decision` hash re-check, so the web application adds no approval path | Pass |
| VI. AI provider abstraction | `cap-llm`, `cap-web-research`, `cap-image`, `cap-video-clip`, `cap-tts`; provider and model from `provider_configs`; every response returns provider, model, usage, cost; `mock` provider in every capability; prompts versioned in `prompts/`, version stored with each asset; fallbacks only from configured approved list | Pass |
| VII. Budget (non-negotiable) | `provider_pricing` table; per-format caps and daily cap in `settings`; `budget_reserve()` / `budget_settle()` in one transaction per paid call, called inside `cap-*`; retries are separate ledger rows; `budget_blocked` status + notification; explicit timezone; allocation sum enforced by trigger; cost report reconciled at packaging | Pass |
| VIII. Retries, idempotency, recovery | Unique production key; `stage_runs` per attempt; leases instead of long executions; retry only `retryable` errors with backoff (default 3); upload intent + adopt-existing guard; Error Workflow on every `main-`/`stage-`/`ops-` workflow; resume from last succeeded stage after restart | Pass |
| IX. PostgreSQL integrity | Separate `ytauto` database; dbmate SQL migrations; PK/FK/NOT NULL/CHECK/enum types; uniqueness for production key, Drive file IDs, YouTube IDs; multi-row changes inside SQL functions; `timestamptz` UTC; `numeric` money; migrations tested on empty DB | Pass |
| X. Docker reliability | Single Compose file; pinned tags; health checks, `restart: unless-stopped`, named volumes, resource limits; n8n **and the web application** published on `127.0.0.1` only; capped log rotation; execution pruning; daily `pg_dump` (14 kept) to host folder; restore test before go-live | Pass (v1.1.0: `web` is one of the named services; n8n and web ports may be published on `127.0.0.1`) |
| Scope (fixed stack; out of scope: multiple accounts, RBAC, BI beyond the dashboard charts, data export, extra microservices) | The web application is part of the fixed stack and stays within XII (v1.2.0): overview, review and approval, channel and provider management, content views, monitoring and history, and the admin dashboard (operations controls, trends, bulk recovery); one Operator sign-in; no other new service | Pass |
| XII. Local web application (interface only) | Reads through `ytauto_web` (SELECT only); every change through Header-Auth `ui-` webhooks that re-validate and log events; server-side calls over the internal network; no long work in `web`; POST-only, same-origin changes behind the session; previews limited to recorded assets on the read-only `work` mount (section 14) | Pass |
| XI. Testing, docs, observability | Mock-provider tests for budget, duplicates, approval gate, channel check, render validation, resume; success and failure test per integration; renderer contract tests; runbooks listed under Project Structure; `stage_runs` + `events` trace every stage; daily manifests and global summary | Pass |

**Gate result**: PASS against constitution v1.2.0 (principles I–XII). The web application conflict
with 1.0.0 (principle X, Scope) was resolved by the amendment of 2026-12-02 (task T111). Five items
need justification under the simplicity rule (Complexity Tracking). No non-negotiable principle is
waived; III and V were made stricter by the amendment.

## Architecture

### 1. Overall system architecture

```mermaid
flowchart LR
  subgraph Host["Operator's Mac (Docker Desktop)"]
    subgraph Compose["docker compose project: ytauto"]
      WEB["web<br/>Next.js UI + server API<br/>(127.0.0.1:3000)"]
      N8N["n8n<br/>orchestration, workflows,<br/>editor (127.0.0.1:5678)"]
      PG[("PostgreSQL 17<br/>db: ytauto (app)<br/>db: n8n (internal)")]
      R["renderer<br/>FFmpeg + Pillow<br/>(internal only)"]
      BK["backup<br/>daily pg_dump"]
      MG["migrate<br/>dbmate (one-shot)"]
      W[("volume: work<br/>/work/&lt;channel&gt;/&lt;date&gt;/&lt;video&gt;")]
    end
    BF[("./backups<br/>host folder")]
    OP(["Operator browser<br/>localhost only"])
  end
  subgraph Cloud["External services (outbound only)"]
    CL["Claude API<br/>text + web search"]
    FAL["fal.ai<br/>images + clips"]
    EL["ElevenLabs<br/>voiceover"]
    YT["YouTube Data API<br/>research, upload, publish"]
    GD["Google Drive<br/>asset storage"]
    SM["SMTP<br/>notifications"]
  end
  OP -->|sign-in, review, settings| WEB
  OP -.->|editor, credentials| N8N
  WEB -->|read-only role| PG
  WEB -->|ui- webhooks + header secret| N8N
  WEB -.->|read-only previews| W
  N8N <--> PG
  N8N <-->|HTTP jobs| R
  N8N --- W
  R --- W
  MG --> PG
  BK --> PG
  BK --> BF
  N8N --> CL & FAL & EL & YT & GD & SM
```

- **Networks**: `backend` (internal, no internet) joins postgres, renderer, backup, migrate, n8n,
  web; `egress` (default bridge) joins n8n and web (Docker publishes ports only on a non-internal
  network). The renderer and database cannot reach the internet; the web application makes no
  outbound calls by design (telemetry disabled).
- **Data placement**: PostgreSQL is the system of record for state, IDs, costs, approvals; Drive
  is the system of record for files; `/work` is a disposable working copy that can be rebuilt from
  Drive.

### 2. n8n workflow structure and responsibilities

**Layers**

1. **Orchestration (`main-`)**: decide what runs next; never call providers.
2. **Stages (`stage-`)**: one production stage each; same input/output contract; call
   capabilities and integrations; record assets.
3. **Capabilities (`cap-`)**: one per AI capability; choose provider from configuration; reserve
   and settle budget; return normalized results; include a `mock` provider.
4. **Integrations (`int-`)**: one per external system operation (Drive, YouTube, renderer, email,
   budget, events, prompts).
5. **Operator interface (`ui-`)**: authenticated JSON webhooks called by the web application
   (decisions, actions, settings) and the existing onboarding form. Pages are in the web
   application (section 14), not in n8n.
6. **Operations (`ops-`)**: error handler, health checks, daily summary, housekeeping.

**Production flow (per video)**

```mermaid
flowchart TD
  P[planned] -->|tick claims, budget fits| TS[topic_select] --> RS[research] --> SW[script_write] --> SC[script_check]
  SC -->|fails, attempts left| SW
  SC --> SB[storyboard] --> IM[images] --> VC[video_clips<br/>async]
  VC --> VO[voiceover] --> CA[captions] --> TH[thumbnail] --> MD[metadata]
  VO -->|length far out of range| SW
  MD --> RN[render<br/>async] --> VA[validate]
  VA -->|technical failure, 1 auto-fix| RN
  VA --> PK[package] --> RR[review_request] --> RV{{Operator review}}
  RV -->|approve| UP[upload<br/>private] --> PB[publish<br/>wait processing,<br/>apply choice]
  RV -->|reject| RJ[rejected]
  PB --> DONE[published]
```

Any stage can end the video in `failed`, `budget_blocked`, `quality_failed`, or `skipped`; the
Operator can retry from the failed stage or abandon it.

**Tick and lease mechanics**

- `main-production-tick` (every 2 minutes) first runs `main-daily-plan` if today's plan is due (date
  and start time in `settings.timezone`), then claims up to
  `max_parallel_videos` (default 2) videos whose status is `planned`, `producing`, or `approved`/
  `publishing`, whose `next_attempt_at` has passed, and whose lease is free
  (`SELECT … FOR UPDATE SKIP LOCKED`). It sets a 20-minute lease and calls `main-advance-video` for
  each.
- `main-advance-video` loops: find the next stage, create a `stage_runs` row, call the stage
  workflow by ID (map in `settings.stage_workflows`), apply the outcome, renew the lease, continue.
  It stops on `waiting`, a terminal outcome, `ready_for_review`, or after 45 minutes.
- A planned video starts only if the format's estimated cost fits both its cap and the remaining
  daily budget (spec BR-302).
- On-demand videos (`produce_now`) take a slot of their date: refused once that format's count for
  the date reaches the configured mix (skipped excluded); the daily plan allocates only what remains
  (spec FR-307).
- `settings.timezone` is the one time zone (Operator decision 2026-12-06, FR-1718), set on the web
  Settings page: planning, the budget day, `daily_start_time`, the 05:00 authorization check and the
  23:55 daily summary (5-minute ticks that claim their local day once with `claim_daily_run()`,
  table `schedule_runs`), the backup loop's `BACKUP_TIME` (`local_now()`) and the times on the web
  pages. The containers, n8n (`GENERIC_TIMEZONE`), Postgres (`-c timezone=UTC -c log_timezone=UTC`) and
  the logs run in UTC; `.env` has no time zone. `stage-publish` writes a scheduled time in the setting.
  `main-daily-plan` refuses to plan and notifies only while the setting is unset.

### Workflow inventory

| # | Workflow | Trigger | Responsibility | Spec |
| - | -------- | ------- | -------------- | ---- |
| **Central orchestration** |
| 1 | `main-production-tick` | Schedule, 2 min | Daily-plan catch-up; claim ready videos with leases; launch `main-advance-video`; poll async stages | FR-404, FR-1604–1605 |
| 2 | `main-advance-video` | Execute Workflow | Run stages in order for one video; apply outcomes, retries, backoff; renew lease | FR-404, FR-1601–1602 |
| **Niche discovery and evaluation** |
| 3 | `main-niche-discovery` | Web application action `run_niche_discovery` (via `ui-review-decision`); optional schedule (off by default) | Generate candidate niches (`cap-web-research`), gather YouTube public stats (`int-youtube-research`), score five criteria, pillars, example topics, evidence; save as `recommended`; notify. At most 3 searches; candidates that mean the same as a known niche (name embeddings, `cap-embed`) are dropped before the YouTube searches and the evaluation | FR-101–106, FR-110, FR-111 |
| **Daily scheduling** |
| 4 | `main-daily-plan` | Called by `main-production-tick` once `daily_start_time` has passed in `settings.timezone` | Check authorizations (`ops-auth-health`); pick eligible channels; allocate the slots still open for the date (configured total and mix minus videos already created, including on-demand ones) by weights and long-form rotation; create `videos` in `planned` with production keys; record skips; update content calendar | FR-301–307, FR-207 |
| **Topic research** |
| 5 | `stage-topic-select` | Stage | Candidate topics from pillars; YouTube stats for the top few; duplicate filter (`pg_trgm` + judge); choose topic or skip slot | FR-107, FR-109 |
| 6 | `stage-research` | Stage | Web research with sources from search results; ≥ 2 independent sources; `research_sources.json`. Earlier research of the channel on a topic of similar meaning (`research_memory()`) is offered for reuse and the search budget drops to 2 | FR-108, FR-112, BR-104 |
| **Script generation** |
| 7 | `stage-script-write` | Stage | Structured script (hook, sections, claims linked to sources) at the format's word target; `script.md` | FR-501 |
| 8 | `stage-script-check` | Stage | Separate fact and quality check; on failure send feedback to `script_write` (max 2 retries) | FR-502–503 |
| **Storyboard generation** |
| 9 | `stage-storyboard` | Stage | Covers both "storyboard" and "scene and shot plan" in spec FR-404: scenes, narration split, visual type, prompts, motion, on-screen text, shot plan; clip limit; `storyboard.json`; `scenes` rows | FR-504–506, BR-502 |
| **Image generation** |
| 10 | `stage-images` | Stage | One image per scene via `cap-image`; renderer image check; regenerate failures; resumes per scene | FR-601, FR-604 |
| **Video clip generation** |
| 11 | `stage-video-clips` | Stage (async) | Submit image-to-video jobs for eligible scenes; poll on later ticks; fallback to image motion on failure or budget | FR-602–603 |
| **Voiceover generation** |
| 12 | `stage-voiceover` | Stage | Per-scene TTS with timestamps via `cap-tts`; measure durations; speed adjust or send back to script; `voiceover.mp3` via renderer concat | FR-701–703 |
| **Caption generation** |
| 13 | `stage-captions` | Stage | Renderer builds SRT, VTT, JSON (and ASS for Shorts) from alignment; timing check | FR-704–705 |
| **Thumbnail and metadata generation** |
| 14 | `stage-thumbnail` | Stage | Thumbnail text + background image; renderer composes 1280×720 (≤ 2 MB) | FR-801 |
| 15 | `stage-metadata` | Stage | Title, description, tags, hashtags, category, audience, synthetic-content default; limit checks | FR-802–805 |
| **FFmpeg rendering** |
| 16 | `stage-render` | Stage (async) | Build render spec; submit renderer job; poll; store `final_video.mp4` | FR-901–906 |
| **Quality validation** |
| 17 | `stage-validate` | Stage | Probe; format, duration, audio, A/V length, caption timing, artifact presence, content checks; one auto re-render for technical failures; `quality_report.json` | FR-1001–1006 |
| **Google Drive archival** |
| 18 | `stage-package` | Stage | Upload remaining artifacts; `cost_report.json`; update channel/day `manifest.json`; delete the renderer scratch (`intermediate/render/`) once everything is stored | FR-1102–1105, FR-1408 |
| 19 | `int-drive-folder` | Execute Workflow | Ensure a folder path exists (cache in `drive_folders`, then search, then create) | FR-1101, FR-204 |
| 20 | `int-drive-file` | Execute Workflow | Store or replace a file in place, download a file to `/work`, record IDs and hashes in `assets` | FR-1103, FR-1106 |
| **Human approval** |
| 21 | `stage-review-request` | Stage | Send the review notification with Drive links and the local review address; set status `ready_for_review` | FR-1202 |
| 22 | ~~`ui-review-page`~~ | — | **Replaced by the web application** (section 14): pending videos, niches, channel links, needs attention, channels. Never built, so nothing is removed | FR-1203, FR-1702 |
| 23 | `ui-review-decision` | Webhooks POST `/webhook/ui/decision` and `/webhook/ui/action` (Header Auth `web-api-auth`, JSON) | Validate current hashes; write `approvals`; set video `approved` / `rejected`; activate niche / link; Operator actions (retry, abandon, niche discovery, verify, pause, resume, produce now) | FR-1201, FR-1203–1206, FR-1606, FR-1703 |
| 24 | `ui-channel-onboarding` | n8n Form (Basic Auth) — **unchanged**; the web application links to it | Register a channel, upload brand assets, create Drive tree; status `onboarding` until verified; `channel-verify` form kept as a fallback | FR-203–206 |
| 25 | `ui-settings` | Webhook POST `/webhook/ui/settings` (Header Auth `web-api-auth`, JSON) | Edit caps, mix, start time, allocations, thresholds, provider configs, prices, quotas with validation; caps above the approved maximums ($10 per video, $30 per day) are rejected | FR-304, FR-1402, FR-1406, FR-1702 |
| **YouTube upload** |
| 26 | `stage-upload` | Stage | Verify channel; record intent; adopt-or-upload private (never with `publishAt`); captions; thumbnail; store ID and URL | FR-1301–1302, FR-1304, FR-1306 |
| 27 | `stage-publish` | Stage (async) | Poll processing; re-check approval and hashes; then make public, set `publishAt`, or keep private; notify | FR-1303, FR-1305, FR-1307 |
| 28 | `int-youtube` | Execute Workflow | Route YouTube calls to the channel's adapter; quota accounting; error normalization | FR-205, FR-1306 |
| 29 | `int-youtube-adapter--<slug>` | Execute Workflow | Per-channel credential holder: `api_request`, `upload_video`; channel-ID check | R3 |
| 30 | `int-youtube-research` | Execute Workflow | Public YouTube data with the API key (search, video and channel statistics) | FR-101, FR-110 |
| **AI capabilities** |
| 31 | `cap-llm` | Execute Workflow | Claude Messages (structured JSON); budget reserve/settle; mock | FR-501–506, FR-802 |
| 32 | `cap-web-research` | Execute Workflow | Claude with web search; sources from result blocks; mock | FR-101, FR-108 |
| 33 | `cap-image` | Execute Workflow | fal.ai image generation; mock | FR-601, FR-605 |
| 34 | `cap-video-clip` | Execute Workflow | fal.ai queue submit / poll / fetch; mock | FR-602 |
| 35 | `cap-tts` | Execute Workflow | ElevenLabs with timestamps; mock | FR-701–702 |
| **Cost tracking** |
| 36 | `int-budget` | Execute Workflow | Call `budget_reserve` / `budget_settle` / `budget_release`; return remaining budget | FR-1403–1405, FR-1407 |
| 37 | `ops-daily-summary` | Every 5 minutes; runs once a day from 23:55 in `settings.timezone` | Global daily summary to `Daily-Summaries/`; finalize manifests; 7-day average cost warning | FR-1104, FR-1409 |
| **Error handling and notifications** |
| 38 | `ops-error-handler` | Error Trigger (set on all `main-`, `stage-`, `ops-`, `ui-`) | Record failure event; release lease; mark stage failed; notify | FR-1603 |
| 39 | `int-notify` | Execute Workflow | Send email (SMTP); de-duplicate repeats within 1 hour; record delivery | FR-1202, FR-1307 |
| 40 | `int-event-log` | Execute Workflow | Write structured events (video, channel, stage, execution ID) | FR-1607 |
| **Supporting** |
| 41 | `int-renderer` | Execute Workflow | Call renderer endpoints; submit and poll jobs; normalize errors | FR-901 |
| 42 | `int-prompt` | Execute Workflow | Load the active prompt version from `/data/prompts`, fill variables, return text and version | FR-506 |
| 43 | `ops-auth-health` | Execute Workflow; called by daily plan; onboarding "verify"; every 5 minutes, running once a day from 05:00 in `settings.timezone` | Check every channel adapter and the Drive credential; set eligibility; notify with re-authorization steps | FR-207, FR-205 |
| 44 | `ops-housekeeping` | Schedule hourly | Review reminders (> 24 h); expired leases; delete working copies of videos in a final status (published, rejected, abandoned, skipped) after `work_retention_days`; disk-space check | FR-1205, FR-906 |

The stage input and output contract is in
[contracts/stage-workflow.schema.json](contracts/stage-workflow.schema.json); capability contracts
are in [contracts/capabilities.md](../002-ai-provider-integrations/contracts/capabilities.md).

### 3. PostgreSQL data model

Full definitions are in [data-model.md](data-model.md). Summary:

- **Configuration**: `settings`, `provider_configs`, `provider_pricing`, `provider_quotas`,
  `quota_usage`.
- **Discovery and channels**: `niches` (pillars as JSON), `niche_evidence`, `channels` (owns
  everything below; includes the reserved `_global` row), `drive_folders`.
- **Production**: `daily_plans`, `topics`, `videos` (production key unique), `scenes`,
  `stage_runs`, `assets` (video-to-file relationship, unique per video/type/path).
- **Control**: `approvals`, `publications`, `budget_days`, `cost_entries`, `events`.

Ownership: `channels 1─* videos 1─* (scenes, stage_runs, assets, cost_entries, approvals)`,
`videos 1─0..1 publications`; `channel_id` is repeated on `assets`, `cost_entries`, `approvals`,
and `publications` and checked against the video's channel by trigger, so isolation holds even if a
workflow passes the wrong pair.

## Project Structure

### Documentation (this feature)

```text
specs/001-youtube-automation-pipeline/
├── plan.md              # This file
├── research.md          # Phase 0 decisions
├── data-model.md        # Phase 1 tables and relationships
├── quickstart.md        # Phase 1 validation guide
├── contracts/           # Phase 1 interface contracts
│   ├── stage-workflow.schema.json
│   ├── capabilities.md
│   ├── renderer-api.yaml
│   ├── review-webhooks.md   # n8n ui- webhooks called by the web application
│   ├── web-app.md           # web application routes and server API
│   └── artifacts.md
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
docker-compose.yml
docker-compose.test.yml          # test stack overrides (mock providers, port 5679)
.env.example
db/
├── init/                        # creates databases and roles on first start
├── migrations/                  # dbmate SQL migrations (schema, functions, triggers)
└── seeds/                       # settings defaults, provider configs; pricing left for Operator
workflows/
├── main/  stage/  cap/  int/  ui/  ops/   # exported n8n workflow JSON, stable IDs
├── templates/int-youtube-adapter.template.json
└── test/                        # test-* workflows (test stack only)
prompts/                         # versioned prompt templates
renderer/
├── Dockerfile
├── app/                         # FastAPI service: render, probe, captions, audio, thumbnail
├── fonts/                       # bundled open-licence fonts
└── tests/
fixtures/                        # mock-provider media and JSON (images, clips, audio, alignments)
scripts/
├── import-workflows.sh  export-workflows.sh
├── check_workflows.py
├── backup-loop.sh  restore.sh
└── run-tests.sh
web/                             # Next.js + TypeScript (section 14)
├── Dockerfile  package.json  package-lock.json  next.config.ts  tsconfig.json
├── src/app/                     # pages and route handlers (/api/*)
├── src/server/                  # server-only: db.ts, n8n.ts, auth.ts, queries/
└── tests/                       # Vitest unit tests
tests/
├── db/                          # migration and constraint tests
├── e2e/                         # pytest driver for test-* workflows
└── web/                         # pytest HTTP tests against the web service
docs/runbooks/
├── installation.md  startup-shutdown.md  channel-onboarding.md
├── credential-rotation.md  backup-restore.md  failure-recovery.md
├── provider-pricing.md
└── web-app.md
```

**Structure Decision**: a single repository with workflow JSON as the main source, one small
Python service for media work, SQL migrations, runbooks, and (architecture update 2026-12-02) one
Next.js application in `web/` that holds pages and a thin server API only. No other services.

## Key Technical Decisions

| # | Decision | Why | Reference |
| - | -------- | --- | --------- |
| D1 | Database state machine + 2-minute tick with leases | Restart-safe, one place for retries, budget, concurrency | R1 |
| D2 | One adapter workflow per channel for YouTube credentials | n8n cannot pick credentials at run time | R3 |
| D3 | `drive.file` scope; brand assets uploaded via onboarding form | Least privilege | R4 |
| D4 | Explicit `private` on every upload; adopt-existing guard | YouTube defaults to public; prevents duplicates | R5 |
| D5 | Claude Opus 5.5 default, effort per route, sources from search result blocks | Quality with traceable sources; models remain configurable | R6 |
| D6 | fal.ai image-to-video clips polled by tick | Consistent visuals; no long executions | R7 |
| D7 | Per-scene TTS with timestamps; captions from alignment | Exact scene timing and sync without a speech-to-text model | R8 |
| D8 | Renderer = the single custom service (render, probe, captions, audio, thumbnail) | Keeps media work out of Code nodes without more services | R9 |
| D9 | Budget enforced by SQL functions called inside capabilities | Atomic, race-free, impossible to bypass from stages | R13 |
| D10 | Mock provider branch in every capability + separate test stack | Zero-cost tests and dry runs | R14 |
| D11 | Web application reads PostgreSQL through a read-only role; writes only via n8n `ui-` webhooks | One write path keeps validation, events, and approval rules in n8n and SQL; no duplicated state | R17 |
| D12 | Next.js-to-n8n auth: Header Auth credential `web-api-auth` with a 256-bit secret from `.env`, called server-side over the internal network | Simple, revocable, never in the browser; the web application never calls n8n's public API | R17 |
| D13 | Operator sign-in: scrypt hash in `.env`, sealed HttpOnly `SameSite=Strict` cookie. Amended 2026-12-07 (FR-1719): the Operator stays the admin; other people sign up as viewers into table `web_users` (scrypt hash made by the web application; only the hash goes to n8n `ui-users`, whose executions are deleted when they end and pruned within the hour). The cookie names the account (`sub`: `operator` or `user:<id>`); the proxy and every write route re-read the account on each request, so a permission change or a disable applies at once. Each write route maps the request to one of 8 task permissions (`web/src/lib/permissions.ts`) and refuses it with 403 `forbidden` before n8n is called; `/api/users` is admin only. Every account reads the same data; the read-only role reads `web_users` for sign-in. Sign-out revokes that account's sessions only | Keeps the one write path (D11): accounts change only through n8n; the web role stays read-only. Checks on the server, not just hidden buttons. No password ever reaches n8n or a log | R17 |
| D14 | Previews streamed from the `work` volume mounted read-only, Drive link as fallback | Fast local playback without Drive tokens in the web application | R17 |
| D15 | Channel workflows made by n8n itself (2026-12-07, FR-210): n8n's public API is on (Swagger UI off), port bound to 127.0.0.1 as before; only `ui-channel-adapter` calls it, at `http://127.0.0.1:5678/api/v1` inside the n8n container, with credential `n8n-api`: an n8n owner API key made by `scripts/setup-credentials.sh`, scoped to `credential:create`/`delete` and `workflow:create`/`read`/`delete`/`publish`/`unpublish`/`activate`/`deactivate` (no listing, no reading credentials). The key lives only in n8n's database and that credential, never in `.env`, the web application or the repository | One button on the niche page instead of a script run; the same template and naming as `scripts/new-channel-adapter.sh`. Anyone who can reach n8n's port can already sign in to the editor, so the API adds no new way in; the key cannot read credential secrets | R3, R17 |

## Risks

| Risk | Impact | Mitigation |
| ---- | ------ | ---------- |
| Video clip prices or quality make the $10 long-form cap tight | Fewer clips, more image-motion scenes | Clip limit per format; fallback to image motion; pricing table; weekly cost review (FR-1409) |
| Long-form render slower than 60 minutes on the Mac | Day exceeds 6-hour target | Segment caching; render one at a time; `veryfast` preset option; measure in week 1 |
| YouTube API behavior or quota rules change | Upload or publish failures | Quota table; explicit privacy; runbook check at setup; failures notify and wait |
| Unverified Google app warning or token revocation | Channel becomes ineligible | Daily `ops-auth-health`; re-authorization runbook; channel paused, not failing silently |
| AI content quality or factual errors | Rejections; reputation | Separate fact-check stage with sources; human review; rejection reasons fed back |
| Provider refusals (images, scripts on sensitive topics) | Stage failures | Prompt rewrite once; fallback; flag high-risk niches at discovery |
| n8n upgrade changes node behavior | Broken workflows | Pinned image; upgrade only through the test stack and lint |
| Drive storage fills | Production stops | Disk and Drive checks in housekeeping; intermediate-file retention setting |
| Mac sleeps or is off at daily start | Missed production | Catch-up on next start within the same day; runbook recommends preventing sleep during the window |
| Per-channel adapter workflow mis-wired | Upload to wrong channel | Channel-ID check on every adapter call aborts on mismatch |
| Web application exposes a secret or a write path | Credentials leaked or approval bypassed | Read-only DB role; webhook secret server-side only; bundle secret scan in tests; Origin check + `SameSite=Strict`; approval still re-checked in `stage-publish` |
| Web work drifts beyond principle XII (dashboards, direct writes, extra services) | Constitution breach; second write path | Read-only role makes direct writes impossible; review of every web task against XII; Constitution Check re-run when web scope changes |
| Web pages drift from the schema as migrations change | Broken pages | Typed queries in one module; pytest HTTP tests run in `scripts/run-tests.sh` after migrations |
| Extra memory use on the Mac | Less headroom for rendering | `web` limited to 512 MB; standalone build |

## Complexity Tracking

| Violation / addition | Why needed | Simpler alternative rejected because |
| -------------------- | ---------- | ------------------------------------ |
| One copied adapter workflow per channel (`int-youtube-adapter--<slug>`) | n8n nodes cannot select a credential at run time; each channel needs its own OAuth credential (III, IV) | A Switch inside `int-youtube` edits a shared workflow per channel; storing tokens in the database breaks III |
| `migrate` (one-shot) and `backup` containers beyond the three named services | Versioned migrations (IX) and daily off-volume backups (X) without host cron | Host cron/launchd puts operations outside the repository; manual dumps get forgotten |
| Renderer also does probing, captions, audio joining, and thumbnails | These are media operations that must not run in Code nodes (I); a second service would add more | Code nodes (forbidden); separate microservices (constitution scope rule) |
| `web` service (Next.js) and its `127.0.0.1:3000` port | Approved architecture update: one signed-in place for overview, review with preview, channel and provider management, and history; n8n HTML pages cannot do this maintainably | Extending the planned n8n HTML review page (no sessions, no components, hard to test, would grow past the 40-node rule); n8n Forms (cannot list dynamic items well) |
| `motion` 14.14.0 in the web application (admin dashboard, 2026-12-06) | The Operator asked for Framer Motion; it gives interruptible, reduced-motion-aware feedback for results, the bulk selection bar and navigation. Used only for changes the Operator causes, so the server HTML carries no inline styles (CSP) | Plain CSS transitions cannot animate elements leaving the page (results, selection bar) or the shared navigation marker |
| Tailwind CSS 4.3.5 (`tailwindcss`, `@tailwindcss/postcss`, build time only) and the shadcn/ui helpers `class-variance-authority` 0.7.1, `clsx` 2.1.1, `tailwind-merge` 3.7.3 in the web application (2026-12-06) | The Operator asked for shadcn/ui components and Tailwind for consistent fonts, buttons and alignment. Tailwind compiles to one static stylesheet, so the CSP (`style-src 'self'`) is unchanged; only shadcn components that need no Radix runtime styles are used (native inputs, selects and checkboxes) | Hand-written CSS had drifted into per-page sizes and spacing; Radix-based shadcn components (Select, Popover) would inject inline styles the CSP blocks |
| pgvector (custom PostgreSQL image) and a second AI provider for embeddings (2026-12-06) | The Operator asked for duplicate detection by meaning, not only wording (research R10 update) | `pg_trgm` alone misses reworded duplicates; Claude has no embeddings API (Voyage AI or OpenAI, the Operator picks one); a local embedding model would add a service (constitution scope). The image is the official one plus a pinned extension, so the data volume stays compatible |
| Reserved `_global` channel row for records that precede any channel | Keeps `channel_id NOT NULL` everywhere (IV) for niche discovery costs and niche approvals | Nullable `channel_id` would weaken a non-negotiable rule; a constitution amendment can replace this later if preferred |

## Post-Design Constitution Re-check

Re-run after writing [data-model.md](data-model.md) and [contracts/](contracts-index.md): every table in
scope of IV has `channel_id NOT NULL`; uniqueness rules from VIII and IX are database constraints;
budget functions match VII; contracts include the normalized error object (II) and the provider,
model, usage, cost fields (VI); test coverage in section 13 covers every item listed in XI.
**Result: PASS** against v1.1.0, with the Complexity Tracking items above.
