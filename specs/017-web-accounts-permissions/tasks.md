# Tasks: Web accounts and permissions

**Feature ID**: 017 · **Original IDs**: FR-1719–1721, AC-1708–1709 · **Status**: 0 of 1 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 13: Lower AI cost (Operator decision 2026-12-07)

- [ ] T162 Accounts with per-task permissions (FR-1719, AC-1708; Operator decision 2026-12-07; plan D13 amended): db/migrations/20261207000027_web_users.sql (`web_users`, `web_user_sign_up()`, `web_user_update()`), scripts/wfgen/users.py → workflows/ui/ui-users.json (sign_up / update; no execution data kept), web/src/lib/permissions.ts (8 task permissions, `permissionFor`, `roleLabel`), web/src/server/session.ts (`sub` per account, v1 cookies read as the Operator, sign-out per account), web/src/server/auth.ts (`checkLogin`, `currentViewer`, `refuseUnless`), web/src/server/forward.ts (403 `forbidden` before n8n), web/src/proxy.ts (disabled accounts signed out), web/src/server/account-schemas.ts, web/src/server/queries/users.ts, web/src/app/api/{signup,users,login,logout}/route.ts, web/src/app/{signup,users}/, web/src/components/{viewer,user-access,user-menu,nav}.tsx, and write controls hidden or read only without the permission (action-button, decision-buttons, video-decision, suggest-names-button, channel-name-form, operations-controls, video-table, settings-form, the Register links on /channels and /niches/[id])
  - Do: spec.md (decision, FR-1719, BR-1702, AC-1708, Assumptions, Out of Scope, Key Entities), plan.md (D13), data-model.md, contracts/web-app.md, contracts/review-webhooks.md (`ui-users`), docs/runbooks/web-app.md.
  - Verify: web/tests/accounts.test.ts, web/tests/auth.test.ts, web/tests/nav.test.tsx; tests/web/test_accounts.py.
  - Evidence (2026-12-07): web typecheck, lint and web/tests (150) passed; tests/lint passed. Stack: migration 27 applied after a backup (`ytauto_web` may SELECT `web_users`, not INSERT); `ui-users` imported and published; a new sign-up got 201 with no permissions, read all 13 pages (200; /users 404), saw its name and "Viewer (read only)" in the sidebar, no write buttons and read-only settings, and got 403 `forbidden` on discovery, channel names, Create workflow, Produce now, a niche decision, settings, operations and /api/users; sign-out and sign-in again worked; the web log holds no password or hash. The throwaway account was deleted afterwards.
  - Not yet verified: the Operator's side on the stack (Users page, granting a task, disabling an account; covered only by web/tests/accounts.test.ts) and tests/web/test_accounts.py (not run).
