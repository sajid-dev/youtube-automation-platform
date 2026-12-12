# Feature Specification: Web accounts and permissions

**Feature ID**: 017 · **Original IDs**: FR-1719–1721, AC-1708–1709 · **Status**: 0 of 1 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Clarifications

### Operator decision 2026-12-07 (accounts with permissions)

- Approved decision (not a clarification question), superseding the single-sign-in rule (BR-1702, the
  Assumption "one Operator ... no other users" and the Out of Scope entry on accounts and roles for the
  web application only): anyone who can reach the web application may sign up. A new account is a
  **viewer**: it reads every page and can do nothing that changes data, starts an AI run or costs money
  (FR-1719). No approval is needed to sign up.
- Approved decision, same day: the Operator's sign-in from `.env` stays the **admin**, with full access.
  Only the admin has a Users page, where it grants each account permissions task by task (discover
  niches, decide niches, channel names, manage channels, produce videos, review videos, edit settings,
  run operations) and can disable or enable an account. Managing accounts is never grantable.
- Approved decision, same day: every account sees the same data, all of it; accounts differ only in
  what they may do. There is no per-channel or per-account data scope.
- Approved decision, same day: the sidebar shows the signed-in account's name and role (Admin, Viewer,
  Contributor with n of 8 tasks, or Operator with all 8) instead of a fixed "Operator".

## Requirements

- **FR-1719**: The web application MUST let anyone who can reach it sign up with a username, a name
  and a password of at least 12 characters, stored only as an scrypt hash. A new account MUST be a
  viewer: it sees every page and all data, and every request that changes data, starts an AI run or
  costs money MUST be refused for it by the server (not only hidden in the pages). The Operator's
  sign-in (the admin) MUST keep full access and MUST alone be able to grant an account permissions
  task by task and to disable or enable it; a change MUST apply to the account's next request, and a
  disabled account MUST be signed out. Every account sees the same data; permissions decide only what
  it may do. The signed-in account's name and role MUST be shown in the sidebar. Accounts are stored
  through the orchestrator like every other change; no password reaches the orchestrator.

- **FR-1720**: Every change made in the web application MUST record the account that made it
  (username and display name) on its events and approval records, and the pages that list events or
  decisions MUST show it. The account MUST come from the server-side session, never from anything the
  browser sends. The orchestrator's own work carries no account.

- **FR-1721**: Every signed-in account, viewers and the Operator included, MUST be able to view and
  change its own first name, last name, date of birth, phone, postal address and display name, and
  MUST NOT be able to change its username there or to see or change another account's details. The
  values MUST be validated by the server and the database and MUST stay out of the event log.

- **AC-1708**: A newly signed-up account can open every page and is refused (403) on every request
  that changes data or starts a run; after the Operator grants one task, exactly that task's requests
  are accepted; the Operator keeps full access.

- **AC-1709**: A decision made by a signed-up account shows that account's name on the niche or video
  page and in the event log; a request naming another person is refused; a profile saved by an
  account changes only that account's details and never its username.
