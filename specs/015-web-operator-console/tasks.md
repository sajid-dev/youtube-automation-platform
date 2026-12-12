# Tasks: Web operator console

**Feature ID**: 015 · **Original IDs**: F17, US8 · **Status**: 17 of 24 tasks checked, 7 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 2W: Web application — W1 foundation, W2 integration, W3 pages without new back end (architecture update 2026-12-02)

### W1: Next.js foundation

- [X] T111 Amend the constitution for the web application with `/speckit-constitution` in .specify/memory/constitution.md
  - Depends: none (decision approved in PROJECT_REQUIREMENTS.md "Next.js Web Application")
  - Files: `.specify/memory/constitution.md`, plan.md "Constitution Check"
  - Do: MINOR bump (1.0.0 → 1.1.0): principle X lists the `web` service and allows its port bound to `127.0.0.1` besides n8n's; Scope records the approved web application (overview, review, channel and provider management, history) while keeping admin dashboards beyond it, RBAC, and extra services out of scope; add the rule that the web application reads through a read-only role and changes data only through n8n `ui-` webhooks; no NON-NEGOTIABLE principle weakened.
  - Verify: `/speckit-analyze` reports no constitution conflict for plan section 14; plan.md rows X and Scope set to Pass.
  - Done: web tasks unblocked.
  - Implemented (2026-12-02): constitution amended to v1.1.0 (principle X, Scope, new principle XII; III and V made stricter); plan.md Constitution Check re-run against v1.1.0 with rows X, Scope, and XII at Pass. A full `/speckit-analyze` run has not been made since the amendment.
- [X] T112 [P] Scaffold the Next.js + TypeScript application and its container image in web/package.json, web/tsconfig.json, web/next.config.ts, web/Dockerfile, web/.dockerignore, web/src/app/layout.tsx (minimal root layout; navigation is T127), web/src/app/api/health/route.ts
  - Depends: T111
  - Files: as named, `web/package-lock.json`, `web/eslint.config.mjs`, `web/vitest.config.ts`
  - Do: exact pinned versions (Next.js current major, React, TypeScript strict, `zod`, `pg`, `iron-session`, `server-only`; Vitest, ESLint) with a committed lockfile; `output: "standalone"`, `poweredByHeader: false`, security headers from [contracts/web-app.md](contracts/web-app.md); multi-stage Dockerfile on a pinned Node LTS Alpine tag (`deps` → `test` target running lint, typecheck, unit tests → `build` → runtime as a non-root user); `NEXT_TELEMETRY_DISABLED=1`; `/api/health` returns `{"ok": true}` without auth or data; `.gitignore` covers `web/node_modules/` and `web/.next/`.
  - Verify: `docker build --target test web` passes; runtime image runs as non-root; `/api/health` answers 200.
  - Done: an empty, buildable web application.
  - Implemented (2026-12-03): next 16.5.0, react 19.3.1, TypeScript 6.0.3 (strict), zod 4.6.7, pg 8.23.1, iron-session 9.1.1, Vitest 5.1.2, ESLint 9.39.5; base image `node:24.23.0-alpine3.24`; runtime runs as uid 1000 (`node`). Deviations: Vitest config is `web/vitest.config.mts`; the Content-Security-Policy is set per request with a script nonce in `web/src/proxy.ts` instead of `next.config.ts`, because App Router pages carry inline bootstrap scripts that a static `script-src 'self'` would block (checked in a browser: hydration works, no CSP violations). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T113 [P] Create the read-only database role `ytauto_web` in db/init/02-create-web-role.sh and scripts/setup-web-role.sh with tests in tests/db/test_web_role.py
  - Depends: T111
  - Files: as named, `docker-compose.yml` (pass `WEB_DB_USER` / `WEB_DB_PASSWORD` to `postgres`), `.env.example`
  - Do: per data-model.md "Database roles and access": LOGIN role with `WEB_DB_PASSWORD`; `CONNECT` on `ytauto` only (none on `n8n`); `USAGE` on schema `public`; `SELECT` on all tables; `ALTER DEFAULT PRIVILEGES FOR ROLE ytauto GRANT SELECT ON TABLES`; idempotent; `scripts/setup-web-role.sh` applies the same SQL to an existing volume through `docker compose exec postgres` (needed for current installations and after a restore).
  - Verify: as `ytauto_web`, SELECT works on every table; INSERT, UPDATE, DELETE, TRUNCATE, and CREATE are refused; `budget_reserve()` fails; connecting to `n8n` fails; no application function is `SECURITY DEFINER`; a table created by a later migration is readable; running the script twice changes nothing.
  - Done: the web application cannot write production state (FR-1703).
  - Implemented (2026-12-03): the role also has `default_transaction_read_only = on` and NOSUPERUSER / NOCREATEDB / NOCREATEROLE / NOREPLICATION / NOBYPASSRLS; `scripts/setup-web-role.sh` passes the password on stdin, never on a command line. `tests/db/test_web_role.py` covers every Verify item. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T114 [P] Add the `web_base_url` setting in db/migrations/20261202000010_web_settings.sql with tests in tests/db/test_constraints.py
  - Depends: T111
  - Files: as named
  - Do: per data-model.md `settings.web_base_url`: seed `"http://localhost:3000"` (`ON CONFLICT DO NOTHING`); `CREATE OR REPLACE FUNCTION settings_value_valid` adding the branch (string, `^https?://[^/\s]+(:[0-9]+)?$`); `migrate:down` restores the previous function and removes the row.
  - Verify: valid and invalid values; migration up/down/up on the test stack.
  - Done: notifications can link to the web review page (T086, T100).
  - Implemented (2026-12-03): the up/down/up check is the existing `tests/db/test_migrations.py::test_all_migrations_up_down_up_on_empty_database`; the down section restores the previous `settings_value_valid` byte for byte. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T115 Add web secrets and the n8n Header Auth credential in .env.example, scripts/init-env.sh, scripts/setup-credentials.sh, scripts/set-web-password.sh with tests in tests/lint/test_env_example.py
  - Depends: T112, T113
  - Files: as named, `docs/workflow-conventions.md` (credential table)
  - Do: `init-env.sh` generates `WEB_DB_PASSWORD`, `WEB_N8N_API_KEY` (32 random bytes, hex), `WEB_SESSION_SECRET` (≥ 32 bytes) for new and existing `.env` files without overwriting set values; `.env.example` lists them plus `WEB_DB_USER`, `WEB_OPERATOR_PASSWORD_HASH`, `N8N_EDITOR_URL` with placeholders; `setup-credentials.sh` writes Header Auth credential `web-api-auth` (`WebApiAuthCred01`, header `X-Ytauto-Key`) from `.env` on every run (like `ytauto-db`); `set-web-password.sh` reads the password twice without echo, hashes it with scrypt inside the web image, and writes only the hash to `.env`.
  - Verify: env example test covers the new variables; credential exists after setup and its value is never printed; `.env` contains no plain password; gitleaks passes.
  - Done: every web secret lives only in `.env` and the n8n credential store (constitution III).
  - Implemented (2026-12-03): scrypt (Node `crypto`, N=2^17, r=8, p=1) instead of argon2, so no native module; the hash format has no `$` so Compose does not interpolate it. Deviations: the env tests are in `tests/lint/test_compose_config.py` (no separate `test_env_example.py`); `N8N_EDITOR_URL` is derived in Compose from `N8N_HOST_PORT` instead of being listed in `.env.example`; `init-env.sh` adds missing keys to an existing `.env` and prints names only. gitleaks passes (run-tests step 2). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T116 Add the `web` service to Compose and the test stack with smoke tests in docker-compose.yml, docker-compose.test.yml, tests/smoke/test_stack_health.py, tests/lint/test_compose.py, scripts/run-tests.sh
  - Depends: T112, T113, T115
  - Files: as named
  - Do: per plan section 12 `web` row: build `./web`, `127.0.0.1:3000:3000`, networks `backend` + `egress`, `work:/work:ro`, environment from [contracts/web-app.md](contracts/web-app.md) (`DATABASE_URL` with `ytauto_web`, `N8N_INTERNAL_URL=http://n8n:5678`, secrets from `.env`), health check on `/api/health`, `restart: unless-stopped`, shared logging anchor, 512 MB limit, `depends_on` postgres healthy, migrate completed, n8n healthy; test override publishes `127.0.0.1:3001` and sets `N8N_EDITOR_URL`; `run-tests.sh` runs `docker build --target test web` and creates the web role in the test stack.
  - Verify: smoke test asserts the only published ports are n8n and web, both on `127.0.0.1`; `web` healthy; restart policy, log rotation, memory limit present; `/work` is read-only in `web`.
  - Done: the web application runs with the stack.
  - Implemented (2026-12-03): the test override also sets `TZ=UTC` and `WEB_ENABLE_TEST_ROUTES=1` (enables `/api/test/echo`, 404 otherwise); smoke tests also assert that `web` holds neither the database owner password nor the n8n encryption key. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T127 [US8] Build the base layout and navigation in web/src/app/layout.tsx, web/src/components/nav.tsx, web/src/app/error.tsx, web/src/app/not-found.tsx, web/src/app/globals.css
  - Depends: T112
  - Files: as named
  - Do: shell used by every page: navigation to Overview, Review, Channels, Niches, Topics, Videos, Monitor, Settings (items for pages not built yet are hidden behind one list in `nav.tsx`, not linked to 404s); a "Sign out" control wired in T117; error and not-found pages that show no stack traces or SQL; plain CSS bundled with the app, no external fonts, scripts, or CDNs (CSP `default-src 'self'`); keyboard-usable navigation with visible focus and landmark roles.
  - Verify: Vitest render test of the navigation; the built page loads with no CSP violations in the response headers check; a thrown error in a page shows the generic error page only.
  - Done: every later page plugs into one layout.
  - Implemented (2026-12-03): the nav list in `nav.tsx` marks Review, Channels, Niches, and Settings as not built yet, so they are hidden. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

## Phase 2W: Web application — W1 foundation, W2 integration, W3 pages without new back end (architecture update 2026-12-02)

### W2: Application integration

- [X] T117 [US8] Implement Operator sign-in, sessions, and request protection in web/src/server/auth.ts, web/src/proxy.ts, web/src/app/login/page.tsx, web/src/app/api/login/route.ts, web/src/app/api/logout/route.ts with tests in web/tests/auth.test.ts and tests/web/test_auth.py
  - Depends: T116, T127
  - Files: as named
  - Do: per plan section 14 "Authentication and authorization": scrypt check against `WEB_OPERATOR_PASSWORD_HASH`; sealed HttpOnly `SameSite=Strict` cookie, 12-hour sliding lifetime; proxy redirects pages and answers `401` for `/api/*` without a session (except `/login`, `/api/login`, `/api/health`); `Origin` check on every POST; 5 failed sign-ins per 15 minutes per client → `429`; failures logged without the password (FR-1701, FR-1710).
  - Verify: unauthenticated page → redirect, unauthenticated API → 401, wrong password → 401, sixth failure → 429, foreign `Origin` → 403, cookie flags present, logout clears the session, no GET route changes state (AC-1701).
  - Done: nothing is reachable without signing in.
  - Implemented (2026-12-03): the sign-in throttle is global, not per client (every request reaches the container through Docker's port forward, so all clients share one address), and in memory; sign-out revokes every session issued before it (in memory, so a restart ends that revocation, while the 12-hour lifetime still applies); a POST without an `Origin` header is refused too (403). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T118 [US8] Build the server-side data layer and the n8n client with the decision, action, and settings routes in web/src/server/db.ts, web/src/server/n8n.ts, web/src/app/api/decisions/route.ts, web/src/app/api/actions/route.ts, web/src/app/api/settings/route.ts
  - Depends: T117
  - Files: as named, `workflows/test/test-ui-echo.json` (test stack only: Header Auth webhook that echoes the body), `tests/web/test_api.py`
  - Do: every module imports `server-only`; pool as `ytauto_web` with read-only transactions and a 5-second statement timeout; n8n client posts JSON to `N8N_INTERNAL_URL/webhook/ui/<name>` with `X-Ytauto-Key`, 15-second timeout, and maps results to `{ok, code, message}` per [contracts/web-app.md](contracts/web-app.md) (n8n down → `503 orchestrator_unavailable`; n8n 403 → `500 orchestrator_auth_failed`); `zod` schemas mirror [contracts/review-webhooks.md](../012-human-approval-and-stories/contracts/review-webhooks.md) and reject bad bodies before any call (FR-1703, FR-1706).
  - Verify: unit tests for schemas and error mapping; against the test stack: request reaches `test-ui-echo` with the header; wrong key → mapped error; n8n stopped → 503; none of the `.env` secret values occurs in `web/.next/static` or any HTML response (AC-1703).
  - Done: one tested write path and one database access path (read models are T128).
  - Implemented (2026-12-03): extra error mappings beyond the contract: n8n 404 → `503 workflow_not_active`, 5xx or a non-JSON body → `502 orchestrator_error` (contracts/web-app.md updated); test route `/api/test/echo` only with `WEB_ENABLE_TEST_ROUTES=1`. The real `ui-` workflows do not exist yet, so decision, action, and settings calls currently end in `workflow_not_active`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T128 [US8] Build the workflow status and production history read models in web/src/server/queries/status.ts and web/src/server/queries/history.ts
  - Depends: T118
  - Files: as named, `web/tests/status.test.ts`, `tests/web/test_status.py`
  - Do: `server-only` typed functions reusing existing records only (FR-1704): `statusSummary(date, channelId?)` from `videos` and `daily_plans`; `videoHistory(videoId)` returning the video, `stage_runs` by stage and attempt (`status`, `started_at`, `finished_at`, `error_code`, message, cost from `cost_entries.stage_run_id`), `events`, `approvals` (with `is_void`), `publications`; `activeWork()` with running stage runs and videos holding `lease_owner` / `lease_expires_at`; `executionLink(stage, n8nExecutionId)` from `settings.stage_workflows` and `N8N_EDITOR_URL` (null without an execution ID); all SQL parameterized, optional channel filter applied in SQL; pages using them render dynamically with no caching so a status change shows on the next request; no call to the n8n REST API (FR-1607, FR-1709).
  - Verify: results equal direct SQL on fixture rows; a status change made through n8n (test harness) appears in the next call; a channel filter returns no row of another channel; link format; the queries run as `ytauto_web`.
  - Done: one source of workflow status for every page.
  - Implemented (2026-12-03): the n8n check logs an event through `int-event-log` run by the test harness and finds it on the next page request (`tests/web/test_status.py`). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T125 [P] [US8] Write the web application runbook and update installation in docs/runbooks/web-app.md and docs/runbooks/installation.md, docs/runbooks/channel-onboarding.md
  - Depends: T116, T117
  - Files: as named
  - Do: setting the Operator password, address, sign-in, what each page shows, troubleshooting (n8n unavailable, role missing after restore: `scripts/setup-web-role.sh`), and that provider keys are entered only in n8n; installation adds the web steps and the expected `web` row in `docker compose ps`; `docs/runbooks/channel-onboarding.md` points its "review page" and "verify" steps to the web application (keeping the n8n forms as the fallback).
  - Verify: steps followed on the test stack reach a signed-in overview.
  - Done: FR-1508 covers the web application.
  - Implemented (2026-12-03): the steps are exercised by `scripts/run-tests.sh` on the test stack (`init-env.sh --test`, `set-web-password.sh --test`, `setup-web-role.sh --test`, `setup-credentials.sh --test`), and `tests/web` signs in and reaches the overview. Not yet done: a person following the runbook on the production installation. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

## Phase 2W: Web application — W1 foundation, W2 integration, W3 pages without new back end (architecture update 2026-12-02)

### W3: UI functionality (pages on existing data)

- [X] T119 [P] [US8] Build the production overview page in web/src/app/page.tsx and web/src/server/queries/overview.ts
  - Depends: T118, T127, T128
  - Files: as named, `tests/web/test_pages.py`
  - Do: today's plan and videos by status (from T128), `budget_status()` spend vs caps and per-channel spend (budget visibility), counts awaiting review and needing attention (failed, quality_failed, budget_blocked), latest events, "Run niche discovery" button (`POST /api/actions`; works once T047 exists) (FR-1702).
  - Verify: with seeded fixture rows the numbers equal direct SQL counts.
  - Done: the Operator sees the day at a glance.
  - Implemented (2026-12-03): shows a notice instead of figures while `settings.timezone` is unset; the Run niche discovery button answers `workflow_not_active` until T047. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T120 [P] [US8] Build workflow monitoring and production history pages in web/src/app/videos/page.tsx, web/src/app/videos/[id]/page.tsx, web/src/app/monitor/page.tsx
  - Depends: T118, T127, T128
  - Files: as named, `tests/web/test_history.py`
  - Do: render the T128 read models: video list with filters (channel, date, status, format); video page with status, stage timeline (attempt, status, times, error code and message, cost), events, cost entries, approvals (void ones marked), publication; n8n execution links; monitor page with running stage runs, held leases with expiry, and recent failures; retry and abandon buttons for failed, quality-failed, and budget-blocked videos (`POST /api/actions`; working once T098 exists) (FR-1607, FR-1709).
  - Verify: for a fixture video, every row shown matches its `stage_runs`, `events`, `cost_entries`, and `publications` rows (AC-1704); buttons appear only for the listed statuses.
  - Done: every video's history and the current work are visible without SQL.
  - Implemented (2026-12-03): Retry and Abandon answer `workflow_not_active` until T098 exists. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T122 [P] [US8] Build the asset preview route in web/src/app/api/assets/[id]/file/route.ts with tests in web/tests/assets.test.ts and tests/web/test_assets.py
  - Depends: T118
  - Files: as named
  - Do: per [contracts/web-app.md](contracts/web-app.md): asset must exist; path from `video_work_dir()` and `relative_path`, resolved with symlinks and kept under `/work`; MIME allow-list; HTTP Range; `Cache-Control: private, no-store`; missing file → 404 so the page shows the Drive link (FR-1711).
  - Verify: unauthenticated → 401; symlink or path escaping `/work` → refused; disallowed type → refused; Range request → 206 with correct bytes; missing file → 404.
  - Done: previews play locally and safely.
  - Implemented (2026-12-03): extra codes `415 type_not_allowed`, `403 path_not_allowed`, `404 file_missing`, `416` for an unsatisfiable range (contracts/web-app.md updated). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).
- [X] T123 [US8] Build topic and content views (research sources, script, storyboard scenes, captions, metadata; read only) in web/src/app/topics/page.tsx and web/src/app/videos/[id]/content/page.tsx
  - Depends: T120, T122, T127
  - Files: as named, `web/src/server/queries/content.ts`
  - Do: topics per channel with status, similarity, and rejection reasons; content page renders `script.md` as escaped text (no HTML from generated content), the `scenes` table, research sources with links, captions, metadata; no approval action here (clarification "Architecture update", script and storyboard review is view-only).
  - Verify: fixture assets render; generated text containing HTML is shown escaped.
  - Done: responsibilities 4 and 5 covered.
  - Implemented (2026-12-03): `topics` has no similarity column, so the topics page shows the selection score and the rejection reason; research-source links are limited to http(s). Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-03: static 32, web image lint/typecheck/Vitest 68, stack 238).

## Phase 6: Milestone 6 — Approval and publishing

- [ ] T129 [US8] Add web integration tests for database connectivity, n8n integration, channel isolation, approval enforcement, status updates, and regression of existing workflows in tests/web/test_integration.py
  - Depends: T124, T121, T123, T128, T122
  - Files: `tests/web/test_integration.py`, `tests/web/conftest.py`, `scripts/run-tests.sh`
  - Do: in the test stack with two mock channels and fixture videos (W4): (1) **PostgreSQL**: the web process is connected as `ytauto_web` (`pg_stat_activity.usename`); with `postgres` stopped, pages answer a generic error and `web` stays up; after restart pages recover without a web restart; (2) **n8n**: every `/api/decisions`, `/api/actions`, `/api/settings` call reaches its real `ui-` webhook and leaves an event with `data.source = "web"`; with n8n stopped → `503 orchestrator_unavailable` and no database change; (3) **channel isolation**: channel A's page shows none of channel B's videos, costs, or events; `produce_now` for A creates a video only on A; an action or decision pairing a video of B with channel A is refused (`channel_mismatch`) and records nothing; each preview and Drive link of a video points into its own channel's folder; (4) **approval enforcement**: `ytauto_web` cannot insert or update `approvals` or `videos`; a decision for a video not `ready_for_review` → `409 not_pending`; with a voided approval `stage-publish` still refuses (constitution V); (5) **status updates**: a stage outcome applied by n8n through the harness appears on the video and monitor pages on the next request, with its execution link; (6) **regression**: the existing smoke, db, and e2e suites run with `web` in the stack (T116) and stay green, and `scripts/export-workflows.sh --test` shows no diff for workflows the web work does not list in plan section 14.
  - Verify: passes in `scripts/run-tests.sh`.
  - Done: AC-1701–AC-1704 and the US8 independent test automated; existing automation proven unaffected.
  - Written (Milestone 6): `tests/web/test_integration.py`. Missing: the settings route (`ui-settings` arrives with T126), a channel/video mismatch case (the decision body carries no channel) and the workflow export comparison.
  - Added later: every write route (decision, action, settings) and a comparison of the imported workflows' nodes and wiring with the repository. A channel/video mismatch case is still not written because the decision body carries no channel.
  - `tests/web/test_integration.py` passed on the test stack on 2026-12-05; open for the missing channel/video mismatch case and a clean `scripts/run-tests.sh` run.

## Phase 7: Milestone 7 — Reliability and final testing

- [X] T126 [US8] Build the settings and provider configuration pages in web/src/app/settings/page.tsx and web/src/app/settings/providers/page.tsx
  - Depends: T095, T118, T127
  - Files: as named, `web/src/server/queries/settings.ts`, `tests/web/test_settings.py`
  - Do: per [contracts/web-app.md](contracts/web-app.md): schedule, mix, caps, thresholds, timezone, operator name, notify email; provider configs per capability and route, prices (new rows only), quotas with `confirmed`; saves through `POST /api/settings`; shows refusals and warnings returned by n8n; no input for API keys or tokens, with a note that keys are entered in n8n credentials (FR-1707).
  - Verify: a cap above the approved maximum is refused with its reason and the old value stays (US8 scenario 5); a new price row appears and is used by the next `budget_reserve`; the page HTML contains no secret.
  - Done: responsibility 11 covered.
  - Implemented (Milestone 7): `web/src/app/settings/`, `components/settings-form.tsx`, `server/queries/settings.ts`; tests `tests/web/test_settings.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

## Phase 11: Setup guide in the web application (Operator decision 2026-12-06)

- [ ] T146 Add the Setup page: web/src/app/setup/page.tsx, web/src/lib/setup-docs.ts, web/src/server/queries/setup.ts, web/src/components/markdown.tsx, code-block.tsx, the Setup nav item; `DOCS_DIR` in web/src/server/config.ts and the read-only `./docs/runbooks` mount in docker-compose.yml
  - Do: FR-1717; contracts/web-app.md `/setup` and `DOCS_DIR`; plan.md web mounts; react-markdown and remark-gfm in web/package.json. The runbook files are not changed.
  - Verify: web/tests/setup.test.tsx, web/tests/nav.test.tsx, tests/web/test_setup.py.
  - Evidence (2026-12-06): web unit tests passed (107), typecheck and lint clean; on the running stack every tab answered 200 with its runbook and checks, heading anchors and links between runbooks worked, no overflow at 375 px. tests/web/test_setup.py not run yet.
- [ ] T147 Show providers, prices and quotas as tabs of the settings page (web/src/components/provider-settings.tsx, web/src/app/settings/page.tsx; `/settings/providers` redirects to `?section=providers`); explain an empty channel budgets tab with the daily cap and the sum allocated; side tab labels wrap instead of overflowing
  - Do: contracts/web-app.md `/settings`.
  - Verify: tests/web/test_settings.py, web unit tests.
  - Evidence (2026-12-06): typecheck, lint and web unit tests clean; on the running stack no element overflowed at 1024 px or 375 px on the settings and setup pages, and `/settings/providers` opened the Providers tab. tests/web/test_settings.py not run yet.

## Phase 12: One time zone (Operator decision 2026-12-06)

- [ ] T150 Web look: red logo without the "Operator console" line (web/src/components/brand.tsx, `--brand` in globals.css); form fields in the shadcn admin style (2026-12-07): transparent with a thin input-coloured border and a faint shadow, the border and a 1px ring in the theme colour on focus; checkboxes and radios drawn as bordered boxes and circles that fill with the theme colour (web/src/components/ui/input.tsx); channel name radios use the same control (web/src/components/channel-name-picker.tsx); Settings providers split into one tab per capability under a Providers group (web/src/components/provider-settings.tsx, settings-tabs.tsx group headings, settings-form.tsx grid layout); an approved niche shows only its approved channel name, the other suggestions and Suggest more names folded into Change the name (web/src/app/niches/[id]/page.tsx; tests/web/test_niches.py test_approved_niche_page_shows_only_the_approved_channel_name, not run)
  - Verify: web unit tests, a look at the settings, niche and review pages in both themes.
  - Evidence (2026-12-06): typecheck and lint clean; settings (general, providers) checked in the dark and light themes, focus visible. Visual review by the Operator pending.

## Phase 13: Lower AI cost (Operator decision 2026-12-07)

- [ ] T153 n8n form pages in the web theme (2026-12-07): workflows/ui/form-theme.css (black primary on white cards, Geist fallbacks, the red YouTube Automation mark, dark with the system; long forms in three columns from 900px so Register a channel fits a 1024×768 screen without scrolling) copied into every Form Trigger and Form node by scripts/apply-form-theme.py (options.customCss)
  - Do: contracts/review-webhooks.md (Forms kept in n8n); edit the CSS file, never a node's CSS.
  - Verify: tests/lint/test_scripts.py (test_every_form_page_uses_the_form_theme); the live forms at /form/channel-onboarding and /form/channel-verify.
  - Evidence (2026-12-07): the pages rendered with n8n 3.4.2's own templates and sanitizer at 1280×800, 1024×768 (no scrolling), 375 px and in dark mode; workflow imported and published on the stack; tests/lint passed.
  - Not yet verified: the live form pages in a browser (they need the form login).
- [ ] T156 Periods up to three years and date and time ranges (FR-1702, FR-1714, FR-1716, FR-1412; Operator decisions 2026-12-07): web/src/lib/charts.ts (`RANGES` 7, 30, 90, 365, 1095; `rangeLabel`, `rangePhrase`, `rangeParam`; grains hour, day, week, month: `grainFor`, `bucketStart`, `bucketRange`, `bucketTick`, `bucketName`), web/src/lib/period.ts (`dateTimeParam`, `periodChoice`, `periodQuery`, `periodGrain`, `withQuery`; at most 1,097 days), web/src/server/queries/period.ts (`resolvePeriod` in the production timezone, `bucketSql`), web/src/components/range-picker.tsx (presets and Custom tabs; From / To only for Custom), web/src/components/filter-form.tsx (`PeriodField`: Period dropdown with Custom range…), web/src/components/charts.tsx (axis, readout and table by bucket), web/src/server/queries/trends.ts (by timestamps; `periodSummary` shared with the Overview), web/src/app/trends/page.tsx, web/src/app/page.tsx (period totals), web/src/server/queries/usage.ts, web/src/app/usage/page.tsx, web/src/server/queries/events.ts, web/src/app/events/page.tsx (Period, From, To)
  - Do: contracts/web-app.md (/, /trends, /usage, /events; Periods), docs/runbooks/web-app.md.
  - Verify: web/tests/charts.test.ts, web/tests/period.test.ts; tests/web/test_admin.py (`test_trends_reach_back_three_years_by_month`, `test_overview_totals_follow_the_period`, `test_event_log_period_filter`, `test_a_date_and_time_range_filters_trends_overview_and_events`, `test_an_unusable_range_says_why`); tests/web/test_usage.py (`test_usage_ranges_reach_three_years`).
  - Evidence (2026-12-07): web typecheck, lint and web/tests (131) passed; the week and month bucket queries run on the stack database (weeks start Monday, as in `bucketStart`); every stored cost entry's budget day equals its reservation date in the production timezone, so presets by timestamp count the same entries as by budget day.
  - Stack (2026-12-07, web rebuilt): /trends with From/To over 3 days charts per hour, over 37 days per day, 3 years per month; 2026-12-06 14:00–14:59 (America/Chicago) on /trends and /usage shows the discovery run, $0.78; /?from=&to= shows period totals; a start after the end, a missing end and a 7-year range are refused with the reason.
  - Not yet verified: the Python web tests above (not run).
- [ ] T157 Numbered pages and filter forms (FR-1716; Operator decision 2026-12-07): web/src/components/filter-form.tsx (`FilterForm` keyed by the query string, so Clear empties every field), web/src/components/ui/filters.tsx, web/src/components/pager.tsx (first, previous, page numbers, next, last; rows X–Y of N), web/src/lib/format.ts (`pageWindow`; `pageParam` up to 100,000), list queries returning rows and a total: web/src/server/queries/events.ts, status.ts (`listVideos`, which also no longer skips the 51st video of each page), content.ts (`listTopics`), niches.ts (`listNiches`, `reviewQueue` totals), usage.ts (runs, 50 per page); pages web/src/app/{events,videos,topics,niches,review,usage}/page.tsx
  - Do: contracts/web-app.md (Pages, /review, /videos, /topics), docs/runbooks/web-app.md.
  - Verify: web/tests/period.test.ts (`pageWindow`, `pageParam`); tests/web/test_admin.py (`test_events_pages_are_numbered_with_a_total`, `test_event_log_filters_and_pages`).
  - Evidence (2026-12-07): web typecheck, lint and web/tests passed.
  - Stack (2026-12-07): /events shows "1–50 of 366 events" over 8 numbered pages, page 3 "101–150"; /events with From/To for 2026-12-07 lists 5 events; /videos, /topics, /niches, /review and /usage answer 200.
  - Stack (2026-12-07, after the layout pass): Clear on /events (after a custom range, level and text) and on /videos (status, format, stopped only) leaves every field empty and the full list; /events Period → Custom range… shows From and To and filters by them; the Overview Custom tab opens From / To with the period shown; the Overview totals are one row of figures and Run niche discovery sits in the header.
  - Not yet verified: the Python web tests above (not run).
- [x] T158 Links to n8n open in a new tab (FR-1716; Operator request 2026-12-07): web/src/app/channels/page.tsx (Register channel), web/src/app/niches/[id]/page.tsx (Register the channel); execution links (web/src/components/execution-link.tsx) and the Setup n8n check already did.
  - Do: contracts/web-app.md (Links to n8n).
  - Evidence (2026-12-07): on the stack both register buttons carry `target="_blank"` and `rel="noreferrer noopener"`; web typecheck and lint passed.
