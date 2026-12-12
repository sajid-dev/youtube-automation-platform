# Tasks: Topic embeddings

**Feature ID**: 003 · **Original IDs**: Phase 9 · **Status**: 4 of 4 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 9: Topic embeddings with pgvector (Operator decision 2026-12-06)

- [X] T138 Add PostgreSQL with pgvector and the embedding migration in db/postgres/Dockerfile, db/init/01-create-databases.sh, scripts/setup-extensions.sh, db/migrations/20261206000017_topic_embeddings.sql
  - Do: official `postgres:17.12-alpine` plus pgvector 0.8.7 from a pinned commit; extension created by the superuser; data-model.md "Topic embeddings".
  - Verify: tests/db/test_embeddings.py, tests/db/test_migrations.py.
  - Evidence (2026-12-06): on a fresh test stack with pgvector 0.8.7, database and smoke tests passed (220, including migrations up/down/up and backup/restore), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (18), web checks passed (88). Voyage AI not verified live; full-suite regression not run.
- [X] T139 Build the embedding capability in workflows/cap/cap-embed.json (scripts/wfgen/stages_m8.py) and the `voyage-api` credential placeholder in scripts/setup-credentials.sh
  - Do: contracts/capabilities.md `cap-embed`; mock provider; budget reservation.
  - Verify: tests/e2e/test_embeddings.py.
  - Evidence (2026-12-06): on a fresh test stack with pgvector 0.8.7, database and smoke tests passed (220, including migrations up/down/up and backup/restore), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (18), web checks passed (88). Voyage AI not verified live; full-suite regression not run.
- [X] T140 Add the meaning check to workflows/stage/stage-topic-select.json
  - Do: research R10 update; embeddings stored with topics; skipped without a provider.
  - Verify: tests/e2e/test_embeddings.py, tests/e2e/test_scheduling.py.
  - Evidence (2026-12-06): on a fresh test stack with pgvector 0.8.7, database and smoke tests passed (220, including migrations up/down/up and backup/restore), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (18), web checks passed (88). Voyage AI not verified live; full-suite regression not run.
- [X] T141 Add OpenAI as a second live embedding provider in scripts/wfgen/stages_m8.py (workflows/cap/cap-embed.json), db/migrations/20261206000018_openai_embeddings.sql and the `openai-api` placeholder in scripts/setup-credentials.sh; compare vectors only within one model in workflows/stage/stage-topic-select.json
  - Do: contracts/capabilities.md `cap-embed` (route mock / voyage / openai; Voyage host allowlist with the Atlas default; `text-embedding-3` models with `dimensions` 1024; settings checked before the budget reservation); research R10 update; provider-keys runbook 5b.
  - Verify: tests/db/test_embeddings.py, tests/db/test_migrations.py, tests/e2e/test_embeddings.py, tests/e2e/test_scheduling.py, workflow lint.
  - Not verified live: no OpenAI or Voyage AI call is made by the tests.
  - Evidence (2026-12-06): on a fresh test stack (credential placeholder created, all workflows imported and published), `tests/db/test_embeddings.py`, `tests/db/test_migrations.py` (up/down/up), `tests/e2e/test_embeddings.py` and `tests/e2e/test_scheduling.py` passed (27); static tests passed (58); workflow lint clean (59 files). Full-suite regression not run.
