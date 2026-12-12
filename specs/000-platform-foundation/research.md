# Research: End-to-End AI YouTube Production and Publishing Automation

**Feature**: `001-youtube-automation-pipeline` | **Date**: 2026-12-02 | **Plan**: [plan.md](plan.md)

Each entry records a decision, why it was made, and what else was considered. Items marked
**verify at setup** depend on external service details that change over time; the implementation
must confirm them against live documentation when the relevant integration is built.

## R1. Orchestration pattern: database state machine plus a short "tick"

- **Decision**: Production state lives in PostgreSQL (`videos`, `stage_runs`). A scheduled n8n
  workflow (`main-production-tick`, every 2 minutes) claims ready videos with a lease, then runs
  their next stages in order until a stage reports `waiting` (external job running), `failed`,
  `budget_blocked`, or the video reaches review. Long external jobs (rendering, video clips) are
  submitted and then polled on later ticks; no n8n execution waits on them.
- **Rationale**: Survives restarts without special recovery code (an expired lease simply makes
  the video claimable again); gives one place for retries, backoff, concurrency limits, and budget
  gating; keeps each n8n execution short and observable.
- **Alternatives**: One long-running orchestrator execution per video (lost on restart, hard to
  resume); n8n queue mode with Redis (adds a service; unnecessary at 3 videos per day); an
  external job queue (rejected by the constitution's simplicity rule).

## R2. n8n runtime settings

- **Decision**: Self-hosted n8n in regular execution mode, image tag pinned at setup (latest
  stable at implementation time, recorded in `docker-compose.yml`). Key settings:
  `DB_TYPE=postgresdb` (own database `n8n`), `GENERIC_TIMEZONE=UTC` (the Operator's time zone is `settings.timezone`, FR-1718),
  `N8N_DEFAULT_BINARY_DATA_MODE=filesystem`, `EXECUTIONS_DATA_PRUNE=true` with a 14-day max age,
  `N8N_BLOCK_ENV_ACCESS_IN_NODE=true`, `N8N_RESTRICT_FILE_ACCESS_TO=/work;/data/prompts;/data/fixtures`,
  a production concurrency limit of 4, and an explicit `N8N_ENCRYPTION_KEY`.
- **Rationale**: Filesystem binary mode keeps images, audio, and video out of memory and out of
  the execution database; env-access blocking keeps secrets out of Code nodes; file access limited
  to the work volume, prompts, and fixtures.
- **Alternatives**: SQLite for n8n (weaker backup story, no shared server); queue mode (see R1).

## R3. Per-channel YouTube credentials in n8n

- **Decision**: n8n nodes cannot choose a credential at run time, so each channel gets one tiny
  **channel adapter workflow** (`int-youtube-adapter--<channel-slug>`) created from a committed
  template. It holds that channel's YouTube OAuth credential and exposes two operations:
  `api_request` (method, path, query, JSON body) and `upload_video` (binary + metadata). The shared
  `int-youtube` workflow looks up `channels.adapter_workflow_id` and calls the adapter by ID.
  Every adapter call starts with `channels.list?mine=true` and aborts if the returned channel ID
  differs from `channels.youtube_channel_id`.
- **Rationale**: Keeps all YouTube logic in one shared workflow; the only per-channel copy is a
  2-node adapter with no logic; the channel-ID check makes a mis-wired adapter harmless.
- **Alternatives**: A Switch node with one branch per channel inside `int-youtube` (edits a
  shared workflow on every onboarding); storing refresh tokens in PostgreSQL and refreshing them
  manually (violates constitution III).
- Recorded in plan.md Complexity Tracking.

## R4. Google sign-in, scopes, and Drive access

- **Decision**: One Google Cloud project owned by the Operator, with one OAuth client set to
  "In production" without verification (clarification Q5). Credentials in n8n:
  - one **Google Drive OAuth2** credential, scope `drive.file` (the system only touches files and
    folders it created; brand assets enter through the onboarding form so the system creates them);
  - one **YouTube OAuth2** credential per channel, scopes `youtube.upload` and `youtube.force-ssl`
    (captions, privacy updates, channel check);
  - one **YouTube Data API key** credential for public research data (no user data).
- **Rationale**: Least privilege; Google service accounts have no Drive storage of their own, so a
  user credential is required for a personal Drive; `drive.file` avoids the restricted full-Drive
  scope.
- **Consequence**: Files added to the Drive tree by hand are invisible to the system. The
  onboarding runbook says so, and brand assets are uploaded through the onboarding form.
- **Alternatives**: Full `drive` scope (restricted scope, broader blast radius); service account
  with a shared drive (requires Google Workspace).

## R5. YouTube publishing behavior (verify at setup)

- **Decision**: Upload with `status.privacyStatus=private` set explicitly on every request
  (YouTube defaults to public when omitted, per the revision history entry dated 2026-11-02, which
  also lifted the old private lock on unaudited API projects). Scheduled publishing sets
  `status.publishAt` (with private status) in `stage-publish` after processing and the approval
  re-check, never at upload. Each upload sets `status.selfDeclaredMadeForKids` from
  the channel and `status.containsSyntheticMedia` from the review decision. Captions are uploaded
  with `captions.insert`; thumbnails with `thumbnails.set` (failure tolerated for Shorts).
  Processing is tracked with `videos.list` (`processingDetails`, `status`).
- **Quota**: Per-method quota costs and the separate upload bucket are stored in the
  `provider_quotas` table and checked before calls. The documentation showed inconsistent upload
  costs in late 2026, so the setup runbook includes confirming the numbers in the Cloud Console.
- **Duplicate-upload guard**: Before `videos.insert`, the system records upload intent. If a
  previous attempt has intent but no stored video ID, it first lists the channel's most recent
  uploads and adopts a private video with the same title, created after the recorded intent, whose
  duration matches the final video within 1 second, instead of uploading again.
- **Alternatives**: Upload private before review so the Operator reviews on YouTube (contradicts
  the requirement order; resolved in the spec).

## R6. Text AI: Claude over HTTP

- **Decision**: `cap-llm` and `cap-web-research` call the Claude Messages API with the n8n HTTP
  Request node (`anthropic-version: 2026-10-21`). Default model `claude-opus-5-5` for every text
  route, with `output_config.effort` set per route in configuration (`low` for metadata and
  thumbnail text, `medium` for topic selection and storyboards, `high` for scripts and fact
  checks). Structured JSON uses `output_config.format` (JSON schema); no temperature or prefill.
  The server-side refusal fallback (`fallbacks` with the `server-side-fallback-2026-07-01` beta
  header, **verify at setup**) is off by default. A route may enable it only if the fallback model
  can be named and that model is configured as an approved alternative
  (`provider_configs.fallback_for`) with pricing; otherwise the API could switch models without
  the Operator's approval (constitution VI, BR-1403). Costs are settled against the model the
  response reports. A `stop_reason: "refusal"` is a permanent stage failure.
- **Research**: `cap-web-research` adds the server tool `web_search_20260209` with `max_uses`
  from configuration. Sources are taken from the `web_search_tool_result` blocks (URL, title,
  page age), not from model-written text. Citations cannot be combined with
  `output_config.format`, so research is a free-text call followed by a small structured call that
  turns the notes into JSON. `pause_turn` is handled by re-sending the conversation.
- **Cost**: `usage.input_tokens`, `usage.output_tokens`, cache read/write tokens, and
  `usage.server_tool_use.web_search_requests` are priced with the `provider_pricing` table
  (Claude Opus 5.5 list price is $4 / $20 per million tokens; web search is billed per 1,000
  searches). Prices live in configuration, never in workflows.
- **Retry classes**: 429 (except spend-cap), 500, 529, and network timeouts are retryable;
  400, 401, 402, 403, 404, 413, and refusals are not.
- **Alternatives**: n8n's LangChain chat-model nodes (hide usage fields needed for cost
  tracking); cheaper default models (the Operator may switch per route in configuration).
- **Update 2026-12-07 (lower AI cost, FR-1410)**: one discovery run cost $0.78, $0.62 of it the web
  research call (115k input tokens: every search result is read again by each later step of the
  search loop). Web research now runs on Claude Sonnet 5.5 ($2 / $10) and extraction on its own
  route `extract`, Claude Haiku 5.5 ($0.10 / $0.50) at low effort; evaluation, scripts and checks stay
  on Claude Opus 5.5. Discovery allows 3 searches instead of 5. Prompt caching does not help these
  calls: each prompt is a one-off request below the minimum cacheable length. Short answers reserve
  a smaller output budget (extraction 8,000, channel names 4,000, duplicate judging 2,000 tokens),
  and `cap-llm` still retries once with twice the budget when an answer is cut off.

## R7. Images and video clips: fal.ai (verify at setup)

- **Decision**: `cap-image` and `cap-video-clip` call fal.ai. Images use the synchronous endpoint
  (seconds); clips use the queue API (submit → request ID → poll status → fetch result), driven by
  the tick so no execution waits. Clips are image-to-video from the scene's generated image, which
  keeps clips visually consistent with stills. Result media URLs are downloaded immediately to
  `/work` and stored in Drive. Model endpoint IDs, aspect ratios, and per-unit prices are
  configuration; fal does not return a price per request, so actual cost = configured unit price ×
  units (marked `estimated`).
- **Fallback**: A clip that fails, is refused, or does not fit the budget becomes an image with a
  motion effect (approved alternative, spec FR-603).
- **Alternatives**: Separate vendors per modality (more accounts and contracts).

## R8. Voiceover and captions

- **Decision**: `cap-tts` calls ElevenLabs text-to-speech **with timestamps**, one request per
  scene, using the channel's voice ID and settings; continuity between scenes uses the request
  stitching fields ElevenLabs offers (previous/next text or request IDs, **verify at setup**).
  Per-scene audio gives exact scene durations for the storyboard. The renderer concatenates scene
  audio, normalizes loudness to about −14 LUFS, and builds captions from the returned character
  alignment: characters → words → cues (long-form: up to 2 lines of 42 characters and 7 seconds;
  Shorts: 1–3 words per burned-in cue). Outputs: `captions.srt`, `captions.vtt`, `captions.json`
  (word timings), and `captions.ass` (Shorts burn-in style).
- **Sync**: Because cues come from the alignment of the exact audio used, sync holds by
  construction; validation still checks that cue offsets match measured scene durations within the
  300 ms tolerance and that no cue extends past the audio.
- **Length control**: If total voiceover length is out of range by ≤ 15 %, regenerate with an
  adjusted speaking speed; otherwise send the script back to `script_write` with a corrected word
  target (counts toward the attempt limit).
- **Cost**: ElevenLabs bills characters against a plan; the Operator records the effective USD
  per 1,000 characters in `provider_pricing`.
- **Alternatives**: Separate speech-to-text alignment (extra model and CPU on the laptop;
  unnecessary given TTS timestamps).

## R9. Rendering service

- **Decision**: One small Python 3.12 service (`renderer`) built locally from a slim Debian image
  with the distribution's FFmpeg, FastAPI, and Pillow. It works only on files in the shared `/work`
  volume and has no internet access and no credentials. Endpoints: synchronous `probe`,
  `captions`, `audio/concat`, `thumbnail`, `image-check`; asynchronous `render` jobs (one at a
  time, job state saved as files so a restart marks running jobs failed and the tick retries them).
- **Render method**: each scene is rendered to its own segment (image with zoom/pan motion or a
  trimmed/looped clip, scaled to 1080×1920 or 1920×1080 at 30 fps, short fade in/out, on-screen
  text), segments are cached, joined with the concat demuxer, then voiceover is muxed and (Shorts)
  captions burned in. Output H.264 + AAC MP4 with fast start. A retry re-renders only missing or
  changed segments.
- **Thumbnail**: AI background image plus title text and brand elements composed with Pillow
  (image models render text poorly), 1280×720, under 2 MB.
- **Alternatives**: FFmpeg in n8n's Execute Command node (forbidden by constitution I and disabled
  by default in recent n8n); a hosted render API (SaaS, cost).

## R10. Duplicate topic detection

- **Decision**: PostgreSQL `pg_trgm` similarity on normalized topic titles and summaries against
  the channel's topics from the last 365 days (used, in progress, rejected); threshold 0.45 in
  settings. Candidates between 0.30 and 0.45 are judged by a low-effort Claude call.
- **Alternatives**: Embeddings with pgvector (needs a second AI provider for embeddings; more
  moving parts).
- **Update (2026-12-06, Operator decision)**: pgvector added **alongside** `pg_trgm`. Each candidate's
  title and summary is embedded (`cap-embed`, 1024 dimensions) and compared with the channel's recent
  topics by cosine similarity; at or above `semantic_similarity_threshold` (0.88) it is a duplicate by
  meaning, and up to 0.08 below it goes to the same Claude judge. Topics keep their embedding.
  Anthropic offers no embedding model (its documentation points to Voyage AI), so Claude cannot fill
  this capability. Two live providers are wired, the Operator activates one: Voyage AI (`voyage`,
  credential `voyage-api`; Atlas host `https://ai.mongodb.com/v1` by default, `api.voyageai.com` for
  older keys) and OpenAI (`openai`, credential `openai-api`, a `text-embedding-3` model with
  `dimensions` 1024). Both are unverified live. Vectors of different models are never compared:
  topics keep `embedding_model` and the meaning check only looks at topics embedded with the active
  model. Without an active embedding provider the stage runs exactly as before.
  PostgreSQL is the same official Alpine image with pgvector 0.8.7 compiled in (`db/postgres/`).
- **Update (2026-12-07, lower AI cost)**: the same vectors now also save cost. Discovery embeds
  candidate niche names and drops those that mean the same as a known niche before the YouTube
  searches and the evaluation (FR-111). A video's research looks up the channel's earlier research on
  topics with cosine similarity ≥ 0.75 (`research_memory()`, at most 3, last 365 days, never for
  `fast_changing` niches), gives its facts and pages to the model, and allows 2 searches instead of 5
  (FR-112). The threshold is lower than the duplicate one because related topics, not identical
  ones, share facts. Both checks need an active embedding provider; without one nothing changes.

## R11. Approval page

- **Decision**: n8n Webhook workflows serve a plain HTML review page (`GET /webhook/review`) and
  accept decisions (`POST /webhook/review/decision`) on `127.0.0.1` only, protected with a Basic
  Auth credential. The page lists pending videos (thumbnail, title, description, tags, Drive links
  to the preview video and reports, cost, quality summary, synthetic-content toggle), pending
  niches, and pending channel links. Notifications are outbound email over SMTP.
- **Rationale**: Clarification Q1; no inbound internet exposure; no separate web app.
- **Alternatives**: n8n Form Trigger (cannot list dynamic items well); Telegram buttons (needs an
  inbound tunnel).
- **Superseded in part (2026-12-02)**: the HTML page moves to the web application (R17); the
  decision webhook stays in n8n but takes JSON and Header Auth from the web server. Email
  notifications and the localhost-only rule are unchanged.

## R12. Schema migrations

- **Decision**: Plain SQL migration files in `db/migrations/`, applied by `dbmate` as a one-shot
  Compose service before n8n starts; dbmate records applied versions in `schema_migrations`.
- **Alternatives**: A hand-written psql loop (reinvents dbmate); an ORM migration tool (needs an
  application runtime the project otherwise does not have).

## R13. Budget enforcement in the database

- **Decision**: SQL functions `budget_reserve(...)` and `budget_settle(...)` do the check and the
  ledger write in one transaction, serializing on the day's row in `budget_days`
  (`SELECT … FOR UPDATE`). `cap-*` workflows call them before and after every paid request, so
  pipeline stages cannot skip the check. Missing pricing for a provider/model makes the reserve
  fail ("fail closed").
- **Alternatives**: Checks in n8n Code nodes (race-prone with parallel videos).

## R14. Testing n8n workflows

- **Decision**:
  - A separate test stack (`docker compose -p ytauto-test`, own volumes, port 5679) with every
    capability set to the **mock provider**, which returns fixture files (`fixtures/`) and zero
    cost.
  - `test-*` workflows call target workflows with fixture inputs and fail (Stop and Error) when
    an assertion on PostgreSQL state fails; a pytest driver imports workflows with the n8n CLI,
    runs each test workflow with `n8n execute`, and checks the exit code and database state.
  - Renderer: pytest unit and contract tests against the OpenAPI contract with fixture media.
  - Database: migration test on an empty database plus constraint tests (pytest + psycopg).
  - `scripts/check_workflows.py` lints exported workflows (node count ≤ 40, Code node ≤ 100 lines
    and no network calls, error workflow set, description present, no secret-like strings).
  - `gitleaks` as a pre-commit hook.
- **Alternatives**: Manual testing only (fails constitution XI); a mock HTTP server container
  (extra service; in-workflow mock branches are simpler and also give a production dry-run).

## R15. Backups

- **Decision**: A `backup` container (same PostgreSQL image) runs a loop: `pg_dump` of both the
  `n8n` and `ytauto` databases daily into the host folder `./backups` (bind mount, outside Docker
  volumes), keeping 14 days. `scripts/restore.sh` restores into an empty stack. The runbook tells
  the Operator to store `N8N_ENCRYPTION_KEY` and `.env` separately (password manager).
- **Alternatives**: Host cron or launchd (host configuration outside the repository); a
  third-party backup image (another dependency to trust).

## R16. Host resources (macOS Docker Desktop)

- **Decision**: Recommend at least 6 CPUs and 10 GB RAM for Docker Desktop; minimum 4 CPUs and
  8 GB. Container limits: renderer 3 CPUs / 4 GB, n8n 2 GB, PostgreSQL 1 GB, backup 256 MB. One
  render at a time; at most 2 videos producing in parallel. FFmpeg runs on CPU (no GPU in Docker
  on macOS).
- **Expected timings** (to validate in the first week): Short render ≤ 10 minutes; long-form
  render ≤ 60 minutes; three videos ready for review within 6 hours of the daily start (SC-001).

## R17. Web application (Next.js) integration

- **Decision**: one `web` service built from `./web` (Next.js App Router, TypeScript, standalone
  output, pinned Node LTS base image) on `127.0.0.1:3000`. Server components and route handlers
  read PostgreSQL through a read-only role `ytauto_web`; every change goes to an n8n `ui-` webhook
  with a shared header secret (`web-api-auth`), over the internal network. Single Operator sign-in
  with a memory-hard scrypt password hash in `.env` (Node's built-in `crypto.scrypt`, N=2^17, r=8, p=1; chosen over argon2id during T112 to avoid a native add-on, allowed by constitution III "argon2id or equivalent") and a sealed `SameSite=Strict` HttpOnly cookie.
  Previews stream from the `work` volume mounted read-only.
- **Rationale**: PROJECT_REQUIREMENTS.md "Next.js Web Application" (approved architecture);
  keeps n8n as the only automation engine and PostgreSQL as the only state; no new tables; the
  read-only role makes "the web application cannot bypass approvals" a database fact rather than a
  coding rule; a header secret is the simplest n8n webhook authentication that never reaches a
  browser.
- **Alternatives**:
  - Web writes directly to PostgreSQL: duplicates validation and event logging outside n8n and
    gives the web process rights to write `approvals`. Rejected.
  - n8n public REST API (`/api/v1`) for status and executions: needs an n8n API key with
    administrative reach in the web process, and execution data is pruned after 14 days.
    Rejected; the application tables hold the permanent history.
  - Keep the n8n HTML review page and add the rest to it: no sessions or components, hard to test,
    would exceed the 40-node rule. Rejected.
  - A users table, NextAuth/Auth.js, or OAuth sign-in: multi-user machinery for one Operator
    (spec Out of Scope). Rejected.
  - Previews via Drive only: needs Drive tokens in the web process or a public link. Kept only as
    the fallback link.
- **Verify at implementation**: current Next.js major (16 at the time of writing; its request
  interception file is `proxy.ts`), Node LTS tag, and that `output: "standalone"` builds on
  arm64 and amd64.

## Remaining items with defaults (from the spec's Open Questions)

Notifications by email; burned-in captions on Shorts only; no background music; niche discovery
on demand only with a per-run cap; weighted channel allocation rotating the long-form slot;
failed slots not refilled; intermediate files kept; English by default. All are settings or small
switches in this design and can change without restructuring.
