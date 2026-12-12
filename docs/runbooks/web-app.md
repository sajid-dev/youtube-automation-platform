# Web application

The Operator interface at <http://localhost:3000> (Compose service `web`, Next.js). It shows the
production state from PostgreSQL and sends every change to n8n. It never changes the database
itself and holds no provider keys or OAuth tokens (constitution XII; contracts/web-app.md).

> Everything here is tested with mock providers. Stories and the Stories buttons have no end-to-end test yet.

## How it fits together

| Direction | Path | Protection |
| --------- | ---- | ---------- |
| Browser → web | `http://127.0.0.1:3000` only | Only the host names `localhost` and `127.0.0.1` are answered; username and password, sealed session cookie, same-origin check on every POST |
| web → PostgreSQL (read) | `postgres:5432`, role `ytauto_web` | SELECT only; read-only transactions; 5 s statement timeout |
| web → n8n (write) | `http://n8n:5678/webhook/ui/*` on the internal network | Header `X-Ytauto-Key` = `WEB_N8N_API_KEY`, checked by n8n credential `web-api-auth` |
| web → `/work` | read-only mount | files served only if their real path stays inside `/work`; fixed list of file types |

## First setup (new or existing installation)

`scripts/stack.sh setup` runs all of the steps below (and backs up first on an existing
installation). One at a time:

1. Add the web variables to `.env` (keeps every existing value; prints names only):

   ```bash
   scripts/init-env.sh
   ```

   It adds `WEB_DB_USER`, `WEB_DB_PASSWORD`, `WEB_N8N_API_KEY`, `WEB_SESSION_SECRET`,
   `WEB_OPERATOR_USERNAME` (`operator`), `WEB_OPERATOR_PASSWORD_HASH` (empty) and `WEB_HOST_PORT`,
   with generated secrets.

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

4. Build the image and set the Operator username and password (the password is asked twice, not shown; at least 12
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

6. Open <http://localhost:3000>, sign in with the username and password from step 4.

To change the username or password later, run `scripts/set-web-password.sh` again; it recreates the `web`
container so the new hash applies at once.

## Sign-in and sessions

- The Operator signs in with the username and password set by `scripts/set-web-password.sh` (kept in
  `.env`). The Operator is the admin: full access, and the only one who sees **Users**.
- Anyone else who can open the web application can **Sign up** (link under the sign-in form, or
  `/signup`): name, username and a password of at least 12 characters. A new account is a
  **viewer**: it sees every page and all the data, but every button that changes something, starts an
  AI run or costs money is hidden, and the server refuses such requests (`403 forbidden`) anyway.
  At most 10 new accounts an hour (restarting `web` clears the count).
- **Users** `/users` (Operator only): tick the tasks an account may do (Discover niches, Decide
  niches, Channel names, Manage channels, Produce videos, Review videos, Edit settings, Run
  operations; AI marks those that start paid AI runs), then **Save permissions**. **Disable account**
  signs the account out at once and stops it signing in; **Enable account** undoes it. Changes apply
  on the account's next click. Every account sees the same data; permissions decide only what it may
  do. Managing accounts cannot be granted. Changes are logged as `web_user_changed` events.
- The sidebar shows who is signed in and their role: Admin, Viewer (read only), Contributor (n of 8
  tasks) or Operator (all 8).
- Accounts live in the `web_users` table (passwords only as scrypt hashes) and are written through
  the n8n workflow `ui-users`, which keeps no execution data (n8n deletes each run when it ends). A forgotten account password: the
  Operator disables the account and the person signs up again with a new username.
- The session is an encrypted, signed cookie (`HttpOnly`, `SameSite=Strict`) naming the account. It
  ends after 12 hours without activity. **Sign out** ends every session of that account signed in
  before that moment (until the `web` container restarts; cookies always expire after 12 idle hours);
  other accounts stay signed in.
- Five wrong passwords within 15 minutes block sign-in until the oldest attempt is 15 minutes old.
  All connections arrive through Docker's port forward, so the limit is shared by every browser.
  Restarting `web` clears it.
- Failed sign-ins are logged as `login_failed` (never with the password): `docker compose logs web`.

## Who did it

Every change made in the web application records the signed-in account: approvals and rejections,
settings and provider changes, channel actions, operations, account management and profile changes.

- The account comes from the server-side session, never from anything the browser sends. The web
  application passes it to the n8n `ui-` webhooks (header `X-Ytauto-Actor`); the database stores it
  on the events (`events.data.actor`) and approvals (`approvals.decided_by`, `decided_by_name`).
- It is shown as "Name (username)": the **By** column on Events, the video page and Operations
  ("Recent operator actions"), and **Decided by** on approvals and the niche decision. **Events** can
  be filtered by person.
- The Operator shows under its **Profile** display name, else its first and last name, else the
  reviewer name from Settings (`operator_name`), else its username. A name is recorded as it was at
  the time; renaming does not rewrite older entries.
- A dash means the entry did not come from a person in the web application: n8n's own work
  (schedules, pipeline stages, and runs a button started, apart from the entry for the click itself),
  n8n forms such as channel registration, or changes made before this was added.
- After upgrading, run `scripts/stack.sh setup`: it applies the migration and imports the updated
  workflows. Until the workflows are imported, changes are saved without a name.

## Profile

**Profile** `/profile` (every account, viewers included; also by clicking your name in the sidebar):
display name, first and last name, date of birth, phone, street address (two lines), city, state or
region, postal code and country. All are optional except an account's display name. The username is
shown but cannot be changed.

- Each account sees and changes only its own profile; no page shows another person's details.
  They are stored in `web_profiles` and so are part of the database backups.
- The Operator has a profile too (its sign-in stays in `.env`).
- Saving logs `web_profile_changed` with the names of the changed fields, never their values.

## Stories

A **story** is a video's topic, research, script, script check and storyboard. Images, voice and video are
made only from a story you approve.

1. **Stories** page: pick a channel, enter how many Short and long stories (1 to 10 together), **Create stories**.
2. Open a story that is **Waiting for your approval** and read it.
3. **Approve story** (the video is made), **Request changes** (your notes go to the script writer and it comes
   back to you), or **Reject** (no video is made).

If a later stage rewrites the script (for example the voiceover is too long), the story waits for approval
again. Creating needs the **Produce videos** permission; approving, changing and rejecting need **Review
videos** and start paid AI work. The daily plan creates stories by itself only if `daily_plan_enabled` is on
(Settings → Schedule and output).

## Pages

| Page | Shows |
| ---- | ----- |
| Overview `/` | four cards (awaiting review, needing attention, pending niche and link decisions, active channels); today's production (plan, one bar of today's videos by status, the first 8 videos) beside the daily budget (spent, reserved and left against the daily cap, `budget_status()`, as a meter); totals for a period you pick (today, 7 days up to 3 years, or Custom with From/To date and time: spend, reached review, failed, approval rate, published, and per channel the same with the channel's own budget and what is left of it now); recent publications beside the 10 most recent events. No actions: niche discovery runs from the Niches page |
| Stories `/stories`, `/stories/<id>` | stories per channel, filtered by state (waiting, being written, stopped, approved, rejected) and each story's five steps; see **Stories** above |
| Videos `/videos` | every video, searchable and filtered by channel, date, status, format or "stopped only", 50 per numbered page; stopped videos can be selected and retried or abandoned together (up to 50) |
| Video `/videos/<id>` | status, failure, lease; a progress view of every stage with what to fix when one stops; stage timeline (each attempt with times, error, cost, n8n execution); costs; approvals (void ones struck through); publication; events. **Retry** and **Abandon** for failed, quality-failed and budget-blocked videos |
| Content `/videos/<id>/content` | research sources, script, storyboard scenes, captions, metadata, all files with local preview or Drive link. Read only; generated text is shown as plain text |
| Monitor `/monitor` | running and waiting stages, held leases with expiry, recent failed stages |
| Topics `/topics` | topics per channel with status, selection score and rejection reason, 50 per numbered page |
| Channels `/channels` | every channel with status, last authorization check, niche, allocation, today's videos and spend; **Register channel** opens the n8n onboarding form (n8n Basic Auth) |
| Channel `/channels/<id>` | status, YouTube channel, authorization, niche and link decision, allocation and today's spend, formats, Drive folder, recent videos and events. **Verify** (runs `ops-auth-health` for the channel), **Pause** (active or authorization-failed channels), **Resume** (paused channels; only when the authorization is verified and the niche and link are approved, otherwise the button says why), **Produce now** per format (adds a video to today's plan while today's mix for that format has room; like any video it waits for story approval) |
| Niches `/niches` | niches by status (filter), overall and five scores, risk flags, evidence and channel counts, 50 per numbered page; **Run niche discovery** (refused while a run is in progress); **Research niche** for a niche you type (uses the discovery budget; it appears as recommended with AI advice, or the page says why not) |
| Niche `/niches/<id>` | status and the latest decision, scores with rationale, content pillars, example topics, evidence links, channels waiting for a link decision; the AI advice; the niche image (made on approval, **Generate image** if it failed or the niche is older); **Approve** / **Reject…** (a reason of 3–500 characters) while the niche is recommended. For an approved niche the **Channel** section: change the name until the channel workflow exists; **Create workflow** (makes the YouTube credential and adapter workflow in n8n and publishes it; then shown as **Workflow created** with links to both, and the name is locked); **Force change name…** (new name and slug, a new workflow, the old one archived, the YouTube sign-in kept); **Register the channel (n8n form)** once the workflow exists (docs/runbooks/channel-onboarding.md) |
| Review `/review` | what waits for the Operator: stories waiting for approval (each opens the story, where you decide), videos ready for review (each opens its review page), recommended niches and niche-to-channel links, each with **Approve** / **Reject…**; when more wait than are shown, a link to the full list |
| Operations `/operations` | health of the database, n8n, the renderer and the backups; whether production is paused or stopped for low disk space; leases; **Pause/Resume production**, **Run today's plan**, **Check all channels**, **Run housekeeping**, **Back up now**; recent operator actions |
| Trends `/trends` | 7, 30 or 90 days, 1 year or 3 years, or a From/To date and time range (per hour up to 3 days, per day up to 92 days, per week up to a year, per month beyond): spend by provider or channel, videos reaching review and failing per day, spend per channel, approval rate; each chart has a table view and a readout on hover or keyboard focus |
| Model usage `/usage` | every run that used a paid model (niche discovery, channel names, a video's production) over 7 days up to 3 years or a From/To date and time range, 50 runs per numbered page, with calls, input and output tokens, other units and cost, and sums per model; open a run (`/usage/<run>`) for each call's step, model, tokens and cost |
| Profile `/profile` | your own details (see **Profile** above); **Save profile** |
| Events `/events` | the event log with who made each change, searchable and filtered by type, level, person, channel and period (last 7 days up to 3 years, or From/To date and time), 50 per numbered page |
| Settings `/settings` | schedule, cost caps (any amount above 0; empty means 100), thresholds, timezone, operator name, notification address, channel budgets; **Providers** tabs: Language models, Web research, Embeddings, Images, Video, Audio (with each channel's voice ID), Prices, Quotas. Images, Video and Audio show only the provider selected at the top. No field takes a key or token |
| Setup `/setup` | these guides, with what is still missing |
| Review a video `/review/videos/<id>` | preview with captions, thumbnails, title, description, tags, quality report, the content check's result and findings, cost against the cap, Drive links, and the decision: publish now, publish at a time (in the `timezone` setting), keep private, or reject with a reason; the synthetic-content box is on by default. If the video or metadata changed since the page was opened, the decision is refused and the page reloads |

Every page reads the database on each request; reload to refresh. The n8n execution links open
the n8n editor (`N8N_EDITOR_URL`) and need the n8n login. They appear for stages whose workflow is
listed in the `stage_workflows` setting; execution data in n8n is kept 14 days, while the tables
above keep the history.

Provider keys, OAuth sign-ins and SMTP passwords are entered only in the n8n editor, never in the
web application.

## Troubleshooting

| Symptom | Cause | Fix |
| ------- | ----- | --- |
| Sign-in says "No Operator username and password are set" | `WEB_OPERATOR_USERNAME` or `WEB_OPERATOR_PASSWORD_HASH` empty | `scripts/set-web-password.sh` |
| Sign-in says "Wrong username or password" | One of the two is wrong (the page never says which); usernames ignore upper and lower case | Check both; if forgotten, `scripts/set-web-password.sh` sets new ones |
| `docker compose up` fails with "set WEB_… in .env" | `.env` predates the web application | `scripts/init-env.sh`, then steps 2–4 above |
| Pages show "Something went wrong"; logs mention `password authentication failed for user "ytauto_web"` or `role … does not exist` | Role missing (e.g. after restoring a backup into a new volume) or its password changed | `scripts/setup-web-role.sh` |
| A button answers "n8n is not reachable" (503) | n8n stopped or restarting | `docker compose ps n8n`; wait for healthy; nothing was changed |
| A button answers "n8n refused the web application's key" | `web-api-auth` differs from `.env` | `scripts/setup-credentials.sh`, then `docker compose up -d web` |
| A button answers "The n8n workflow for this action is not active" | Its `ui-` workflow is not imported or published | `scripts/import-workflows.sh` |
| **Resume** answers "Its authorization is not verified" | The channel's last authorization check failed or never ran | **Verify** first, then **Resume** |
| Overview says the timezone is not set | `settings.timezone` is null | Set it ([channel-onboarding.md](channel-onboarding.md) "Settings the stack needs before planning") |
| Preview says the local copy is gone | `/work` was cleaned (`work_retention_days`) | Use the Drive link shown next to it |
| Sign-in answers "Too many failed sign-ins" | Throttle | Wait 15 minutes or `docker compose restart web` |
| A button is missing, or answers "Your account has view-only access to this" | The account lacks that task's permission | The Operator ticks it on **Users** |
| Sign-in answers "This account is disabled" | The Operator disabled it | The Operator clicks **Enable account** on **Users** |
| Sign-up or **Save profile** answers "The n8n workflow for this action is not active" | `ui-users` not imported or published | `scripts/import-workflows.sh` |
| New changes show a dash under **By** | The `ui-` workflows predate the upgrade | `scripts/stack.sh setup` (or `scripts/import-workflows.sh`) |
| Every button answers "database did not complete" after an upgrade; n8n shows `function web_actor_set(text) does not exist` | Workflows imported but the migration not applied | `scripts/stack.sh setup` |

## Checks

`scripts/run-tests.sh` builds the web image's `test` target (lint, typecheck, unit tests) and runs
`tests/web/` against the test stack (web on `http://127.0.0.1:3001`, test password
`WEB_TEST_PASSWORD` in `.env.test`). The test stack also enables a test-only route,
`POST /api/test/echo`, that forwards to the `test-ui-echo` workflow; it answers 404 elsewhere.

## Layout and themes

The sidebar groups the pages (Production, Content, Insights, System, Account). The theme button cycles
system, light and dark; the choice is kept in this browser only. Overview, Monitor and Operations
refresh every 20 seconds while the tab is visible; **Pause** stops that. Animations follow the
system's reduced-motion setting.

## Strikes and violations

YouTube does not list strikes through its API, so they are reported by hand (spec 029).

1. Open the video's page (**Videos**, then the video). The **Violations** section appears on uploaded videos.
2. Choose the type, paste YouTube's notice, add a comment if you like, and choose **Report and analyze**. This needs
   the "Review videos" permission.
3. The report shows the likely reasons, the policy pages found, corrections and proposed lessons. The reasons are an
   AI's estimate; YouTube explains no more than its notice.
4. **Lessons change nothing until approved.** Edit the text if needed, choose this channel or all channels, and
   **Approve**. Approved lessons guide new topics, scripts, storyboards, thumbnails, metadata and the content check;
   videos that already passed are not checked again. **Turn off** removes a lesson from later videos.

A failed analysis shows its error code; choose **Retry**. A retry also appears when an analysis has been running for
over 15 minutes. `budget_exceeded_run` means the analysis would cost more than the `violation_cap_usd` setting
($2); `budget_exceeded_video` means the video's own cost cap is reached: raise it under Settings, then retry.
