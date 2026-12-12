# Implementation Plan: End-to-End AI YouTube Production and Publishing Automation

**Branch**: `001-youtube-automation-pipeline` (spec directory; work is on `main`) | **Date**: 2026-12-02 |
**Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-youtube-automation-pipeline/spec.md`, the
clarifications recorded there (session 2026-12-02), `PROJECT_REQUIREMENTS.md` (including the
"Next.js Web Application" architecture update and the "Operator Admin Dashboard" update of
2026-12-06), and the constitution v1.2.0 (amended 2026-12-02 for the web application and 2026-12-06
for the admin dashboard, principle XII).

**Companion documents**: [research.md](../../000-platform-foundation/research.md) (decisions and alternatives),
[data-model.md](../../000-platform-foundation/data-model.md) (tables), [contracts/](../../000-platform-foundation/contracts-index.md) (interfaces),
[quickstart.md](../../000-platform-foundation/quickstart.md) (validation guide).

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
| I. Modular n8n workflows | One workflow per stage; contracts in [contracts/stage-workflow.schema.json](../../000-platform-foundation/contracts/stage-workflow.schema.json); orchestration split into tick, advance, daily plan; Code nodes only shape data; FFmpeg only in `renderer`; all workflows exported to `workflows/`; prefixes `main-`, `stage-`, `cap-`, `int-`, `ui-`, `ops-`, `test-`; lint enforces ≤ 40 nodes and ≤ 100-line Code nodes. The web application orchestrates nothing: it reads state and calls `ui-` webhooks, so n8n stays the single orchestration layer | Pass |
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
[contracts/stage-workflow.schema.json](../../000-platform-foundation/contracts/stage-workflow.schema.json); capability contracts
are in [contracts/capabilities.md](../../002-ai-provider-integrations/contracts/capabilities.md).

### 3. PostgreSQL data model

Full definitions are in [data-model.md](../../000-platform-foundation/data-model.md). Summary:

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

### 4. Google Drive integration and folder management

- Layout exactly as spec FR-1101. Folder names: channel display name sanitized; video folder
  `video-NNN-<topic-slug>` with `NNN` from `videos.sequence_no` (per channel per date).
- `int-drive-folder` resolves a path segment by segment: `drive_folders` cache → Drive search by
  name and parent (only app-created files are visible) → create. Result cached with a unique path.
- `int-drive-file` stores by `(video_id, asset_type, path)`: existing `drive_file_id` → update
  content in place; otherwise create. Records size, SHA-256, and Drive IDs in `assets`. A stage is
  complete only after this returns (spec FR-1105).
- Working copies live under `/work/<channel-slug>/<YYYY-MM-DD>/video-NNN-<slug>/` with the same
  relative paths; any missing working file is re-downloaded from Drive. Renderer scratch (segments,
  temporary files) lives in that folder's `intermediate/render/` and is deleted by `stage-package`
  once every artifact is stored in Drive (FR-906, constitution IV); the remaining working copies are
  deleted by `ops-housekeeping` when the video reaches a final status.
- `int-drive-folder` and `int-drive-file` refuse any path outside the channel's own tree
  (`Daily-Summaries/` only for `_global`); `int-drive-file` always stores into the video's own
  folder and accepts only relative paths inside it.
- `manifest.json` (per channel per date) and `Daily-Summaries/YYYY-MM-DD.json` are rewritten at
  packaging, publishing, and end of day. Schemas: [contracts/artifacts.md](../../011-drive-assets/contracts/artifacts.md).

### 5. YouTube OAuth and publishing integration

- **Onboarding** (runbook `docs/runbooks/channel-onboarding.md`): Operator creates the channel by
  hand → fills `ui-channel-onboarding` → creates the channel's YouTube OAuth credential in n8n
  (choosing the right channel on Google's consent screen, accepting the "unverified app" warning)
  → duplicates `int-youtube-adapter.template.json`, selects that credential, saves the workflow ID
  on the form → presses "verify", which runs `ops-auth-health`: `channels.list?mine=true` must
  return the stored channel ID before the channel becomes `active`.
- **Upload** (`stage-upload`): check quota → adapter channel check → set `publications.status =
  uploading` and `upload_intent_at` → if an earlier intent exists without a video ID, look for a
  private upload on this channel created after that intent, with the same title and a duration
  within 1 second of the final video, and adopt it → otherwise `upload_video` with title,
  description, tags, category, language, `privacyStatus=private` (always explicit; never with
  `publishAt`),
  `selfDeclaredMadeForKids`, `containsSyntheticMedia` → store `youtube_video_id` and URL at once →
  `captions.insert` (SRT, channel language) → `thumbnails.set` (Shorts: failure ignored).
- **Publish** (`stage-publish`, polled each tick): `videos.list` until processing succeeds or
  fails → re-validate approval (decision, not void, hashes match) → `now`: update privacy to
  public; `scheduled`: set `publishAt` (privacy stays private; if the chosen time has already
  passed, publish now); `keep_private`: stop → set status, record `published_at`, notify. Upload
  never sets `publishAt`, so nothing can become public without this re-check. If the re-check
  fails, no privacy change is made: the video stays private on YouTube, the publication becomes
  `failed` with `approval_invalid`, and the Operator is notified.
- Quota costs and daily limits per bucket are rows in `provider_quotas`; `int-youtube` increments
  `quota_usage` and defers calls that would exceed the limit until the Pacific-midnight reset.
- Status (Milestone 6): implemented and tested against the mock adapter; no live YouTube call has
  been made. A used-up quota puts the stage into `waiting` until the reset.

### 6. AI provider integration boundaries

```mermaid
flowchart LR
  S["stage-* workflow"] -->|capability request| C["cap-* workflow"]
  C --> CFG[("provider_configs<br/>provider_pricing")]
  C -->|reserve| B["int-budget<br/>budget_reserve()"]
  C -->|provider = claude / fal / elevenlabs| P["HTTP Request<br/>(provider credential)"]
  C -->|provider = mock| F["fixtures"]
  C -->|settle| B
  C -->|normalized result:<br/>output, provider, model,<br/>usage, cost, prompt_version| S
```

- Stages pass capability requests only (e.g. "image, 9:16, prompt, scene 4"), never provider
  names.
- Each capability owns: provider selection (channel override → global default), request
  shaping, timeouts, retryable/non-retryable mapping, cost calculation, budget calls, and the mock
  branch. Adding a provider = a new branch in one capability workflow plus configuration rows.
- Approved fallbacks are listed in `provider_configs.fallback_for`; a capability uses one only when
  the primary fails permanently or does not fit the budget. Claude's server-side refusal fallback
  is off by default; a route may enable it only when its fallback model is configured as an
  approved alternative with pricing, and costs are settled against the model the response reports.
- Prompts: `prompts/<capability-or-stage>/<name>.v<N>.md`; the active version per prompt is a
  setting; `int-prompt` returns text and version, and the version is stored on each asset.

### 7. Voiceover and caption processing

1. `stage-voiceover` sends each scene's narration to `cap-tts` (ElevenLabs with timestamps,
   channel voice, continuity hints), saving `audio/scene-NN.mp3` and `audio/scene-NN.alignment.json`.
2. The renderer `audio/concat` endpoint measures each scene, joins them, normalizes loudness to
   about −14 LUFS, and returns `voiceover.mp3` plus scene offsets.
3. If total length is outside the format range: ≤ 15 % off → regenerate the affected scenes at an
   adjusted speed; otherwise → back to `script_write` with a corrected word target.
4. `stage-captions` calls renderer `captions` with alignments and offsets → `captions.srt`,
   `captions.vtt`, `captions.json` (word timings), and for Shorts `captions.ass` (1–3 words per
   cue, channel font and colors).
5. Validation re-checks offsets against measured durations (≤ 300 ms) and that no cue passes the
   audio end.

### 8. FFmpeg rendering process

- `stage-render` builds a render spec ([contracts/renderer-api.yaml](../../010-rendering-and-quality/contracts/renderer-api.yaml))
  with format, fps 30, resolution, scenes (visual path, motion, duration from audio, on-screen
  text), voiceover, optional burned captions, branding (logo corner mark), and output path; it
  submits a job and returns `waiting`.
- The renderer runs one job at a time: per-scene segments (cached by input hash in the video's
  `intermediate/render/` folder) → concat → mux
  voiceover → burn captions (Shorts) → H.264 (CRF 20, yuv420p) + AAC 192 kbps, `+faststart`.
  Progress and logs go to `/work/jobs/<job_id>.json`.
- The tick polls `GET /jobs/{id}`; on success the stage stores `final_video.mp4` in Drive. A
  renderer restart marks running jobs failed (retryable); the retry reuses cached segments.
- Status: implemented as above. The channel logo from `Brand/` is fetched by `int-brand-file` and
  passed as `branding.logo_path`.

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

### 10. Human approval process

```mermaid
sequenceDiagram
  participant T as tick / stages
  participant DB as PostgreSQL
  participant N as int-notify (email)
  participant O as Operator (local browser)
  participant WEB as web application
  participant UI as ui-review-decision (n8n)
  participant YT as stage-upload / publish
  T->>DB: video validated + packaged → ready_for_review
  T->>N: review notification (Drive links, local address)
  N-->>O: email
  O->>WEB: sign in; open /review (127.0.0.1)
  WEB->>DB: read pending videos, niches, links (read-only role)
  O->>WEB: POST decision + shown hashes (same origin, session)
  WEB->>UI: POST /webhook/ui/decision (header secret, server side)
  UI->>DB: recompute hashes, insert approval, set status (one transaction)
  UI-->>WEB: 200 / 409 hash_mismatch / 409 not_pending
  WEB-->>O: result, page reloads current state
  T->>YT: approved → upload private → wait processing
  YT->>DB: re-check approval + hashes
  YT->>YT: apply choice (public / publishAt / keep private)
  YT->>N: published notification
```

- Niche approval sets `niches.status=approved`; linking a niche to a channel is a separate
  approval (`subject_type=channel_link`).
- Reminders every 24 hours for pending items (`ops-housekeeping`); no expiry, no auto-approval.
- **Recorded** only by `ui-review-decision` (reviewer = `settings.operator_name`); **enforced** by
  the `approvals` CHECK constraints, the void-on-change trigger, and the `stage-publish` re-check.
  The web application can neither write `approvals` (read-only role) nor skip the re-check.

### 11. Error handling and retries

- **Inside stages**: provider and integration errors are caught and returned as
  `{retryable, code, message, provider}`; the stage returns `failed` with that error.
- **Retry policy** (`main-advance-video`): `retryable` → next attempt at `now + 60 s × 2^(attempt-1)`
  up to `max_attempts` (default 3); non-retryable, refusals, validation, and budget errors → no
  retry. Each attempt is a new `stage_runs` row.
- **Unexpected workflow errors**: `ops-error-handler` (the Error Workflow of every `main-`,
  `stage-`, `ops-`, and `ui-` workflow) records an event, marks the open stage run failed
  (retryable), releases the lease, and notifies on permanent failure.
- **Restarts**: leases expire after 45 minutes; the next tick reclaims and resumes from the last
  `succeeded` stage. Stage outputs are only marked complete after Drive storage, so partial work is
  redone, never trusted.
- **Duplicates**: unique production key; one daily plan row per date; unique `(video_id, stage,
  attempt)`; unique `youtube_video_id`; upload intent + adopt guard.
- **Operator actions**: retry from failed stage or abandon (buttons in the web application, carried
  out by `ui-review-decision`, recorded as events).

Status (Milestone 7): retry and abandon, fallback providers, budget resume, notification
de-duplication, housekeeping, settings, backups and restore are implemented and tested with mock providers.

### 12. Docker services, volumes, networking, and backups

| Service | Image | Volumes | Networks | Ports | Health check | Limits |
| ------- | ----- | ------- | -------- | ----- | ------------ | ------ |
| `postgres` | `postgres:17.x` (pinned) | `pgdata`, init script for two databases and roles | backend | none | `pg_isready` | 1 GB |
| `migrate` | `dbmate` (pinned), one-shot | `./db/migrations:ro` | backend | none | exits 0 | — |
| `n8n` | `n8nio/n8n:<pinned>` | `n8n_data`, `work`, `./prompts:ro`, `./fixtures:ro` | backend, egress | `127.0.0.1:5678` | `/healthz` | 2 GB |
| `renderer` | built from `./renderer` | `work` | backend | none | `/health` | 3 CPUs, 4 GB |
| `web` | built from `./web` (pinned `node:24.x-alpine` base, Next.js standalone output) | `work:/work:ro`, `./docs/runbooks:/docs/runbooks:ro` | backend, egress | `127.0.0.1:3000` | `GET /api/health` (no auth, no data) | 512 MB |
| `backup` | `postgres:17.x` (same tag) | `./backups` (host bind), `./scripts/backup-loop.sh:ro` | backend | none | last dump < 26 h | 256 MB |

- All long-running services: `restart: unless-stopped`; `json-file` logging with 10 MB × 5 files.
- `n8n` starts only after `postgres` is healthy and `migrate` completed; `web` starts after
  `postgres` is healthy, `migrate` completed, and `n8n` is healthy.
- n8n runs with the Execute Command and SSH nodes disabled (`NODES_EXCLUDE`), and the workflow lint
  rejects them, so FFmpeg and shell commands can run only in the renderer.
- `.env` (git-ignored) holds `N8N_ENCRYPTION_KEY`, database passwords, Basic Auth
  realm; `.env.example` lists every variable. Provider keys and OAuth tokens live only in n8n
  credentials.
- Backups: daily `pg_dump -Fc` of `ytauto` and `n8n` at 03:30 local into `./backups`, 14 kept;
  `scripts/restore.sh` restores into an empty stack; the restore runbook includes the
  encryption-key step.
- Test stack: `docker compose -p ytauto-test -f docker-compose.yml -f docker-compose.test.yml`
  with its own volumes, ports 5679 (n8n) and 3001 (web), mock providers, and no SMTP
  (notifications captured as events).
- Web secrets in `.env` (generated by `scripts/init-env.sh`): `WEB_DB_PASSWORD` (role
  `ytauto_web`), `WEB_N8N_API_KEY` (header secret; also written into the n8n credential
  `web-api-auth` by `scripts/setup-credentials.sh`), `WEB_SESSION_SECRET` (cookie sealing, ≥ 32
  bytes), `WEB_OPERATOR_PASSWORD_HASH` (scrypt, format `scrypt:<log2N>:<r>:<p>:<salt>:<hash>` without `$` so Compose does not interpolate it; set by `scripts/set-web-password.sh`, never the
  plain password).

### 13. Testing and validation strategy

| Layer | Tool | What it proves |
| ----- | ---- | -------------- |
| Workflow lint | `scripts/check_workflows.py` | Constitution I/III rules: node count, Code node size and no network, Error Workflow set, description present, naming prefix, no secret-like values |
| Secrets | `gitleaks` pre-commit | No keys or tokens committed |
| Database | pytest + psycopg on an empty database | Migrations apply; constraints reject bad data (missing channel, duplicate production key, cross-channel asset); `budget_reserve` blocks over-cap requests and counts retries |
| Renderer | pytest | Contract matches [renderer-api.yaml](../../010-rendering-and-quality/contracts/renderer-api.yaml); render output dimensions, duration, audio; caption files and timing; thumbnail size |
| Workflow end-to-end | pytest driver + `test-*` workflows in the test stack, mock providers | One Short and one long-form to `ready_for_review`; budget breach; duplicate plan and duplicate upload; approval gate (no publish without approval, void after change); wrong-channel adapter refused; resume after killing n8n mid-stage; quality failure path |
| Integrations | `test-int-*` workflows | One success and one failure path per `int-*` and `cap-*` (mock and, opt-in, real provider with a tiny request) |
| Web application | Vitest (unit: auth, validation, path checks) in the `web` image's test stage; pytest HTTP tests against the test stack's `web` service | Every page and API refuses unauthenticated and cross-origin requests; decisions reach `ui-review-decision` and produce the same rows as the n8n path; outdated hashes refused; preview path checks; no secret strings in `.next/static` |
| Acceptance | [quickstart.md](../../000-platform-foundation/quickstart.md) | Manual end-to-end with real providers on one test channel, kept private |

A workflow change is imported into the production instance only after its lint and tests pass
(constitution XI). Real-provider tests go through the same budget checks.

### 14. Web application (Next.js)

Architecture update 2026-12-02 (spec F17, US8). Contracts: [contracts/web-app.md](../../015-web-operator-console/contracts/web-app.md)
(pages and server API) and [contracts/review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md) (the n8n
webhooks it calls).

**Responsibilities and boundaries**

| Concern | Where it lives | Why |
| ------- | -------------- | --- |
| Pages, sign-in, read models | `web` (Next.js server components and route handlers) | UI layer only |
| Reading state | `web` → PostgreSQL `ytauto` as role `ytauto_web` (SELECT only) | No second copy of state (FR-1704); fast lists and history |
| Any change (decision, action, settings, provider config) | `web` → n8n `ui-` webhook → SQL in n8n | One write path; same validation, events, approval rules (FR-1703) |
| Long work (discovery, production, render, upload) | n8n + renderer, unchanged | FR-1705; constitution I |
| Files for preview | `work` volume, read-only in `web`; Drive link fallback | FR-1711 |
| Secrets | `.env` and n8n credentials only; server-only modules in `web` | FR-1706–1707; constitution III |

**What the web application reuses without change**

- Tables: every application table is read as is: `videos`, `stage_runs`, `events`, `cost_entries`,
  `budget_days`, `publications`, `approvals`, `assets`, `scenes`, `topics`, `niches`,
  `niche_evidence`, `channels`, `daily_plans`, `drive_folders`, `settings`, `provider_configs`,
  `provider_pricing`, `provider_quotas`, `quota_usage`.
- Functions: `budget_status()` (spend vs caps), `video_work_dir()` and `video_drive_path()`
  (preview path and Drive location), `drive_path_access()`.
- Workflows: `ui-channel-onboarding` (linked from the channel page; its form, Basic Auth and
  behavior stay), `ops-auth-health` (called by the `verify_channel` action exactly as the
  `channel-verify` form does), `main-niche-discovery` (started by an action), `ops-error-handler`,
  `int-event-log`, `int-notify`.

**Read models** (server-side SQL in `web/src/server/queries/`, never sent raw to the browser)

| Page | Reads |
| ---- | ----- |
| Overview `/` | `daily_plans` (today), `videos` by status, `budget_status()`, counts of `ready_for_review` videos, pending niches and links, needs-attention videos, latest `events` |
| Channels `/channels`, `/channels/[id]` | `channels`, `niches`, `drive_folders`, `last_auth_check_at` / `last_auth_ok`, videos and spend per channel |
| Niches `/niches`, `/niches/[id]` | `niches`, `niche_evidence`, `approvals` |
| Content `/topics`, `/videos/[id]/content` | `topics`, `scenes`, `assets` (script, research sources, storyboard, captions) |
| Review `/review`, `/review/videos/[id]` | `videos` in `ready_for_review` with `assets` (final video, thumbnail, captions, metadata, quality and cost reports), current `video_sha256` / `metadata_sha256` |
| History `/videos`, `/videos/[id]` | `videos`, `stage_runs` (attempts, status, error, times, `n8n_execution_id`), `events`, `cost_entries`, `publications`, `approvals` |
| Model usage `/usage`, `/usage/[run]` | `model_usage` view (`cost_entries` with `run_key`, `route`, `step`, `stage_runs`, `channels`), `videos` (title), `events` of the run key |
| Settings `/settings`, `/settings/providers` | `settings`, `provider_configs`, `provider_pricing`, `provider_quotas`, `quota_usage` |

Workflow status and history come from these tables only. The n8n execution link is built as
`N8N_EDITOR_URL + /workflow/<id>/executions/<n8n_execution_id>`, with the workflow ID from
`settings.stage_workflows` (or the stage's fixed ID); opening it still needs the n8n login. The
n8n public REST API stays disabled: execution data is pruned after 14 days, while the
application tables are the permanent record (FR-1607).

**Write path (secure Next.js → n8n)**

1. The browser posts to a same-origin route handler (`/api/...`). The handler requires a valid
   session, rejects a missing or foreign `Origin`, and validates the body with `zod`.
2. The handler calls `N8N_INTERNAL_URL` (`http://n8n:5678`, internal network) at
   `/webhook/ui/<name>` with header `X-Ytauto-Key: <WEB_N8N_API_KEY>`, a 15-second timeout, and
   JSON. The key is read from the server environment in a `server-only` module.
3. The n8n Webhook node authenticates with the Header Auth credential `web-api-auth`; a wrong or
   missing key gets 403 before any node runs.
4. n8n validates again (it never trusts the caller), writes in one transaction, logs an event with
   `data.source = "web"`, and answers JSON `{ok, ...}` or the normalized error object with 400 / 409 /
   422 / 503.
5. The route handler passes back only `{ok, code, message}`; n8n internals never reach the browser.

Long-running requests (`run_niche_discovery`, `produce_now`, `retry_video`) are answered `202`
once recorded; progress then shows through the tables above.

**Authentication and authorization**

- One Operator. `/login` checks the password against `WEB_OPERATOR_PASSWORD_HASH` (scrypt), then
  sets a sealed, HttpOnly, `SameSite=Strict`, `Path=/` cookie (`WEB_SESSION_SECRET`), lifetime 12
  hours, sliding. Secure flag off only because the site is plain `http://127.0.0.1`.
- A request proxy (Next.js `proxy.ts`) redirects pages and answers 401 for `/api/*` without a
  session, except `/login` and `/api/health`.
- Failed sign-ins: 5 per 15 minutes per client address, then refused; each failure logged without
  the password.
- Logout clears the cookie. Rotating `WEB_SESSION_SECRET` signs everyone out.
- No GET handler changes state; Content-Security-Policy `default-src 'self'` with a per-request
  script nonce (contracts/web-app.md), `frame-ancestors 'none'`; `X-Content-Type-Options: nosniff`;
  `Referrer-Policy: no-referrer`; `NEXT_TELEMETRY_DISABLED=1`.

**Approvals**: recorded by `ui-review-decision` only, enforced by database constraints and
`stage-publish` (section 10). The review page sends the hashes it displayed; a mismatch returns
`409 hash_mismatch` and the page reloads the current version.

**Previews**: `GET /api/assets/{asset_id}/file` looks up the asset, builds
`video_work_dir(video_id) || '/' || relative_path`, resolves it, refuses anything outside `/work`
or with a MIME type outside video/audio/image/text/JSON/subtitles, and streams it with HTTP Range
support. If the file is missing it answers 404 and the page shows the Drive link
(`https://drive.google.com/file/d/<drive_file_id>/view`).

**Database access**: role `ytauto_web` (LOGIN, `WEB_DB_PASSWORD`), `CONNECT` on `ytauto` only,
`USAGE` on schema `public`, `SELECT` on all tables, `EXECUTE` on the read functions above, default
privileges so future tables are readable. Created by `db/init/02-create-web-role.sh` on new
volumes and by `scripts/setup-web-role.sh` on existing ones (and after a restore, since roles are
not in `pg_dump`). No schema change to existing tables; one small migration adds the
`web_base_url` setting used in notification links (data-model.md).

**Workflow changes** (all pending tasks; no completed workflow changes behavior)

| Workflow | Change | Why |
| -------- | ------ | --- |
| `ui-review-page` (T046, T088) | Not built; replaced by web pages | The web application is the review UI |
| `ui-review-decision` (T047, T055, T089, T098) | Webhooks `/webhook/ui/decision` and `/webhook/ui/action`, Header Auth `web-api-auth`, JSON in and out (no 303 redirect, no HTML); new action `verify_channel` calling `ops-auth-health` | Called by the web server, not a browser form |
| `ui-settings` (T095) | Webhook `/webhook/ui/settings` with Header Auth and JSON instead of an n8n Form; adds provider config, pricing, and quota updates | Settings and provider pages live in the web application |
| `stage-review-request` (T086), `ops-housekeeping` (T100) | Link to `<web_base_url>/review/videos/<id>` instead of the n8n review page | The review page moved |
| `main-niche-discovery` (T045) | Trigger named `run_niche_discovery` action from the web application | Button moved |
| `ui-channel-onboarding`, `ops-auth-health`, all `int-` and `ops-` workflows built in M2 | **None** | Reused as they are |

**Delivery milestones** (tasks.md; web milestones are named W1–W4 so they do not collide with the
pipeline milestones M1–M7)

| Web milestone | Content | Tasks | Placed in tasks.md |
| ------------- | ------- | ----- | ------------------ |
| W1 Foundation | constitution amendment, Next.js scaffold and image, database role, `web_base_url`, secrets and n8n credential, Compose service and health checks, base layout and navigation | T111–T116, T127 | Phase 2W (after M2) |
| W2 Application integration | sign-in and protected APIs, PostgreSQL data layer, n8n client and write routes, workflow status read models, runbook | T117, T118, T128, T125 | Phase 2W |
| W3 UI functionality | overview with budget; history and monitoring; previews; topics, scripts and storyboards; niches (T046); channels (T121); video, caption and thumbnail review with the decision form (T088); settings and providers (T126) | T119, T120, T122, T123 in Phase 2W; T046, T121 in M3; T088 in M6; T126 in M7 | next to the n8n back end each page needs |
| W4 Integration testing | review flow and approval enforcement; database connectivity, n8n integration, channel isolation, status freshness, and regression of existing workflows | T124, T129 | M6 |

W1 and W2 can run in parallel with M3. A W3 page that needs a webhook not built yet ships with its
button calling the route, which answers `503 orchestrator_unavailable` until the webhook exists;
its acceptance test runs in the milestone where the webhook lands.

**Operator admin dashboard** (2026-12-06; spec FR-1712–FR-1716, constitution v1.2.0)

| Part | Pages | Reads | Writes |
| ---- | ----- | ----- | ------ |
| Operations controls | `/operations` | `settings` (`scheduler_enabled`, `disk_space_low`), leases, `events` (`backup_done`, `backup_failed`), health of n8n (`/healthz/readiness`) and the renderer (`/health`) over the internal network | `POST /api/operations` → n8n `ui-operations` |
| Trends | `/trends?days=7\|30\|90` | `cost_entries`, `events` (`video_ready_for_review`, `video_failed`, `video_quality_failed`), `approvals`, `channels`; aggregated per request, nothing stored | none |
| Bulk recovery | `/videos` (stopped videos) | `videos` | `POST /api/operations` `retry_videos` / `abandon_videos` (≤ 50), each through `operator_recover()` |
| Layout | every page | — | none (theme kept in the browser) |
| Event log | `/events` | `events` with filters and paging | none |

`ui-operations` (new n8n workflow, Header Auth `web-api-auth`) records every control as an
`operator_action` event in `operator_operation()` and then runs `main-daily-plan` (waits),
`ops-housekeeping` or `ops-auth-health` (started without waiting). A backup request sets
`settings.backup_requested_at`; the `backup` service checks it every minute and logs
`backup_done` / `backup_failed`. Charts are SVG drawn on the server with no chart library, so no
dependency and no inline script are added. Motion (`motion` 14.14.0, see Complexity Tracking) animates
only Operator-caused changes. No new service; one migration
(`20261206000016_admin_dashboard.sql`).

**Private upload and public publishing approval** (responsibility 9) is the decision form of FR-1203:
"approve and keep private" approves only the private upload; "publish now" and "publish at a time"
approve public visibility. Making a video public **later**, after it was approved as private, is
not in the spec; it would be a new approval on a published-private video and a `stage-publish`
change. It is listed as an open question, not a task.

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

Re-run after writing [data-model.md](../../000-platform-foundation/data-model.md) and [contracts/](../../000-platform-foundation/contracts-index.md): every table in
scope of IV has `channel_id NOT NULL`; uniqueness rules from VIII and IX are database constraints;
budget functions match VII; contracts include the normalized error object (II) and the provider,
model, usage, cost fields (VI); test coverage in section 13 covers every item listed in XI.
**Result: PASS** against v1.1.0, with the Complexity Tracking items above.
