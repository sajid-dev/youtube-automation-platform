# Web application

The Operator interface at <http://localhost:3000> (Compose service `web`, Next.js). It shows the
production state from PostgreSQL and sends every change to n8n. It never changes the database
itself and holds no provider keys or OAuth tokens (constitution XII; contracts/web-app.md).

> **Status (Milestone 3).** Built: sign-in, Overview, Videos and video history, Monitor, Topics,
> video content (script, storyboard, sources, captions, metadata) and local file preview, Channels,
> Niches and the Review queue for niche and channel-link decisions. Not built yet: video review and
> approval (Milestone 6, T124/T129) and Settings (Milestone 7, T126). Retry and Abandon answer "not
> available yet" until T098.

## How it fits together

| Direction | Path | Protection |
| --------- | ---- | ---------- |
| Browser → web | `http://127.0.0.1:3000` only | Operator password, sealed session cookie, same-origin check on every POST |
| web → PostgreSQL (read) | `postgres:5432`, role `ytauto_web` | SELECT only; read-only transactions; 5 s statement timeout |
| web → n8n (write) | `http://n8n:5678/webhook/ui/*` on the internal network | Header `X-Ytauto-Key` = `WEB_N8N_API_KEY`, checked by n8n credential `web-api-auth` |
| web → `/work` | read-only mount | files served only if their real path stays inside `/work`; fixed list of file types |

## First setup (new or existing installation)

1. Add the web variables to `.env` (keeps every existing value; prints names only):

   ```bash
   scripts/init-env.sh
   ```

   It adds `WEB_DB_USER`, `WEB_DB_PASSWORD`, `WEB_N8N_API_KEY`, `WEB_SESSION_SECRET`,
   `WEB_OPERATOR_PASSWORD_HASH` (empty) and `WEB_HOST_PORT` with generated secrets.

2. Recreate `postgres` so it receives the web role variables, and create the read-only role on the
   existing volume (a new volume gets it automatically from `db/init/02-create-web-role.sh`):

   ```bash
   docker compose up -d postgres --wait
   ```

   ```bash
   scripts/setup-web-role.sh
   ```

3. Write the n8n credential `web-api-auth` from `.env`:

   ```bash
   scripts/setup-credentials.sh
   ```

4. Build the image and set the Operator password (asked twice, not shown; at least 12
   characters). Only an scrypt hash is written to `.env`:

   ```bash
   docker compose build web
   ```

   ```bash
   scripts/set-web-password.sh
   ```

5. Start everything:

   ```bash
   docker compose up -d --build --wait
   ```

   `docker compose ps` shows `web` as `Up (healthy)` with `127.0.0.1:3000->3000/tcp`.

6. Open <http://localhost:3000>, sign in with the password from step 4.

To change the password later, run `scripts/set-web-password.sh` again; it recreates the `web`
container so the new hash applies at once.

## Sign-in and sessions

- One Operator, one password. There are no user accounts.
- The session is an encrypted, signed cookie (`HttpOnly`, `SameSite=Strict`). It ends after 12
  hours without activity. **Sign out** ends every session signed in before that moment (until the
  `web` container restarts; cookies always expire after 12 idle hours).
- Five wrong passwords within 15 minutes block sign-in until the oldest attempt is 15 minutes old.
  All connections arrive through Docker's port forward, so the limit is shared by every browser.
  Restarting `web` clears it.
- Failed sign-ins are logged as `login_failed` (never with the password): `docker compose logs web`.

## Pages

| Page | Shows |
| ---- | ----- |
| Overview `/` | today's plan and videos by status, spend against the daily cap and per channel (`budget_status()`), videos awaiting review or needing attention, pending niche and link decisions, recent publications, recent events, **Run niche discovery** |
| Videos `/videos` | every video, filtered by channel, production date, status and format (newest 200) |
| Video `/videos/<id>` | status, failure, lease; stage timeline (each attempt with times, error, cost, n8n execution); costs; approvals (void ones struck through); publication; events. **Retry** and **Abandon** for failed, quality-failed and budget-blocked videos |
| Content `/videos/<id>/content` | research sources, script, storyboard scenes, captions, metadata, all files with local preview or Drive link. Read only; generated text is shown as plain text |
| Monitor `/monitor` | running and waiting stages, held leases with expiry, recent failed stages |
| Topics `/topics` | topics per channel with status, selection score and rejection reason |
| Channels `/channels` | every channel with status, last authorization check, niche, allocation, today's videos and spend; **Register channel** opens the n8n onboarding form (n8n Basic Auth) |
| Channel `/channels/<id>` | status, YouTube channel, authorization, niche and link decision, allocation and today's spend, formats, Drive folder, recent videos and events. **Verify** (runs `ops-auth-health` for the channel), **Pause** (active or authorization-failed channels), **Resume** (paused channels; only when the authorization is verified and the niche and link are approved, otherwise the button says why), **Produce now** per format (adds a video to today's plan while today's mix for that format has room; it starts on the next tick) |
| Niches `/niches` | niches by status (filter), overall and five scores, risk flags, evidence and channel counts; **Run niche discovery** (refused while a run is in progress) |
| Niche `/niches/<id>` | status and the latest decision, scores with rationale, content pillars, example topics, evidence links, channels waiting for a link decision; **Approve** / **Reject…** (a reason of 3–500 characters) while the niche is recommended |
| Review `/review` | what waits for the Operator: videos ready for review (each opens its review page), recommended niches and niche-to-channel links, each with **Approve** / **Reject…** |
| Review a video `/review/videos/<id>` | preview with captions, thumbnails, title, description, tags, quality report, cost against the cap, Drive links, and the decision: publish now, publish at a time (in the `timezone` setting), keep private, or reject with a reason; the synthetic-content box is on by default. If the video or metadata changed since the page was opened, the decision is refused and the page reloads |

Every page reads the database on each request; reload to refresh. The n8n execution links open
the n8n editor (`N8N_EDITOR_URL`) and need the n8n login. They appear for stages whose workflow is
listed in the `stage_workflows` setting; execution data in n8n is kept 14 days, while the tables
above keep the history.

Provider keys, OAuth sign-ins and SMTP passwords are entered only in the n8n editor, never in the
web application.

## Troubleshooting

| Symptom | Cause | Fix |
| ------- | ----- | --- |
| Sign-in says "No Operator password is set" | `WEB_OPERATOR_PASSWORD_HASH` empty | `scripts/set-web-password.sh` |
| `docker compose up` fails with "set WEB_… in .env" | `.env` predates the web application | `scripts/init-env.sh`, then steps 2–4 above |
| Pages show "Something went wrong"; logs mention `password authentication failed for user "ytauto_web"` or `role … does not exist` | Role missing (e.g. after restoring a backup into a new volume) or its password changed | `scripts/setup-web-role.sh` |
| A button answers "n8n is not reachable" (503) | n8n stopped or restarting | `docker compose ps n8n`; wait for healthy; nothing was changed |
| A button answers "n8n refused the web application's key" | `web-api-auth` differs from `.env` | `scripts/setup-credentials.sh`, then `docker compose up -d web` |
| A button answers "The n8n workflow for this action is not active" | Its `ui-` workflow is not imported yet | Expected until the milestone that adds it |
| A button answers "The action … is not available yet" (501) | `ui-review-decision` is imported, but that action arrives with a later milestone (retry, abandon, video decisions) | Expected until then |
| **Resume** answers "Its authorization is not verified" | The channel's last authorization check failed or never ran | **Verify** first, then **Resume** |
| Overview says the timezone is not set | `settings.timezone` is null | Set it ([channel-onboarding.md](channel-onboarding.md) "Settings the stack needs before planning") |
| Preview says the local copy is gone | `/work` was cleaned (`work_retention_days`) | Use the Drive link shown next to it |
| Sign-in answers "Too many failed sign-ins" | Throttle | Wait 15 minutes or `docker compose restart web` |

## Checks

`scripts/run-tests.sh` builds the web image's `test` target (lint, typecheck, unit tests) and runs
`tests/web/` against the test stack (web on `http://127.0.0.1:3001`, test password
`WEB_TEST_PASSWORD` in `.env.test`). The test stack also enables a test-only route,
`POST /api/test/echo`, that forwards to the `test-ui-echo` workflow; it answers 404 elsewhere.
