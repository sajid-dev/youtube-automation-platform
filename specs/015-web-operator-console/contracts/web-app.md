# Web Application Contract (Next.js, `web` service)

Spec F17 / US8; plan section 14. Served on `http://127.0.0.1:3000` (test stack `3001`). All
pages and `/api/*` routes require the Operator session except `/login`, `/api/login`, and
`/api/health`. State-changing routes are `POST` only, require `Origin` equal to the app's own
origin, and forward to the n8n webhooks in [review-webhooks.md](../../012-human-approval-and-stories/contracts/review-webhooks.md).

## Environment (server only; none is exposed to the browser)

| Variable | Use |
| -------- | --- |
| `DATABASE_URL` | `postgres://ytauto_web:<WEB_DB_PASSWORD>@postgres:5432/ytauto` (read-only role) |
| `N8N_INTERNAL_URL` | `http://n8n:5678` |
| `WEB_N8N_API_KEY` | value of header `X-Ytauto-Key` |
| `N8N_EDITOR_URL` | browser address of the n8n editor for execution links, e.g. `http://localhost:5678` |
| `WEB_SESSION_SECRET` | seals the session cookie (≥ 32 bytes) |
| `WEB_OPERATOR_USERNAME` | the single Operator's sign-in name (not secret; compared case-insensitively), written by `scripts/set-web-password.sh`; empty = sign-in refused |
| `WEB_OPERATOR_PASSWORD_HASH` | scrypt hash of the Operator password (`scrypt:17:8:1:<salt>:<hash>`, written by `scripts/set-web-password.sh`); empty = sign-in refused with `503 operator_password_not_set` |
| `WEB_ENABLE_TEST_ROUTES` | `1` only in the test stack: enables `POST /api/test/echo` (below); absent or `0` everywhere else |
| `WORK_ROOT` | `/work` (read-only mount) |
| `DOCS_DIR` | `/docs/runbooks` (read-only mount of `./docs/runbooks`; the Setup page, FR-1717) |
| `RENDERER_HEALTH_URL` | `http://renderer:8080/health` (health probe only, constitution XII) |
| `NEXT_TELEMETRY_DISABLED` | `1` |

No variable starts with `NEXT_PUBLIC_`.

## Pages

| Path | Shows | Actions (route) |
| ---- | ----- | --------------- |
| `/login` | username and password fields (show/hide password); link to `/signup` | `POST /api/login` |
| `/signup` | name, username, password and its repetition; says new accounts are view only (FR-1719) | `POST /api/signup` |
| `/users` | Operator only (anyone else: 404): what each of the 8 task permissions allows (AI ones marked); every account with name, username, status, sign-up time, a checkbox per permission, "Select all", "View only", Disable / Enable (FR-1719) | `POST /api/users` |
| `/profile` | every signed-in account: its own details, username read only (FR-1721) | `POST /api/profile` |
| `/` | cards for awaiting review, needs attention, pending decisions (niches and channel links) and active channels; today's plan with today's videos as one bar by status and the first 8 videos; spend, reserved and left against the daily cap as a meter (`budget_status`); recent publications; the 10 most recent events (the system channel is not named); totals for a period (`?days=` 1, 7, 30, 90, 365 or 1095, default 30; or `?from=&to=`, see Periods): spend, reached review, failed, approval rate, published, and one table per channel (every channel but the system one) with status, spend, reached review, failed and approval rate for the period, and the channel's own budget with its period and what is left of it now (`budget_status`) | — (niche discovery runs from `/niches`) |
| `/channels` | channels with status, last auth check, allocation (weight and channel budget with its period), today's videos, today's spend | link "Register channel" → n8n onboarding form |
| `/channels/[id]` | channel detail, niche, Drive folder, recent videos; channel budget with its period and the amounts spent and left in the current period | verify, pause, resume, produce now (format) |
| `/niches`, `/niches/[id]` | recommended / approved / rejected niches with five scores, rationale, pillars, example topics, evidence links, risk flags, suggested and chosen channel names (FR-209); pending channel links | approve (choosing the channel name: a suggestion or a typed one) / reject niche or link; change the channel name of an approved niche until its channel workflow exists (`set_channel_name`); "Suggest more names" for a recommended niche or an approved one without a channel (`suggest_channel_names`; the page re-reads itself every 3 s while the request runs and shows its result or failure); "Create workflow" for an approved niche with a chosen name (`create_channel_workflow`, FR-210), after which the button shows "Workflow created" disabled with the workflow ID, an n8n link and the YouTube credential to sign in, and the name shows as locked; "Force change name…" once the workflow or channel exists (`force_channel_name`, after a confirmation that says a new workflow is made and the old one archived); "Register the channel (n8n form)" only once the workflow exists, opening the onboarding form in a new tab with that niche, name, slug and workflow ID filled in (disabled before, with the reason) |
| `/topics` | topics per channel with status, similarity, rejection reasons; numbered pages | — |
| `/stories` | stories per channel (`?channel=`), filtered by state (`?state=`): waiting for approval, being written, stopped, approved, rejected, with format, step and spend (FR-1723); refreshes every 10 s while one is written | create 1–10 stories (Shorts and long-form) for an active channel |
| `/stories/[id]` | one story: topic, research sources and notes, script, script check (scores and issues), storyboard scenes, and the state of those five steps | approve, request changes (notes) or reject (reason) while it waits; retry or abandon when stopped |
| `/videos` | all videos, filter by channel, date, status, format; numbered pages; a moving video shows a bar of production steps done | — |
| `/videos/[id]` | status, pipeline progress (every stage with its state, scene pictures and clips made so far, what to do about a stop caused by a setting; refreshes every 10 s while the video moves), stage timeline (each `stage_runs` attempt: status, times, error, cost, n8n execution link), events, cost entries, approvals, publication | retry, abandon (when failed / quality_failed / budget_blocked) |
| `/videos/[id]/content` | research sources, script, storyboard scenes, captions, metadata (read only) | — |
| `/review` | stories waiting for approval (links to `/stories/[id]`), videos `ready_for_review` (the 100 waiting longest) and recommended niches (the 50 best scored), each with how many wait in all and a link to the full list when more wait; pending links | approve a niche choosing its channel name, decide links |
| `/review/videos/[id]` | preview player with captions track, thumbnail, title, description, tags, duration, quality report, cost report vs cap, Drive links, synthetic-content toggle (default on) | decision form (carries shown hashes) |
| `/operations` | service health (database, n8n, renderer, backups), production paused or disk low, held leases, last operator actions | pause / resume production, run today's plan, run housekeeping, check all channels, request a backup |
| `/usage` | model usage for 7, 30 or 90 days, 1 year or 3 years (`?days=` 7, 30, 90, 365, 1095, default 7; or `?from=&to=`, see Periods), filtered by kind of run (`?kind=`): totals (calls, input and output tokens, other units, cost), runs newest first, 50 per numbered page (`?page=`), with their models, calls, tokens and cost, and sums per model (`model_usage` view, FR-1412) | — |
| `/usage/[run]` | one run (run key, `video-<id>` or `day-<date>`; anything else 404): its calls in order with time, step, capability and route, provider and model, attempt, status, input and output tokens (estimates marked), other units, estimated and actual cost; sums per model; the run's events | — |
| `/trends` | for 7, 30 or 90 days, 1 year or 3 years (`?days=` 7, 30, 90, 365, 1095, default 30; or `?from=&to=`, see Periods): spend by provider and by channel, videos to review and failed (per hour up to 3 days, per day up to 92 days, per week up to 367 days, Monday first, per month beyond; the first bucket counts from the range start), per-channel spend, output and approval rate | — |
| `/events` | event log filtered by type, level, channel, text and period (`?days=` 7, 30, 90, 365 or 1095, or `?from=&to=`, which wins; none for any time), 50 per numbered page | — |
| `/settings` | tabs (`?section=`) in two groups. Operation: general, schedule, budget, content, topics, retries, housekeeping; channel budgets (amount and period day, month or year per channel, with the daily cap and the sum allocated as an average per day). Providers: one tab per capability (`providers` language models, `providers-web-research`, `providers-embedding`, `providers-images`, `providers-video`, `providers-audio`; the audio tab also sets each channel's voice ID), each with its configurations by route (active first, the mock provider folded away) and a form to add one; prices, quotas (with `confirmed`) | save one value or row |
| `/settings/providers` | redirects to `/settings?section=providers` | — |
| `/setup` | the nine runbooks of `docs/runbooks` as numbered tabs (`?doc=<runbook>`, default `installation`), rendered unchanged (HTML in them shown as text; links to another runbook open its tab); per tab the live checks the stack can see, each linking to the page that does the step (FR-1717) | — |

## API routes (route handlers)

| Method and path | Body | Forwards to | Success |
| --------------- | ---- | ----------- | ------- |
| `GET /api/health` | — | — | `200 {"ok": true}` (no data, no auth) |
| `POST /api/login` | `{username, password}` | — | `204` + session cookie; `401 invalid_credentials` ("Wrong username or password.", never which one); `429` after 5 failures in 15 min; `503` while no username or password is set |
| `POST /api/logout` | — | — | `204`, cookie cleared, this account's sessions revoked |
| `POST /api/signup` | `{username, display_name, password}` (username 3-32 of `a-z 0-9 . _ -`, case ignored; password 12-1024 characters) | `ui-users` (`{kind: "sign_up", username, display_name, password_hash}`: the password is hashed here with scrypt and never sent) | `201 {ok, user_id, username, display_name, permissions: []}` + session cookie for the new viewer; `409 username_taken` (also for the Operator's username); `429 too_many_signups` after 10 new accounts in an hour (in memory); no session needed |
| `POST /api/users` | `{user_id, permissions?, status?}` (`permissions`: a list of the 8 task names; `status`: `active` or `disabled`; at least one) | `ui-users` (`{kind: "update", ...}`) | as n8n; `403 forbidden` for anyone but the Operator |
| `POST /api/decisions` | decision body of `/webhook/ui/decision` | `ui-review-decision` | n8n status and `{ok, code, message, ...}` |
| `POST /api/actions` | action body of `/webhook/ui/action` | `ui-review-decision` | as n8n |
| `POST /api/settings` | settings body of `/webhook/ui/settings` | `ui-settings` | as n8n |
| `POST /api/stories` | stories body of `/webhook/ui/stories` | `ui-stories` | as n8n |
| `POST /api/operations` | operations body of `/webhook/ui/operations` | `ui-operations` | as n8n |
| `GET /api/assets/{asset_id}/file` | — | — (reads `/work`) | file stream with `Range` (`206`, `416` for an unsatisfiable range); `404 file_missing` when the local copy is gone (page falls back to Drive link); `403 path_not_allowed` outside `/work`; `415 type_not_allowed` |
| `POST /api/test/echo` | any JSON object | `test-ui-echo` (`/webhook/ui/echo`, test stack only) | `200 {ok, echo, key_header_present}`; `404` unless `WEB_ENABLE_TEST_ROUTES=1` |

Rules for every route:

- Actor (FR-1720): every write sends n8n the header `X-Ytauto-Actor`, base64 of
  `{"kind": "operator" | "user", "username", "display_name", "user_id"}` built from the session.
  Request bodies have no actor field (unknown fields are refused). Sign-up sends none.
- `POST /api/profile` (FR-1721): any active account; body of optional text fields (`display_name`,
  `first_name`, `last_name`, `date_of_birth`, `phone`, `address_line1`, `address_line2`, `city`,
  `region`, `postal_code`, `country`); the account is taken from the session.

- Accounts and permissions (FR-1719): the session cookie names the account (`operator` or
  `user:<id>`); a session of a disabled or deleted account counts as none (pages redirect to
  `/login`, APIs answer `401`, the cookie is cleared). Each write route needs a task permission and
  refuses an account without it with `403 {"ok": false, "code": "forbidden"}` before validating the
  body (when the account holds none of the route's permissions) or after (the body's own permission),
  never calling n8n: `/api/actions` `run_niche_discovery` → `discover_niches`; `set_channel_name`,
  `suggest_channel_names`, `force_channel_name` → `channel_names`; `create_channel_workflow`,
  `verify_channel`, `pause_channel`, `resume_channel` → `manage_channels`; `produce_now`,
  `retry_video`, `abandon_video` → `produce_videos`. `/api/decisions` video → `review_videos`,
  niche or channel link → `decide_niches`. `/api/settings` → `edit_settings`. `/api/operations` →
  `run_operations`. `/api/users` and `/api/test/echo` → the Operator only. The Operator holds every
  permission. Pages hide or disable the controls an account may not use (settings show read only).
  Every account reads every page and the same data.
- A `Host` other than `localhost`, `127.0.0.1` or `[::1]` → `403 forbidden_host`, before anything else.
- No session → `401 {"ok": false, "code": "unauthenticated"}`; foreign or missing `Origin` on POST
  → `403 {"ok": false, "code": "forbidden_origin"}`; body fails `zod` validation → `400
  invalid_input` without calling n8n.
- n8n unreachable or timeout (15 s) → `503 {"ok": false, "retryable": true, "code":
  "orchestrator_unavailable"}`; nothing is retried automatically. n8n refuses the key (401/403) →
  `500 orchestrator_auth_failed`. No workflow registered for the webhook (n8n 404) → `503
  workflow_not_active`. A crashed workflow or a non-JSON answer → `502 orchestrator_error`. Any
  other n8n answer that is a JSON object is passed on with its status.
- Sign-in: 5 failed attempts in 15 minutes → `429 too_many_attempts` with `Retry-After`; the
  counter is in memory and shared by all clients (every connection arrives through Docker's port
  forward). A disabled account's correct password → `403 account_disabled`. `POST /api/logout` also
  revokes every session of the same account issued before it (in memory; until the container
  restarts); other accounts stay signed in.
- Responses never include n8n response headers, stack traces, SQL, or environment values.
- Asset route: the asset must exist in `assets`; path = `video_work_dir(video_id)/relative_path`,
  resolved with symlinks and required to stay under `WORK_ROOT`; allowed MIME types: `video/mp4`,
  `audio/mpeg`, `image/png`, `image/jpeg`, `image/webp`, `text/markdown`, `text/vtt`,
  `application/x-subrip`, `application/json`; `Content-Disposition: inline`; `Cache-Control:
  private, no-store`.

## Security headers (all responses)

`Content-Security-Policy: default-src 'self'; script-src 'self' 'nonce-<per request>'
'strict-dynamic'; style-src 'self'; img-src 'self' data:; media-src 'self'; font-src 'self';
connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`
(set by `src/proxy.ts`: Next.js bootstraps pages with inline scripts, which the nonce admits; every
page is therefore rendered per request) · `X-Content-Type-Options: nosniff` ·
`Referrer-Policy: no-referrer` · session cookie `HttpOnly; SameSite=Strict; Path=/`.

## Admin layout (2026-12-06)

Sidebar navigation on wide screens (top bar on narrow ones); light and dark themes following the
system setting, with a toggle kept in the browser's local storage; live pages (`/`, `/monitor`,
`/operations`) refresh every 20 seconds while visible, with a pause control. The `/videos`,
`/topics` and `/events` lists take `q` (text search) and `page` (50 rows per page). On `/videos`,
stopped videos can be selected for bulk retry or abandon.

**Pages.** `/videos`, `/topics`, `/niches`, `/events` and the runs of `/usage` show 50 rows a page
with numbered pages (first, previous, two either side of the current page, next, last) and "rows
X–Y of N"; `page` is 1 to 100,000 and every other parameter is kept. Nothing is drawn when one page
holds everything.

**Periods.** `/`, `/trends`, `/usage` and `/events` take either `days` (a preset: the whole budget
days from N - 1 days ago to the end of today) or `from` and `to` (a date and time range,
`YYYY-MM-DDTHH:MM`, a date alone meaning 00:00 for `from` and 23:59 for `to`, both read in the
production timezone, `to` included to the minute, at most three years: 1,097 days). When both are
given, `from` and `to` win. A range that cannot be used (an end missing, start after end, too long)
is refused with the reason, and the page shows its default period (`/events`: any time). Costs
count by when they were reserved (`cost_entries.created_at`), events, decisions and publications by
when they happened. The range picker (`/`, `/trends`, `/usage`) has the presets and **Custom** as tabs; Custom
opens From and To, filled with the period shown, and Apply. On `/events` the Period dropdown has Any time,
the presets and *Custom range…*, which shows From and To.

**Links to n8n.** Every link or button that leaves for n8n (the channel registration form on `/channels`
and `/niches/[id]`, execution links on `/monitor` and `/videos/[id]`, the n8n check on `/setup`) opens in a
new tab (`target="_blank"`, `rel="noreferrer noopener"`), marked ↗, so the web app stays open.

**Filter forms.** Filter submits the fields as query parameters; Clear goes to the bare page and every
field is drawn empty again (the form is drawn afresh for each query string).
