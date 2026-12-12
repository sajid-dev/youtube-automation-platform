# Tasks: Local Docker infrastructure

**Feature ID**: 001 · **Original IDs**: F15, US1 · **Status**: 7 of 8 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 1: Milestone 1 — Local foundation

- [X] T004 Define the `postgres` service, networks (`backend` internal, `egress`), named volumes, and a shared logging anchor (json-file, 10 MB × 5) in docker-compose.yml
  - Depends: T001, T002, T003
  - Files: `docker-compose.yml`
  - Do: pinned `postgres:17.x` tag; `pgdata` volume; `db/init` mounted read-only; `pg_isready` health check; `restart: unless-stopped`; 1 GB memory limit; no published ports; `backend` network only.
  - Verify: `docker compose config` valid; `docker compose up -d postgres` becomes healthy; `docker port` shows nothing.
  - Done: postgres healthy with both databases.
- [X] T005 Add the one-shot `migrate` service (pinned dbmate image) and the first migration enabling extensions in docker-compose.yml and db/migrations/20261202000001_extensions.sql
  - Depends: T004
  - Files: `docker-compose.yml`, `db/migrations/20261202000001_extensions.sql`
  - Do: dbmate runs `up` against `ytauto` after postgres is healthy; migration enables `pg_trgm` (if not done in init) and records in `schema_migrations`; `migrate` on `backend` only.
  - Verify: `docker compose run --rm migrate` exits 0 twice in a row (idempotent); `schema_migrations` has one row.
  - Done: migration path works end to end.
  - Note: the service runs `dbmate migrate` (not `up`, which would also try to create the database; the role intentionally lacks CREATEDB).
- [X] T008 Add the `n8n` service (pinned tag, env from T002, `127.0.0.1:5678`, volumes `n8n_data`, `work`, `./prompts:ro`, `./fixtures:ro`, networks backend + egress) in docker-compose.yml
  - Depends: T004, T005
  - Files: `docker-compose.yml`
  - Do: `DB_TYPE=postgresdb` with the `n8n` database and role; depends on postgres healthy and migrate completed; `/healthz` health check; 2 GB limit; `restart: unless-stopped`; owner account created at first login (documented in T015).
  - Verify: `curl -s http://127.0.0.1:5678/healthz` ok; port not reachable on the LAN address; `docker compose restart n8n` returns to healthy with workflows intact.
  - Done: n8n healthy, login required.
  - Note: pinned to n8n `3.4.2` (the `stable` tag on 2026-12-02). n8n reports internal task-runner mode as deprecated; kept on purpose (external runners need another container).
- [X] T012 Create the test-stack override (project `ytauto-test`, port 5679, separate volumes, test seeds forcing mock providers and mock Drive/YouTube modes) in docker-compose.test.yml
  - Depends: T007, T008
  - Files: `docker-compose.test.yml`, `db/seeds/test/01-mock-mode.sql` (applied by the test runner)
  - Do: separate volume names; `GENERIC_TIMEZONE` fixed for deterministic tests; no SMTP (notifications recorded as events only); `fixtures/` mounted.
  - Verify: production and test stacks run at the same time without sharing volumes or ports.
  - Done: test stack comes up healthy.
- [X] T014 Add stack smoke tests for health, restart policy, published ports, and log rotation in tests/smoke/test_stack_health.py
  - Depends: T007, T008, T013
  - Files: `tests/smoke/test_stack_health.py`
  - Do: assert all long-running services healthy, `restart: unless-stopped`, logging anchor applied, only `127.0.0.1:5678` published; restart the stack and assert healthy within 10 minutes (SC-006).
  - Verify: test passes on the test stack.
  - Done: spec US1 scenarios 1–2 covered by automation.
- [X] T015 [P] Write the first installation and startup/shutdown runbooks in docs/runbooks/installation.md and docs/runbooks/startup-shutdown.md
  - Depends: T008
  - Files: `docs/runbooks/installation.md`, `docs/runbooks/startup-shutdown.md`
  - Do: Docker Desktop resources (≥ 4 CPUs / 8 GB, 6 / 10 recommended), `.env` creation, storing `N8N_ENCRYPTION_KEY` in a password manager, first start, n8n owner account, git hooks, preventing Mac sleep during the production window (FR-1508).
  - Verify: a fresh clone following only the guide reaches a healthy stack (manual check recorded in the runbook).
  - Done: runbooks reviewed.

## Phase 7: Milestone 7 — Reliability and final testing

- [X] T103 [P] [US1] Add the backup service with a daily dump loop for both databases and 14-day retention in docker-compose.yml and scripts/backup-loop.sh
  - Depends: T004
  - Files: `docker-compose.yml`, `scripts/backup-loop.sh`
  - Do: same pinned postgres image; `pg_dump -Fc` of `ytauto` and `n8n` at the configured time into `./backups` (host bind mount); keep 14; health check fails when the newest dump is older than 26 hours; failure logged and visible (FR-1506).
  - Verify: shortened interval in the test stack produces dumps and prunes old ones.
  - Done: daily backups outside Docker volumes.
  - Implemented (Milestone 7): `backup` service and `scripts/backup-loop.sh`; .
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. The production backup service is healthy and wrote a dump.
- [ ] T104 [US1] Write the restore script, backup/restore runbook, and an automated restore test in scripts/restore.sh, docs/runbooks/backup-restore.md, tests/smoke/test_restore.py
  - Depends: T103
  - Files: as named
  - Do: restore both databases into an empty stack; runbook covers `N8N_ENCRYPTION_KEY` and `.env` recovery and requires a new restore test after any migration that changes existing tables (constitution X); test restores a test-stack dump and compares row counts and a sample of channels, videos, approvals, costs (US1 scenario 3, AC-1502).
  - Verify: test passes; runbook has a "last restore test" line.
  - Done: restore proven before first production use.
  - Update (web application, 2026-12-02): `scripts/restore.sh` runs `scripts/setup-web-role.sh` after restoring (roles are not in `pg_dump`); the restore test also signs in to the web application and loads the overview.
  - Implemented (Milestone 7): `scripts/restore.sh` (`--verify` into scratch databases, `--yes` to replace), `docs/runbooks/backup-restore.md`, `tests/smoke/test_restore.py`. The test covers the verify mode only, not a full restore with web sign-in; the runbook has no passing restore record yet.
  - Tests passed on 2026-12-05 for the verify mode; still open: a full restore with web sign-in and a restore record in the runbook.
