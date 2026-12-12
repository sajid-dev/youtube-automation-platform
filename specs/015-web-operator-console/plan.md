# Implementation Plan: Web operator console

**Feature ID**: 015 · **Original IDs**: F17, US8 · **Status**: 17 of 24 tasks checked, 7 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 14. Web application (Next.js)

Architecture update 2026-12-02 (spec F17, US8). Contracts: [contracts/web-app.md](contracts/web-app.md)
(pages and server API) and [contracts/review-webhooks.md](../012-human-approval-and-stories/contracts/review-webhooks.md) (the n8n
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
