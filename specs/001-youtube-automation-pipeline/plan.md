# Implementation Plan: End-to-End AI YouTube Production and Publishing Automation

**Branch**: `001-youtube-automation-pipeline` (spec directory; work is on `main`) | **Date**: 2026-12-02 |
**Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-youtube-automation-pipeline/spec.md`, the
clarifications recorded there (session 2026-12-02), `PROJECT_REQUIREMENTS.md`, and the constitution
v1.0.0.

**Companion documents**: [research.md](research.md) (decisions and alternatives),
[data-model.md](data-model.md) (tables), [contracts/](contracts/) (interfaces),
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

## Technical Context

**Language/Version**: n8n workflows (JSON exports; n8n image tag pinned at setup to the then-current
stable release); SQL for PostgreSQL 17; Python 3.12 for the rendering service and the test and lint
scripts; POSIX shell for operations scripts.

**Primary Dependencies**: n8n; PostgreSQL 17 with `pg_trgm`; dbmate (migrations); FFmpeg (Debian
package), FastAPI, uvicorn, Pillow (renderer); external services: Anthropic Messages API, fal.ai,
ElevenLabs, YouTube Data API v3, Google Drive API v3, SMTP (outbound email).

**Storage**: PostgreSQL databases `ytauto` (application) and `n8n` (n8n internals) on one server;
Google Drive (assets, system of record for files); Docker volume `work` (working copies, cache);
host folder `./backups` (database dumps).

**Testing**: pytest (renderer unit and contract tests, database constraint tests, end-to-end
workflow tests driven through the n8n CLI against a separate test stack with mock providers);
`scripts/check_workflows.py` (workflow lint); `gitleaks` pre-commit hook.

**Target Platform**: macOS host (the Operator's computer) with Docker Desktop; Linux containers
(arm64 or amd64).

**Project Type**: Workflow automation project: n8n workflows plus one small media service.

**Performance Goals**: 3 videos per day; Short render ≤ 10 minutes and long-form render ≤ 60
minutes on 3 CPUs; all three videos ready for review within 6 hours of the daily start (SC-001);
at most 2 minutes idle between consecutive stages of a video.

**Constraints**: Local only (n8n bound to `127.0.0.1`, no inbound internet); default caps $5 per
Short, $10 per long-form, $30 per day; YouTube API quotas; Docker Desktop with at least 4 CPUs and
8 GB RAM (6 CPUs / 10 GB recommended); CPU-only FFmpeg.

**Scale/Scope**: 1 Operator; 1–5 channels; about 90 videos a month; about 45 workflows plus one
adapter per channel; 20 application tables; Drive growth about 0.5–1 GB per day.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design (below).*

| Principle | How this plan complies | Status |
| --------- | ---------------------- | ------ |
| I. Modular n8n workflows | One workflow per stage; contracts in [contracts/stage-workflow.schema.json](contracts/stage-workflow.schema.json); orchestration split into tick, advance, daily plan; Code nodes only shape data; FFmpeg only in `renderer`; all workflows exported to `workflows/`; prefixes `main-`, `stage-`, `cap-`, `int-`, `ui-`, `ops-`, `test-`; lint enforces ≤ 40 nodes and ≤ 100-line Code nodes | Pass |
| II. Reusable integrations | One shared workflow per external operation (`int-drive-*`, `int-youtube`, `int-renderer`, `int-notify`, `int-budget`); every HTTP call has a timeout and returns the normalized error object; quotas in `provider_quotas`; configuration in tables and `.env` | Pass |
| III. Credentials (non-negotiable) | Secrets only in n8n credentials and `.env`; per-channel YouTube credential; `drive.file`, `youtube.upload`, `youtube.force-ssl` scopes; `N8N_ENCRYPTION_KEY` explicit and stored separately; editor and review page on `127.0.0.1` with login / Basic Auth; env access blocked in nodes; gitleaks + workflow lint | Pass |
| IV. Channel isolation (non-negotiable) | `channel_id NOT NULL` on videos, assets, cost entries, approvals, publications; per-channel Drive tree; adapter verifies authenticated channel ID before every YouTube write; work files under `/work/<channel>/<date>/<video>/`. Records that precede any channel (niche discovery costs, niche approvals) belong to a reserved system channel row (`_global`) that can never be eligible or upload | Pass (see Complexity Tracking) |
| V. Human approval (non-negotiable) | `approvals` with artifact hashes; `stage-publish` re-checks the approval and hashes immediately before any privacy change; uploads always private; no auto-approve path; only validated videos reach review | Pass |
| VI. AI provider abstraction | `cap-llm`, `cap-web-research`, `cap-image`, `cap-video-clip`, `cap-tts`; provider and model from `provider_configs`; every response returns provider, model, usage, cost; `mock` provider in every capability; prompts versioned in `prompts/`, version stored with each asset; fallbacks only from configured approved list | Pass |
| VII. Budget (non-negotiable) | `provider_pricing` table; per-format caps and daily cap in `settings`; `budget_reserve()` / `budget_settle()` in one transaction per paid call, called inside `cap-*`; retries are separate ledger rows; `budget_blocked` status + notification; explicit timezone; allocation sum enforced by trigger; cost report reconciled at packaging | Pass |
| VIII. Retries, idempotency, recovery | Unique production key; `stage_runs` per attempt; leases instead of long executions; retry only `retryable` errors with backoff (default 3); upload intent + adopt-existing guard; Error Workflow on every `main-`/`stage-`/`ops-` workflow; resume from last succeeded stage after restart | Pass |
| IX. PostgreSQL integrity | Separate `ytauto` database; dbmate SQL migrations; PK/FK/NOT NULL/CHECK/enum types; uniqueness for production key, Drive file IDs, YouTube IDs; multi-row changes inside SQL functions; `timestamptz` UTC; `numeric` money; migrations tested on empty DB | Pass |
| X. Docker reliability | Single Compose file; pinned tags; health checks, `restart: unless-stopped`, named volumes, resource limits; only n8n published on `127.0.0.1`; capped log rotation; execution pruning; daily `pg_dump` (14 kept) to host folder; restore test before go-live | Pass |
| XI. Testing, docs, observability | Mock-provider tests for budget, duplicates, approval gate, channel check, render validation, resume; success and failure test per integration; renderer contract tests; runbooks listed under Project Structure; `stage_runs` + `events` trace every stage; daily manifests and global summary | Pass |

**Gate result**: PASS. Three items need justification under the constitution's simplicity rule
(Complexity Tracking). No non-negotiable principle is waived.

## Architecture

### 1. Overall system architecture

```mermaid
flowchart LR
  subgraph Host["Operator's Mac (Docker Desktop)"]
    subgraph Compose["docker compose project: ytauto"]
      N8N["n8n<br/>orchestration, workflows,<br/>review page (127.0.0.1:5678)"]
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
  OP -->|review / settings| N8N
  N8N <--> PG
  N8N <-->|HTTP jobs| R
  N8N --- W
  R --- W
  MG --> PG
  BK --> PG
  BK --> BF
  N8N --> CL & FAL & EL & YT & GD & SM
```

- **Networks**: `backend` (internal, no internet) joins postgres, renderer, backup, migrate, n8n;
  `egress` (default bridge) joins only n8n. The renderer and database cannot reach the internet.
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
5. **Operator interface (`ui-`)**: local review page, decision handler, onboarding and settings
   forms.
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

- `main-production-tick` (every 2 minutes) first runs the daily-plan catch-up, then claims up to
  `max_parallel_videos` (default 2) videos whose status is `planned`, `producing`, or `approved`/
  `publishing`, whose `next_attempt_at` has passed, and whose lease is free
  (`SELECT … FOR UPDATE SKIP LOCKED`). It sets a 20-minute lease and calls `main-advance-video` for
  each.
- `main-advance-video` loops: find the next stage, create a `stage_runs` row, call the stage
  workflow by ID (map in `settings.stage_workflows`), apply the outcome, renew the lease, continue.
  It stops on `waiting`, a terminal outcome, `ready_for_review`, or after 45 minutes.
- A planned video starts only if the format's estimated cost fits both its cap and the remaining
  daily budget (spec BR-302).

### Workflow inventory

| # | Workflow | Trigger | Responsibility | Spec |
| - | -------- | ------- | -------------- | ---- |
| **Central orchestration** |
| 1 | `main-production-tick` | Schedule, 2 min | Daily-plan catch-up; claim ready videos with leases; launch `main-advance-video`; poll async stages | FR-404, FR-1604–1605 |
| 2 | `main-advance-video` | Execute Workflow | Run stages in order for one video; apply outcomes, retries, backoff; renew lease | FR-404, FR-1601–1602 |
| **Niche discovery and evaluation** |
| 3 | `main-niche-discovery` | Review page button; optional schedule (off by default) | Generate candidate niches (`cap-web-research`), gather YouTube public stats (`int-youtube-research`), score five criteria, pillars, example topics, evidence; save as `recommended`; notify | FR-101–106, FR-110 |
| **Daily scheduling** |
| 4 | `main-daily-plan` | Schedule at `daily_start_time`; tick catch-up | Check authorizations (`ops-auth-health`); pick eligible channels; allocate slots (mix, weights, long-form rotation); create `videos` in `planned` with production keys; record skips; update content calendar | FR-301–307, FR-207 |
| **Topic research** |
| 5 | `stage-topic-select` | Stage | Candidate topics from pillars; YouTube stats for the top few; duplicate filter (`pg_trgm` + judge); choose topic or skip slot | FR-107, FR-109 |
| 6 | `stage-research` | Stage | Web research with sources from search results; ≥ 2 independent sources; `research_sources.json` | FR-108, BR-104 |
| **Script generation** |
| 7 | `stage-script-write` | Stage | Structured script (hook, sections, claims linked to sources) at the format's word target; `script.md` | FR-501 |
| 8 | `stage-script-check` | Stage | Separate fact and quality check; on failure send feedback to `script_write` (max 2 retries) | FR-502–503 |
| **Storyboard generation** |
| 9 | `stage-storyboard` | Stage | Scenes, narration split, visual type, prompts, motion, on-screen text, shot plan; clip limit; `storyboard.json`; `scenes` rows | FR-504–506, BR-502 |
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
| 18 | `stage-package` | Stage | Upload remaining artifacts; `cost_report.json`; update channel/day `manifest.json`; status `ready_for_review` | FR-1102–1105, FR-1408 |
| 19 | `int-drive-folder` | Execute Workflow | Ensure a folder path exists (cache in `drive_folders`, then search, then create) | FR-1101, FR-204 |
| 20 | `int-drive-file` | Execute Workflow | Store or replace a file in place, download a file to `/work`, record IDs and hashes in `assets` | FR-1103, FR-1106 |
| **Human approval** |
| 21 | `stage-review-request` | Stage | Send the review notification with Drive links and the local review address | FR-1202 |
| 22 | `ui-review-page` | Webhook GET (Basic Auth) | HTML list of pending videos, niches, channel links, and a "run niche discovery" button | FR-1203 |
| 23 | `ui-review-decision` | Webhook POST (Basic Auth) | Validate current hashes; write `approvals`; set video `approved` / `rejected`; activate niche / link | FR-1201, FR-1203–1206 |
| 24 | `ui-channel-onboarding` | n8n Form | Register a channel, upload brand assets, create Drive tree; status `onboarding` until verified | FR-203–206 |
| 25 | `ui-settings` | n8n Form | Edit caps, mix, start time, allocations, thresholds with validation | FR-304, FR-1402, FR-1406 |
| **YouTube upload** |
| 26 | `stage-upload` | Stage | Verify channel; record intent; adopt-or-upload private; captions; thumbnail; store ID and URL | FR-1301–1302, FR-1304, FR-1306 |
| 27 | `stage-publish` | Stage (async) | Poll processing; re-check approval; apply public / scheduled / keep private; notify | FR-1303, FR-1305, FR-1307 |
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
| 37 | `ops-daily-summary` | Schedule 23:55 local | Global daily summary to `Daily-Summaries/`; finalize manifests; 7-day average cost warning | FR-1104, FR-1409 |
| **Error handling and notifications** |
| 38 | `ops-error-handler` | Error Trigger (set on all `main-`, `stage-`, `ops-`, `ui-`) | Record failure event; release lease; mark stage failed; notify | FR-1603 |
| 39 | `int-notify` | Execute Workflow | Send email (SMTP); de-duplicate repeats within 1 hour; record delivery | FR-1202, FR-1307 |
| 40 | `int-event-log` | Execute Workflow | Write structured events (video, channel, stage, execution ID) | FR-1607 |
| **Supporting** |
| 41 | `int-renderer` | Execute Workflow | Call renderer endpoints; submit and poll jobs; normalize errors | FR-901 |
| 42 | `int-prompt` | Execute Workflow | Load the active prompt version from `/data/prompts`, fill variables, return text and version | FR-506 |
| 43 | `ops-auth-health` | Execute Workflow; called by daily plan; onboarding "verify" | Check every channel adapter and the Drive credential; set eligibility; notify with re-authorization steps | FR-207, FR-205 |
| 44 | `ops-housekeeping` | Schedule hourly | Review reminders (> 24 h); expired leases; `/work` cleanup for published videos after 7 days; disk-space check | FR-1205, FR-906 |

The stage input and output contract is in
[contracts/stage-workflow.schema.json](contracts/stage-workflow.schema.json); capability contracts
are in [contracts/capabilities.md](contracts/capabilities.md).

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

### 4. Google Drive integration and folder management

- Layout exactly as spec FR-1101. Folder names: channel display name sanitized; video folder
  `video-NNN-<topic-slug>` with `NNN` from `videos.sequence_no` (per channel per date).
- `int-drive-folder` resolves a path segment by segment: `drive_folders` cache → Drive search by
  name and parent (only app-created files are visible) → create. Result cached with a unique path.
- `int-drive-file` stores by `(video_id, asset_type, path)`: existing `drive_file_id` → update
  content in place; otherwise create. Records size, SHA-256, and Drive IDs in `assets`. A stage is
  complete only after this returns (spec FR-1105).
- Working copies live under `/work/<channel-slug>/<YYYY-MM-DD>/video-NNN-<slug>/` with the same
  relative paths; any missing working file is re-downloaded from Drive.
- `manifest.json` (per channel per date) and `Daily-Summaries/YYYY-MM-DD.json` are rewritten at
  packaging, publishing, and end of day. Schemas: [contracts/artifacts.md](contracts/artifacts.md).

### 5. YouTube OAuth and publishing integration

- **Onboarding** (runbook `docs/runbooks/channel-onboarding.md`): Operator creates the channel by
  hand → fills `ui-channel-onboarding` → creates the channel's YouTube OAuth credential in n8n
  (choosing the right channel on Google's consent screen, accepting the "unverified app" warning)
  → duplicates `int-youtube-adapter.template.json`, selects that credential, saves the workflow ID
  on the form → presses "verify", which runs `ops-auth-health`: `channels.list?mine=true` must
  return the stored channel ID before the channel becomes `active`.
- **Upload** (`stage-upload`): check quota → adapter channel check → set `publications.status =
  uploading` and `upload_intent_at` → if an earlier intent exists without a video ID, look for a
  matching recent private upload and adopt it → otherwise `upload_video` with title, description,
  tags, category, language, `privacyStatus=private` (always explicit), optional `publishAt`,
  `selfDeclaredMadeForKids`, `containsSyntheticMedia` → store `youtube_video_id` and URL at once →
  `captions.insert` (SRT, channel language) → `thumbnails.set` (Shorts: failure ignored).
- **Publish** (`stage-publish`, polled each tick): `videos.list` until processing succeeds or
  fails → re-validate approval (decision, not void, hashes match) → `now`: update privacy to
  public; `scheduled`: confirm `publishAt` is set; `keep_private`: stop → set status, record
  `published_at`, notify.
- Quota costs and daily limits per bucket are rows in `provider_quotas`; `int-youtube` increments
  `quota_usage` and defers calls that would exceed the limit until the Pacific-midnight reset.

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
  the primary fails permanently or does not fit the budget.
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

- `stage-render` builds a render spec ([contracts/renderer-api.yaml](contracts/renderer-api.yaml))
  with format, fps 30, resolution, scenes (visual path, motion, duration from audio, on-screen
  text), voiceover, optional burned captions, branding (logo corner mark), and output path; it
  submits a job and returns `waiting`.
- The renderer runs one job at a time: per-scene segments (cached by input hash) → concat → mux
  voiceover → burn captions (Shorts) → H.264 (CRF 20, yuv420p) + AAC 192 kbps, `+faststart`.
  Progress and logs go to `/work/jobs/<job_id>.json`.
- The tick polls `GET /jobs/{id}`; on success the stage stores `final_video.mp4` in Drive. A
  renderer restart marks running jobs failed (retryable); the retry reuses cached segments.

### 9. Budget and cost tracking

- **Before** each paid request, the capability calls `budget_reserve(channel, video, stage_run,
  capability, provider, model, units_estimate)`, which in one transaction: finds the price (none →
  error, fail closed), computes the estimate, locks the `budget_days` row, checks
  `video_spent + estimate ≤ format cap` and `day_spent + day_reserved + estimate ≤ daily cap` (and
  the channel allocation if set), and inserts a `reserved` cost entry.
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
  participant UI as ui-review-page / decision
  participant YT as stage-upload / publish
  T->>DB: video validated + packaged → ready_for_review
  T->>N: review notification (Drive links, local address)
  N-->>O: email
  O->>UI: GET /webhook/review (Basic Auth, 127.0.0.1)
  UI->>DB: pending videos, niches, channel links
  O->>UI: POST decision (approve now / at time / keep private / reject + reason, synthetic flag)
  UI->>DB: recompute hashes, insert approval, set status
  T->>YT: approved → upload private → wait processing
  YT->>DB: re-check approval + hashes
  YT->>YT: apply choice (public / publishAt / keep private)
  YT->>N: published notification
```

- Niche approval sets `niches.status=approved`; linking a niche to a channel is a separate
  approval (`subject_type=channel_link`).
- Reminders every 24 hours for pending items (`ops-housekeeping`); no expiry, no auto-approval.

### 11. Error handling and retries

- **Inside stages**: provider and integration errors are caught and returned as
  `{retryable, code, message, provider}`; the stage returns `failed` with that error.
- **Retry policy** (`main-advance-video`): `retryable` → next attempt at `now + 60 s × 2^(attempt-1)`
  up to `max_attempts` (default 3); non-retryable, refusals, validation, and budget errors → no
  retry. Each attempt is a new `stage_runs` row.
- **Unexpected workflow errors**: `ops-error-handler` (the Error Workflow of every `main-`,
  `stage-`, `ops-`, and `ui-` workflow) records an event, marks the open stage run failed
  (retryable), releases the lease, and notifies on permanent failure.
- **Restarts**: leases expire after 20 minutes; the next tick reclaims and resumes from the last
  `succeeded` stage. Stage outputs are only marked complete after Drive storage, so partial work is
  redone, never trusted.
- **Duplicates**: unique production key; one daily plan row per date; unique `(video_id, stage,
  attempt)`; unique `youtube_video_id`; upload intent + adopt guard.
- **Operator actions**: retry from failed stage or abandon (buttons on the review page, recorded
  as events).

### 12. Docker services, volumes, networking, and backups

| Service | Image | Volumes | Networks | Ports | Health check | Limits |
| ------- | ----- | ------- | -------- | ----- | ------------ | ------ |
| `postgres` | `postgres:17.x` (pinned) | `pgdata`, init script for two databases and roles | backend | none | `pg_isready` | 1 GB |
| `migrate` | `dbmate` (pinned), one-shot | `./db/migrations:ro` | backend | none | exits 0 | — |
| `n8n` | `n8nio/n8n:<pinned>` | `n8n_data`, `work`, `./prompts:ro`, `./fixtures:ro` | backend, egress | `127.0.0.1:5678` | `/healthz` | 2 GB |
| `renderer` | built from `./renderer` | `work` | backend | none | `/health` | 3 CPUs, 4 GB |
| `backup` | `postgres:17.x` (same tag) | `./backups` (host bind), `./scripts/backup-loop.sh:ro` | backend | none | last dump < 26 h | 256 MB |

- All long-running services: `restart: unless-stopped`; `json-file` logging with 10 MB × 5 files.
- `n8n` starts only after `postgres` is healthy and `migrate` completed.
- `.env` (git-ignored) holds `N8N_ENCRYPTION_KEY`, database passwords, timezone, Basic Auth
  realm; `.env.example` lists every variable. Provider keys and OAuth tokens live only in n8n
  credentials.
- Backups: daily `pg_dump -Fc` of `ytauto` and `n8n` at 03:30 local into `./backups`, 14 kept;
  `scripts/restore.sh` restores into an empty stack; the restore runbook includes the
  encryption-key step.
- Test stack: `docker compose -p ytauto-test -f docker-compose.yml -f docker-compose.test.yml`
  with its own volumes, port 5679, mock providers, and no SMTP (notifications captured as events).

### 13. Testing and validation strategy

| Layer | Tool | What it proves |
| ----- | ---- | -------------- |
| Workflow lint | `scripts/check_workflows.py` | Constitution I/III rules: node count, Code node size and no network, Error Workflow set, description present, naming prefix, no secret-like values |
| Secrets | `gitleaks` pre-commit | No keys or tokens committed |
| Database | pytest + psycopg on an empty database | Migrations apply; constraints reject bad data (missing channel, duplicate production key, cross-channel asset); `budget_reserve` blocks over-cap requests and counts retries |
| Renderer | pytest | Contract matches [renderer-api.yaml](contracts/renderer-api.yaml); render output dimensions, duration, audio; caption files and timing; thumbnail size |
| Workflow end-to-end | pytest driver + `test-*` workflows in the test stack, mock providers | One Short and one long-form to `ready_for_review`; budget breach; duplicate plan and duplicate upload; approval gate (no publish without approval, void after change); wrong-channel adapter refused; resume after killing n8n mid-stage; quality failure path |
| Integrations | `test-int-*` workflows | One success and one failure path per `int-*` and `cap-*` (mock and, opt-in, real provider with a tiny request) |
| Acceptance | [quickstart.md](quickstart.md) | Manual end-to-end with real providers on one test channel, kept private |

A workflow change is imported into the production instance only after its lint and tests pass
(constitution XI). Real-provider tests go through the same budget checks.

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
│   ├── review-webhooks.md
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
tests/
├── db/                          # migration and constraint tests
└── e2e/                         # pytest driver for test-* workflows
docs/runbooks/
├── installation.md  startup-shutdown.md  channel-onboarding.md
├── credential-rotation.md  backup-restore.md  failure-recovery.md
└── provider-pricing.md
```

**Structure Decision**: a single repository with workflow JSON as the main source, one small
Python service for media work, SQL migrations, and runbooks. No frontend, no additional services.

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

## Complexity Tracking

| Violation / addition | Why needed | Simpler alternative rejected because |
| -------------------- | ---------- | ------------------------------------ |
| One copied adapter workflow per channel (`int-youtube-adapter--<slug>`) | n8n nodes cannot select a credential at run time; each channel needs its own OAuth credential (III, IV) | A Switch inside `int-youtube` edits a shared workflow per channel; storing tokens in the database breaks III |
| `migrate` (one-shot) and `backup` containers beyond the three named services | Versioned migrations (IX) and daily off-volume backups (X) without host cron | Host cron/launchd puts operations outside the repository; manual dumps get forgotten |
| Renderer also does probing, captions, audio joining, and thumbnails | These are media operations that must not run in Code nodes (I); a second service would add more | Code nodes (forbidden); separate microservices (constitution scope rule) |
| Reserved `_global` channel row for records that precede any channel | Keeps `channel_id NOT NULL` everywhere (IV) for niche discovery costs and niche approvals | Nullable `channel_id` would weaken a non-negotiable rule; a constitution amendment can replace this later if preferred |

## Post-Design Constitution Re-check

Re-run after writing [data-model.md](data-model.md) and [contracts/](contracts/): every table in
scope of IV has `channel_id NOT NULL`; uniqueness rules from VIII and IX are database constraints;
budget functions match VII; contracts include the normalized error object (II) and the provider,
model, usage, cost fields (VI); test coverage in section 13 covers every item listed in XI.
**Result: PASS**, with the four Complexity Tracking items above.
