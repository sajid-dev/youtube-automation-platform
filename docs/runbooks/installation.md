# Installation

How to install the YouTube automation stack on the Operator's Mac. The stack is local only: the
n8n editor is reachable at `http://localhost:5678` and the web application at
`http://localhost:3000`, and nowhere else.

> **Status of this guide.** Steps 1–8 were followed on a fresh copy at Milestone 2 (record at the end).
> Everything added since is covered by automated tests but has **not been followed from this guide**.

## 1. Prerequisites

| Item | Requirement |
| ---- | ----------- |
| macOS | Recent version with Docker Desktop installed |
| Docker Desktop | Settings → Resources: at least **4 CPUs and 8 GB memory** (recommended 6 CPUs / 10 GB). Docker Compose v2.24 or newer |
| Disk | At least 30 GB free for images, the database, and working files |
| Command-line tools | `git`, `openssl`, `gitleaks` (`brew install gitleaks`), Python 3.12 or newer (only for running tests) |

Pinned versions used by the stack: n8n `3.4.2`, PostgreSQL `17.12-alpine`, dbmate `2.38.2`,
renderer built on `python:3.12.16-slim-bookworm` with Debian FFmpeg, web application built on
`node:24.23.0-alpine3.24` (Next.js `16.5.0`).

**Short way.** After step 2, one command does steps 3, 4 and 6 (and is the same command you run after
every update, see "Updating to a new version" below):

```bash
scripts/stack.sh setup
```

It creates `.env`, builds the images, asks for the web application's Operator username and password,
starts the stack, creates the n8n credentials and imports the workflows. What it cannot do for you:
saving `N8N_ENCRYPTION_KEY` (step 3), the n8n owner account (step 5) and filling in the credential
placeholders (step 6 table). The steps below are the same procedure one command at a time.

## 2. Get the code and enable the secret scanner

```bash
git clone <your repository URL> youtube-automation-platform
```

```bash
cd youtube-automation-platform
```

```bash
scripts/install-git-hooks.sh
```

The hook runs `gitleaks` on every commit and blocks commits that contain keys or tokens.

## 3. Create `.env`

```bash
scripts/init-env.sh
```

This copies `.env.example` to `.env` (git-ignored, readable only by you), generates every password
and the n8n encryption key, and sets `TZ` / `GENERIC_TIMEZONE` to this Mac's timezone. Use
`scripts/init-env.sh --timezone Europe/London` to choose another timezone. On an existing `.env` it
changes no value and only appends variables that a newer `.env.example` added (it prints their
names).

Then, **before going further**:

1. Open `.env` and copy the `N8N_ENCRYPTION_KEY` value into your password manager. Without it,
   every credential stored in n8n (YouTube, Drive, AI providers) is unrecoverable after a restore.
2. Keep `.env` itself out of email, chat, and cloud notes. Back it up together with the key.

Do **not** put AI provider keys or Google tokens in `.env`. They are entered later as n8n
credentials, which n8n encrypts with the key above.

## 4. Start the stack

Build the images and set the web application's Operator username and password (the username
defaults to `operator`; the password is asked twice, never shown; only
its hash goes into `.env`):

```bash
docker compose build
```

The first build compiles pgvector into the PostgreSQL image (`db/postgres/`) and takes a few minutes.

```bash
scripts/set-web-password.sh
```

```bash
docker compose up -d --wait
```

The first start creates the databases and the web application's read-only database role.
Expected result:

```bash
docker compose ps -a
```

| Service | Expected state |
| ------- | -------------- |
| `postgres` | `Up (healthy)` |
| `migrate` | `Exited (0)` — applies database migrations, then stops |
| `renderer` | `Up (healthy)` |
| `n8n` | `Up (healthy)`, port `127.0.0.1:5678->5678/tcp` |
| `web` | `Up (healthy)`, port `127.0.0.1:3000->3000/tcp` |
| `backup` | `Up (healthy)` after its first dump in `./backups` |

Check n8n directly:

```bash
curl -s http://127.0.0.1:5678/healthz
```

Expected: `{"status":"ok"}`.

## 5. Create the n8n owner account

Open <http://localhost:5678> in a browser on this Mac and create the owner account (email and a
strong password; store it in your password manager). n8n always requires this login.

## 6. Create the n8n credentials and import the workflows

```bash
scripts/setup-credentials.sh
```

This creates the credentials the workflows reference by ID (nothing secret is printed):

| Credential | What the script does | What you do |
| ---------- | -------------------- | ----------- |
| `ytauto-db` | Writes it from `.env` (every run) | nothing |
| `web-api-auth` | Writes it from `WEB_N8N_API_KEY` in `.env` (every run) | nothing |
| `n8n-api` | Creates an n8n API key of the n8n owner, scoped to creating, publishing and archiving credentials and workflows, and stores it here (every run; the key is kept). Used only by `ui-channel-adapter`, the niche page's Create workflow and Force change name. Before the n8n owner account exists it is an empty placeholder: run the script again after creating the owner | nothing |
| `drive-main` | Empty Google Drive placeholder | Sign in: [channel-onboarding.md](channel-onboarding.md) step 3 |
| `notify-smtp` | Empty SMTP placeholder | n8n editor → Credentials → notify-smtp: your mail provider's SMTP host, port, user and app password. **Until this is filled in, no alert email is ever delivered** (failures and budget stops show only in the web application, as `notification_undelivered` events) |
| `review-basic-auth` | User `operator` with a random password nobody knows | n8n editor → Credentials → review-basic-auth: set your own password (password manager) |
| `anthropic-api` | Empty Anthropic placeholder (header `x-api-key`) | Paste the API key: [provider-keys.md](provider-keys.md) |
| `youtube-api-key` | Empty YouTube Data API key placeholder (query `key`) | Paste the API key: [provider-keys.md](provider-keys.md) |
| `fal-api` | Empty fal.ai placeholder (header `Authorization`) | Run `scripts/set-fal-key.sh` and paste the key when asked: [provider-keys.md](provider-keys.md) |
| `elevenlabs-api` | Empty ElevenLabs placeholder (header `xi-api-key`) | Paste the API key: [provider-keys.md](provider-keys.md) |
| `voyage-api` | Empty Voyage AI placeholder (header `Authorization`) | Optional, embeddings: `Bearer ` and the key ([provider-keys.md](provider-keys.md) 5b) |
| `openai-api` | Empty OpenAI placeholder (header `Authorization`) | Optional, embeddings instead of Voyage AI: `Bearer ` and the key ([provider-keys.md](provider-keys.md) 5b) |

Existing placeholders are never overwritten, so running it again is safe.

```bash
scripts/import-workflows.sh
```

Imports every workflow in `workflows/` (not `workflows/templates/` or `workflows/test/`) with its
fixed ID and publishes it. Expected last line: `import-workflows: N workflow(s) imported and
published`. Publishing takes a few minutes; it prints `published N of M` as it goes. **Do not interrupt
it**: workflows not yet published stay switched off. If it reports "could not publish", run
`scripts/setup-credentials.sh` first.

Open <http://localhost:3000> and sign in with the username and password from step 4
([web-app.md](web-app.md) describes the pages). On the **Settings** page enter the values the stack
cannot guess (`timezone`, `operator_name` for approvals, `notify_email`, caps; see
[channel-onboarding.md](channel-onboarding.md) "Settings the stack needs before planning"), and
models and prices under **Providers** ([provider-pricing.md](provider-pricing.md)). Videos are then started
on the **Stories** page ([web-app.md](web-app.md) "Stories"). Check once that a
backup restores ([backup-restore.md](backup-restore.md)).

## 7. Run the automated checks

```bash
scripts/run-tests.sh
```

This runs the workflow lint, the secret scan, configuration tests, the renderer and web image
tests, and the database, workflow and web tests against a separate **test stack** (project
`ytauto-test`, n8n on port 5679, web on port 3001, its own volumes and
throwaway passwords in `.env.test`). The test stack is removed when the run ends. Expected last
line: `==> all checks passed`. The first run creates `.venv` with the test dependencies
(`tests/requirements.txt`). A full run takes a long time; `scripts/run-tests.sh --no-stack` runs only
the checks that need no test stack.

## Updating to a new version

After `git pull` (or any change to `workflows/`, `db/migrations/`, `.env.example` or the images):

```bash
scripts/stack.sh setup
```

In order, it: adds new `.env` variables (existing values are kept), builds the images, **backs up
both databases and saves the workflows as n8n has them** (`./backups`, `./backups/workflows-<stamp>/`),
creates the pgvector extension if missing, starts the stack (the `migrate` service applies new
migrations before n8n starts), repairs the web application's database role, adds new credential
placeholders and imports and publishes every workflow.

Two things to know:

- **Workflows are replaced by the files in `workflows/`.** A change made only in the n8n editor is
  lost unless it was exported first (`scripts/export-workflows.sh`, then commit). A copy of what n8n
  had is in `./backups/workflows-<stamp>/`. Nodes you enabled by hand, such as the weekly niche
  discovery schedule, are disabled again.
- A new credential placeholder (the setup lists any it created) is empty until you fill it in.

This also covers older installations: one from before the web application (new variables, the
read-only role, `web-api-auth`, the Operator password) and one from before pgvector. The
one-command-at-a-time equivalents are in [web-app.md](web-app.md) "First setup" and
[startup-shutdown.md](startup-shutdown.md).

## 8. Keep the Mac available during the production window

Daily production needs the Mac awake and online (spec FR-1508):

- Docker Desktop → Settings → General: enable **Start Docker Desktop when you sign in**. All
  services use `restart: unless-stopped`, so they come back when Docker starts.
- System Settings → Energy (or Battery → Options on a laptop): enable **Prevent automatic sleeping
  when the display is off** while on power adapter.
- For a one-off long run you can also keep the Mac awake from a terminal: `caffeinate -dims`.

If the Mac was asleep at the daily start time, production catches up when it wakes on the same day.

## Starting over (fresh installation)

To throw the whole installation away and set it up again, for example after `.env` was lost or no
longer matches the database:

```bash
scripts/reset-stack.sh
```

It lists what it will delete and asks you to type `delete everything`. It then saves the current
`.env`, n8n's config file (which holds the encryption key the stored credentials need) and a dump of
both databases into `./backups/pre-reset-<stamp>/`, and only then removes the containers and the
volumes `ytauto_pgdata`, `ytauto_n8n_data` and `ytauto_work` and deletes `.env`. If a dump fails,
nothing is deleted. `--no-backup` skips the dumps (use it when PostgreSQL will not start).

Gone afterwards: every channel, niche, topic, video record, setting, the n8n owner account and every
credential entered in n8n, including the Drive sign-in. Kept: `./backups`, the built images, the code,
the files in Google Drive and anything already on YouTube. The test stack is not touched.

Then install again from step 3:

```bash
scripts/stack.sh setup
```

Save the new `N8N_ENCRYPTION_KEY`, create the n8n owner account and fill in the credential
placeholders again (steps 5 and 6). The `pre-reset` dumps restore with `scripts/restore.sh` only
together with the encryption key saved next to them ([backup-restore.md](backup-restore.md)); delete
that folder once you no longer need it, since it holds secrets.

## What is where

| Thing | Location |
| ----- | -------- |
| Application database | PostgreSQL database `ytauto` (role `ytauto`), volume `ytauto_pgdata` |
| n8n's own data | PostgreSQL database `n8n` (role `n8n`) and volume `ytauto_n8n_data` |
| Working media files | volume `ytauto_work`, mounted at `/work` in n8n and the renderer |
| Secrets | `.env` (git-ignored) and the n8n credential store |
| Web application | service `web`, <http://localhost:3000>; reads the database as `ytauto_web` (read only), `/work` mounted read only |
| Logs | `docker compose logs <service>`; each container keeps at most 5 × 10 MB |
| Execution history | kept 14 days (`EXECUTIONS_DATA_MAX_AGE=336` hours) |

## Security notes

- Only n8n and the web application publish a port, both bound to `127.0.0.1`. PostgreSQL and the
  renderer are on an internal network with no internet access.
- The web application can read the database but not change it; every change goes through n8n's
  `ui-` webhooks with the `web-api-auth` key. It never holds provider keys or OAuth tokens.
- n8n runs with environment access blocked in nodes and the Execute Command, SSH, and local file
  trigger nodes disabled, so shell commands and FFmpeg can only run in the renderer.
- n8n logs a deprecation notice about the internal task-runner mode. It is the intended setting
  here: external runners would add another container without benefit for a single-Operator system.

## Manual check record

| Date | Check | Result |
| ---- | ----- | ------ |
| 2026-12-02 | Fresh copy of the repository, steps 3–6 followed as written (separate project name and port) | All services healthy; `run-tests.sh` passed |
