# YouTube Automation Platform

A self-hosted system that researches, scripts, illustrates, voices, renders and archives YouTube
videos for several channels, holds every video for a human decision and publishes
the approved ones. It runs entirely on one Mac with Docker Compose.

- **Stories first.** You ask for stories (topic, research, script, check, storyboard) per channel; a video is
  made only from a story you approve. An optional daily plan (off by default) creates them by itself: two
  Shorts (9:16, ≤ 60 s) and one long-form video (16:9).
- **Nothing goes public without approval.** Each finished video lands in a review queue with its
  quality report, cost report and Drive links.
- **Budgets are enforced** per video, per day and per channel before any paid AI call.
- **Channels are isolated**: each has its own configuration, Drive folder tree, brand assets and
  YouTube credential.
- **AI providers are replaceable**: pipeline stages call capabilities (text, research, image, video
  clip, voiceover), never a provider directly. Mock providers make the whole pipeline runnable at
  zero cost.

The full specification is in [specs/001-youtube-automation-pipeline/](specs/001-youtube-automation-pipeline/)
([spec](specs/001-youtube-automation-pipeline/spec.md), [plan](specs/001-youtube-automation-pipeline/plan.md),
[tasks](specs/001-youtube-automation-pipeline/tasks.md)); the original brief is
[PROJECT_REQUIREMENTS.md](PROJECT_REQUIREMENTS.md).

## Status

| Milestone | Scope | State |
| --------- | ----- | ----- |
| 1 | Local foundation: Compose, n8n, PostgreSQL, secrets, logging, health checks | Done |
| 2 | Channels, YouTube OAuth, Google Drive, folder structure | Done |
| 3 | Niche discovery, topic research, daily scheduler, duplicate prevention | Done |
| 4 | Script, storyboard, images, clips, voiceover, captions, thumbnail, metadata | Done |
| 5 | FFmpeg rendering, validation, Drive archival, manifests and cost reports | Done |
| 6 | Approval, YouTube upload and publishing | Done with the mock channel adapter |
| 7 | Reliability, backups, final end-to-end tests, documentation | Mostly done; live-provider run, full restore check and final quality gate open |
| Duplicate topics | pg_trgm wording check plus pgvector meaning check (embeddings via Voyage AI or OpenAI, optional; Claude has no embedding model) | Done with mock embeddings; Voyage AI and OpenAI not verified live |
| Web | Next.js Operator interface and admin dashboard (stories, operations, trends, bulk recovery, themes) | Done |

Everything marked done was tested against **mock providers**. On this installation Anthropic, fal.ai,
ElevenLabs voiceover, Google Drive and private YouTube uploads have also run live (December 2026); SMTP,
public publishing and ElevenLabs images are not verified. The per-task evidence is in
[tasks.md](specs/001-youtube-automation-pipeline/tasks.md).

## Architecture

```mermaid
flowchart LR
  OP(["Operator browser<br/>localhost only"])
  subgraph Compose["docker compose project: ytauto"]
    WEB["web<br/>Next.js UI + server API<br/>127.0.0.1:3000"]
    N8N["n8n<br/>workflows + editor<br/>127.0.0.1:5678"]
    PG[("PostgreSQL 17<br/>ytauto + n8n databases")]
    R["renderer<br/>FastAPI + FFmpeg<br/>internal only"]
    MG["migrate<br/>dbmate, one-shot"]
    BK["backup<br/>daily pg_dump → ./backups"]
    W[("volume: work<br/>/work/&lt;channel&gt;/&lt;date&gt;/&lt;video&gt;")]
  end
  subgraph Cloud["External services (outbound only)"]
    AI["Claude · fal.ai · ElevenLabs"]
    G["Google Drive · YouTube Data API"]
    SM["SMTP"]
  end
  OP --> WEB
  OP -. editor .-> N8N
  WEB -->|read-only role| PG
  WEB -->|ui- webhooks + header key| N8N
  N8N <--> PG
  N8N <-->|render jobs| R
  N8N --- W
  R --- W
  MG --> PG
  BK --> PG
  N8N --> AI & G & SM
```

| Component | Role |
| --------- | ---- |
| **n8n** (`workflows/`) | The automation engine. Every production step is an n8n workflow. |
| **PostgreSQL** (`db/migrations/`) | Official image plus pgvector (`db/postgres/`). System of record: channels, niches, topics, videos, stage runs, assets, costs, approvals, settings. Constraints and triggers enforce the state machine, budgets and duplicate prevention. |
| **renderer** (`renderer/`) | A small FastAPI service that runs FFmpeg and Pillow: media probing, caption files, thumbnails, and the final render as a queued, idempotent job. It has no internet access. |
| **web** (`web/`) | Next.js + TypeScript interface: overview, review and approval, channels, niches, topics, monitoring. It reads the database through a read-only role and changes data only by calling authenticated n8n `ui-` webhooks. It never sees provider keys or OAuth tokens. |
| **Google Drive** | System of record for files. Every artifact is stored under the channel's folder tree. |

### How a video is produced

A **2-minute tick** (`main-production-tick`) picks videos that are due and advances each one
through its stages (`main-advance-video`). Each stage is an independent workflow with the same
input/output contract, and its run is recorded in `stage_runs`, so a restart resumes exactly where
production stopped and completed paid work is never repeated.

```text
topic_select → research → script_write → script_check → storyboard → (you approve the story) → images → video_clips
→ voiceover → captions → thumbnail → metadata → render → validate → package → review_request
→ (human approval) → upload → publish
```

Workflow layers:

| Prefix | Layer | Examples |
| ------ | ----- | -------- |
| `main-` | Orchestration: decides what runs next, never calls providers | daily plan, production tick, niche discovery |
| `stage-` | One production stage each | `stage-script-write`, `stage-render`, `stage-validate`, `stage-package` |
| `cap-` | One per AI capability; picks the provider, reserves and settles budget | `cap-llm`, `cap-image`, `cap-tts`, `cap-video-clip`, `cap-web-research` |
| `int-` | Integrations | Drive files/folders, renderer, YouTube, notifications, manifests, budget, event log |
| `ui-` | Webhooks the web application calls | review decision, channel onboarding |
| `ops-` | Operations | error handler, auth health, daily summary |

Long jobs (video clips, rendering) are **submitted and polled**, never waited on inside n8n. The
renderer turns each scene into a cached segment, joins them with the voiceover, and burns captions
into Shorts. `stage-validate` then checks size, duration, audio, A/V sync, caption timing, artifact
completeness, metadata limits and policy flags, sends a technical failure back to render once,
and otherwise marks the video `quality_failed`. `stage-package` reconciles the cost report against
the budget ledger, writes the channel's daily `manifest.json` to Drive and removes render scratch
files. `stage-review-request` emails the Operator with Drive links and a link to the web review
page.

Publishing starts only after the Operator's decision on the web review page. `stage-upload` checks
that the channel's credential belongs to that channel, uploads the approved bytes as **private**,
and never uploads twice (it adopts an earlier upload if an answer was lost). `stage-publish` waits
for YouTube's processing, checks the approval again, and only then makes the video public,
schedules it, or leaves it private.

### Repository layout

```text
db/migrations/        dbmate migrations (schema, functions, triggers, seed settings)
workflows/            n8n workflows as JSON, one folder per layer (imported with fixed IDs)
scripts/wfgen/        Python generators that produce the workflow JSON
scripts/              setup, import/export, credential, test and helper scripts
renderer/             FFmpeg rendering service (FastAPI) and its tests
web/                  Next.js web application and its tests
prompts/              versioned prompt templates
tests/                database, end-to-end (n8n) and configuration tests
fixtures/             media fixtures for tests
docs/runbooks/        installation, onboarding, provider keys, operations
specs/                specification, plan, data model, contracts, tasks
```

## Running it

The complete, step-by-step guide is [docs/runbooks/installation.md](docs/runbooks/installation.md).
After installing the prerequisites and running `scripts/install-git-hooks.sh`, one command does steps
2–4 below (except the n8n owner account and the keys), and the same command updates an installation
after `git pull`:

```bash
scripts/stack.sh setup
```

The short version, one command at a time:

### 1. Prerequisites

- macOS with Docker Desktop (Compose v2.24+), at least 4 CPUs and 8 GB memory assigned.
- `git`, `openssl`, `gitleaks`, and Python 3.12+ (only for the tests).

### 2. Configure

```bash
scripts/install-git-hooks.sh
```

```bash
scripts/init-env.sh
```

`init-env.sh` creates `.env` (git-ignored) with generated database passwords and the n8n
encryption key. Save `N8N_ENCRYPTION_KEY` in a password manager: without it, the credentials
stored in n8n cannot be recovered. **Never put provider keys or Google tokens in `.env`**: they
are entered as n8n credentials, which n8n encrypts.

### 3. Start

```bash
docker compose build
```

```bash
scripts/set-web-password.sh
```

```bash
docker compose up -d --wait
```

```bash
docker compose ps -a
```

`postgres`, `renderer`, `n8n`, `web` and `backup` should be healthy; `migrate` exits with code 0
after applying the migrations.

### 4. Set up n8n

1. Open <http://localhost:5678> and create the n8n owner account.
2. Create the credentials and import the workflows:

   ```bash
   scripts/setup-credentials.sh
   ```

   ```bash
   scripts/import-workflows.sh
   ```

3. Fill in the credential placeholders in the n8n editor (Drive sign-in, SMTP, review password,
   Anthropic, YouTube Data API, fal.ai, ElevenLabs, and optionally Voyage AI or OpenAI for
   embeddings) following
   [provider-keys.md](docs/runbooks/provider-keys.md) and
   [channel-onboarding.md](docs/runbooks/channel-onboarding.md).

### 5. Use it

Open <http://localhost:3000> and sign in with the username and password from step 3. From there you can run
niche discovery, approve niches, onboard channels, watch production and review finished videos
([web-app.md](docs/runbooks/web-app.md)). Starting, stopping and troubleshooting:
[startup-shutdown.md](docs/runbooks/startup-shutdown.md).

Only n8n and the web application publish ports, both on `127.0.0.1`. PostgreSQL and the renderer
sit on an internal network with no internet access.

### Running it day to day

| Task | Where |
| ---- | ----- |
| Start, stop, status, logs, back up now | `scripts/stack.sh start` / `stop` / `status` / `logs <service>` / `backup` ([startup-shutdown.md](docs/runbooks/startup-shutdown.md)) |
| Update after `git pull` | `scripts/stack.sh setup`: backs up, migrates, re-imports the workflows ([installation.md](docs/runbooks/installation.md) "Updating to a new version") |
| Start over from nothing | `scripts/reset-stack.sh` (asks first, dumps both databases, deletes the volumes and `.env`), then `scripts/stack.sh setup` ([installation.md](docs/runbooks/installation.md) "Starting over") |
| Caps, schedule, notification address, providers and prices | web **Settings** ([provider-pricing.md](docs/runbooks/provider-pricing.md)) |
| A failed or blocked video | video page, **Retry** or **Abandon** ([failure-recovery.md](docs/runbooks/failure-recovery.md)) |
| Backups and restore | daily dumps in `./backups` ([backup-restore.md](docs/runbooks/backup-restore.md)) |
| New or leaked keys | [credential-rotation.md](docs/runbooks/credential-rotation.md) |
| What covers which requirement | [docs/traceability.md](docs/traceability.md) |
| First run with real providers | [docs/validation/2026-real-provider-run.md](docs/validation/2026-real-provider-run.md) (not run yet) |

Housekeeping runs hourly (review reminders, resending failed mail, removing old working copies,
stopping production when the disk is nearly full) and channel authorizations are checked daily.

## Tests

```bash
scripts/run-tests.sh
```

Runs the workflow lint, the secret scan, configuration tests, renderer and web unit tests, then
starts a separate **test stack** (project `ytauto-test`, n8n on port 5679, web on 3001, throwaway
passwords in `.env.test`, mock providers) and runs the database, end-to-end workflow and web tests
against it. The test stack is removed afterwards; set `KEEP_TEST_STACK=1` to keep it. The test
stack never touches the production stack or its `.env`.

The test stack renders flat-colour stand-ins instead of real pictures, so end-to-end tests run
several times faster (the renderer's own tests always render for real). Before relying on a change
to rendering, run the whole suite with real rendering:

```bash
TEST_RENDER_STUB=0 scripts/run-tests.sh
```

Useful subsets:

```bash
.venv/bin/python -m pytest -q tests/e2e/test_production_m5.py
```

```bash
docker build -q --target base -t ytauto-renderer:dev-base renderer/
```

## Changing workflows

The workflow JSON files in `workflows/` are the source of truth: they are what
`scripts/import-workflows.sh` imports and what an edit in the n8n editor exports back to
(`scripts/export-workflows.sh`). An edit made only in the editor is replaced by the next import
(`scripts/stack.sh setup` keeps a copy in `./backups/workflows-<stamp>/` first), so export and commit it. The stage workflows from Milestones 4 and 5 are written by small
Python generators in `scripts/wfgen/` because they share a lot of code; change the generator,
rerun it, then lint and import:

```bash
.venv/bin/python scripts/wfgen/stages_m5.py
```

```bash
.venv/bin/python scripts/check_workflows.py workflows
```

```bash
scripts/import-workflows.sh
```

Conventions (naming, node limits, error handling, credentials by reference only) are in
[docs/workflow-conventions.md](docs/workflow-conventions.md) and
[scripts/wfgen/README.md](scripts/wfgen/README.md).

## Security

- No API keys or OAuth tokens in the repository or in `.env`; `gitleaks` runs on every commit.
- n8n blocks environment access in nodes and disables shell-execution nodes; FFmpeg runs only in
  the renderer.
- The web application is protected by a password login, reads the database read-only, and changes
  data only through n8n webhooks that check a shared key server-side.
- Publishing requires an explicit human approval recorded in the database.
- Keep `.env` (above all `N8N_ENCRYPTION_KEY`) somewhere safe: backups are useless without it.
