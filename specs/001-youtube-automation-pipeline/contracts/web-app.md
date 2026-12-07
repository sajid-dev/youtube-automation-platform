# Web Application Contract (Next.js, `web` service)

Spec F17 / US8; plan section 14. Served on `http://127.0.0.1:3000` (test stack `3001`). All
pages and `/api/*` routes require the Operator session except `/login`, `/api/login`, and
`/api/health`. State-changing routes are `POST` only, require `Origin` equal to the app's own
origin, and forward to the n8n webhooks in [review-webhooks.md](review-webhooks.md).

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
| `/login` | username and password fields (show/hide password) | `POST /api/login` |
| `/` | today's plan, videos by status, spend vs caps (`budget_status`), awaiting review, needs attention, recent publications, recent events | run niche discovery |
| `/channels` | channels with status, last auth check, allocation, today's videos, spend | link "Register channel" → n8n onboarding form |
| `/channels/[id]` | channel detail, niche, Drive folder, recent videos | verify, pause, resume, produce now (format) |
| `/niches`, `/niches/[id]` | recommended / approved / rejected niches with five scores, rationale, pillars, example topics, evidence links, risk flags, suggested and chosen channel names (FR-209); pending channel links | approve (choosing the channel name: a suggestion or a typed one) / reject niche or link; change the channel name of an approved niche without a channel (`set_channel_name`); "Suggest more names" for a recommended niche or an approved one without a channel (`suggest_channel_names`; the page re-reads itself every 3 s while the request runs and shows its result or failure); "Register the channel (n8n form)" for an approved niche with a chosen name opens the onboarding form with that niche, name and slug filled in |
| `/topics` | topics per channel with status, similarity, rejection reasons | — |
| `/videos` | all videos, filter by channel, date, status, format | — |
| `/videos/[id]` | status, stage timeline (each `stage_runs` attempt: status, times, error, cost, n8n execution link), events, cost entries, approvals, publication | retry, abandon (when failed / quality_failed / budget_blocked) |
| `/videos/[id]/content` | research sources, script, storyboard scenes, captions, metadata (read only) | — |
| `/review` | videos `ready_for_review`, pending niches and links | approve a niche choosing its channel name, decide links |
| `/review/videos/[id]` | preview player with captions track, thumbnail, title, description, tags, duration, quality report, cost report vs cap, Drive links, synthetic-content toggle (default on) | decision form (carries shown hashes) |
| `/operations` | service health (database, n8n, renderer, backups), production paused or disk low, held leases, last operator actions | pause / resume production, run today's plan, run housekeeping, check all channels, request a backup |
| `/trends` | for 7, 30 or 90 days: spend per day by provider and by channel, videos to review and failed per day, per-channel spend, output and approval rate | — |
| `/events` | event log filtered by type, level, channel and text, 50 per page | — |
| `/settings` | tabs (`?section=`) in two groups. Operation: general, schedule, budget, content, topics, retries, housekeeping; channel budgets (with the daily cap and the sum allocated). Providers: one tab per capability (`providers` language models, `providers-web-research`, `providers-embedding`, `providers-media` images and video clips, `providers-voice`), each with its configurations by route (active first, the mock provider folded away) and a form to add one; prices, quotas (with `confirmed`) | save one value or row |
| `/settings/providers` | redirects to `/settings?section=providers` | — |
| `/setup` | the nine runbooks of `docs/runbooks` as numbered tabs (`?doc=<runbook>`, default `installation`), rendered unchanged (HTML in them shown as text; links to another runbook open its tab); per tab the live checks the stack can see, each linking to the page that does the step (FR-1717) | — |

## API routes (route handlers)

| Method and path | Body | Forwards to | Success |
| --------------- | ---- | ----------- | ------- |
| `GET /api/health` | — | — | `200 {"ok": true}` (no data, no auth) |
| `POST /api/login` | `{username, password}` | — | `204` + session cookie; `401 invalid_credentials` ("Wrong username or password.", never which one); `429` after 5 failures in 15 min; `503` while no username or password is set |
| `POST /api/logout` | — | — | `204`, cookie cleared |
| `POST /api/decisions` | decision body of `/webhook/ui/decision` | `ui-review-decision` | n8n status and `{ok, code, message, ...}` |
| `POST /api/actions` | action body of `/webhook/ui/action` | `ui-review-decision` | as n8n |
| `POST /api/settings` | settings body of `/webhook/ui/settings` | `ui-settings` | as n8n |
| `POST /api/operations` | operations body of `/webhook/ui/operations` | `ui-operations` | as n8n |
| `GET /api/assets/{asset_id}/file` | — | — (reads `/work`) | file stream with `Range` (`206`, `416` for an unsatisfiable range); `404 file_missing` when the local copy is gone (page falls back to Drive link); `403 path_not_allowed` outside `/work`; `415 type_not_allowed` |
| `POST /api/test/echo` | any JSON object | `test-ui-echo` (`/webhook/ui/echo`, test stack only) | `200 {ok, echo, key_header_present}`; `404` unless `WEB_ENABLE_TEST_ROUTES=1` |

Rules for every route:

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
  forward). `POST /api/logout` also revokes every session issued before it (in memory; until the
  container restarts).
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
