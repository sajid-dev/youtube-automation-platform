# Tasks: Niche discovery and topic research

**Feature ID**: 005 · **Original IDs**: F1, US7 · **Status**: 9 of 15 tasks checked, 6 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 3: Milestone 3 — Niche discovery and scheduling

- [X] T043 [P] [US7] Build public YouTube research data access (API key; search, video and channel statistics; quota accounting; mock) in workflows/int/int-youtube-research.json
  - Depends: T017, T027
  - Files: `workflows/int/int-youtube-research.json`, `fixtures/youtube_research/*.json`
  - Do: credential `youtube-api-key` (query auth, created by the Operator); quota per `provider_quotas`; when the quota is reached return `quota_exhausted` with partial results flagged (FR-110).
  - Verify: test-stack test with fixtures; quota-exhausted path.
  - Done: discovery and topic selection can read public stats.
  - Implemented (Milestone 3), mock-verified: `quota_charge()` (all or nothing per bucket); search, then video and channel statistics. Tests: `tests/e2e/test_caps_text.py` (statistics, partial without statistics quota, `quota_exhausted`, no results, input validation), `tests/db/test_scheduling_functions.py` (`quota_charge`). **The live YouTube Data API call is unverified** (credential `youtube-api-key` is an empty placeholder).
- [X] T044 [P] [US7] Write niche discovery prompts (candidates, evaluation with five criteria, pillars, example topics, risk flags) in prompts/niche/candidates.v1.md and prompts/niche/evaluate.v1.md
  - Depends: T028
  - Files: `prompts/niche/candidates.v1.md`, `prompts/niche/evaluate.v1.md`
  - Do: no fixed niche list; criteria from FR-102; feasibility for AI-visual + voiceover-only production; flag on-camera and high-risk advice niches (BR-102); output schemas matching data-model.md `niches` fields.
  - Verify: fixture outputs from T038 match the schemas.
  - Done: prompts versioned v1.
  - Implemented (Milestone 3): `prompts/niche/candidates.v1.md`, `candidates_extract.v1.md` (+ schema), `evaluate.v1.md` (+ schema); `tests/lint/test_fixtures.py` checks the fixtures against the schemas.
- [X] T045 [US7] Build niche discovery and evaluation in workflows/main/main-niche-discovery.json
  - Depends: T041, T043, T044, T025
  - Files: `workflows/main/main-niche-discovery.json`
  - Do: triggers: the `run_niche_discovery` action (web application → `ui-review-decision`) and an optional schedule (disabled by default, FR-106); generate candidates; gather YouTube stats per candidate; evaluate; require ≥ 3 evidence sources and ≥ 3 example topics per saved niche (AC-101); save `recommended` niches and evidence under one `discovery_run_key`; costs charged to `_global` and stopped at `niche_discovery_cap_usd`; partial results marked; notify the Operator (FR-105).
  - Verify: covered by T048.
  - Done: ranked recommendations stored.
  - Implemented (Milestone 3): tested in `tests/e2e/test_niche_discovery.py` (two niches saved with five scores, pillars, ≥ 3 examples and ≥ 3 evidence rows; one dropped for evidence; partial when YouTube quota is used up; completion notified; concurrent run refused; refused input closes the run). The weekly schedule exists disabled. Fixed during testing: a run refused for invalid input left its start event open and blocked discovery for 60 minutes.
- [X] T046 [US7] Build the niche and channel-link review pages in the web application in web/src/app/niches/page.tsx, web/src/app/niches/[id]/page.tsx, web/src/app/review/page.tsx
  - Depends: T047, T118, T127
  - Files: as named, `web/src/server/queries/niches.ts`, `tests/web/test_niches.py`
  - Do: replaces the n8n `ui-review-page` (plan section 14, never built); pages per [contracts/web-app.md](../015-web-operator-console/contracts/web-app.md): niches with five scores and rationale, risk flags, pillars, example topics, evidence links; pending channel links; approve / reject through `POST /api/decisions`; "Run niche discovery" through `POST /api/actions`.
  - Verify: covered by T048 (n8n path) and `tests/web/test_niches.py`: pending niches and links listed from fixture data; a decision made in the web application produces the same `approvals` row and status change as the webhook called directly.
  - Done: Operator reviews niches and links in the web application.
  - Implemented (Milestone 3): `/niches`, `/niches/[id]`, `/review`, `web/src/server/queries/niches.ts`, `web/src/components/decision-buttons.tsx`; `tests/web/test_niches.py` (16 tests: pages from fixture data, sessions required, web decisions equal to direct webhook calls in approvals rows, status and events).
- [X] T047 [US7] Build the decision and action webhooks for niche and channel-link approvals in workflows/ui/ui-review-decision.json
  - Depends: T020, T115
  - Files: `workflows/ui/ui-review-decision.json`
  - Do: per [contracts/review-webhooks.md](../012-human-approval-and-stories/contracts/review-webhooks.md): `POST /webhook/ui/decision` with Header Auth `web-api-auth` and JSON for `subject_type` `niche` and `channel_link`; writes `approvals` (channel `_global` for niches; reviewer from `settings.operator_name`) and status changes in one transaction; JSON answers 200 / 400 / 409 / 422; `POST /webhook/ui/action` with `run_niche_discovery` and `verify_channel` (calls `ops-auth-health` for the channel); events with `data.source = "web"` (FR-1201, FR-1703).
  - Verify: covered by T048; request without or with a wrong `X-Ytauto-Key` → 403 and nothing written.
  - Done: niche activation requires a recorded approval.
  - Implemented (Milestone 3): `/webhook/ui/decision` for `niche` and `channel_link` (video decisions `501` until T088) and `run_niche_discovery` (`202 {run_key}`, `409 discovery_running`). Tests: `tests/web/test_niches.py`, `tests/e2e/test_niche_discovery.py`; wrong key → 403 in `tests/web/test_channels.py`.
- [X] T048 [US7] Add niche discovery and approval tests in workflows/test/test-niche-discovery.json and tests/e2e/test_niche_discovery.py
  - Depends: T045, T047, T013
  - Files: as named
  - Do: mock run produces ranked niches with five scores, pillars, examples, evidence; unapproved niche cannot be linked or used; approval recorded with reviewer and time; rejected niche never produces content (US7 scenarios 1–2).
  - Verify: passes in the test stack.
  - Done: US7 discovery acceptance automated.
  - Implemented (Milestone 3): `tests/e2e/test_niche_discovery.py` through the `test-harness` workflow (no separate `test-niche-discovery.json`).
- [X] T052 [P] [US2] Write topic selection, duplicate-judge, and research prompts in prompts/topic/candidates.v1.md, prompts/topic/duplicate-judge.v1.md, prompts/research/notes.v1.md, prompts/research/extract-sources.v1.md
  - Depends: T028
  - Files: as named
  - Do: candidates use the niche pillars, format, and channel language; research prompt requires citing facts and avoiding individualized medical, legal, or financial advice (BR-501).
  - Verify: T038 fixtures match the output schemas.
  - Done: prompts versioned v1.
  - Implemented (Milestone 3): `prompts/topic/candidates.v1.md`, `prompts/topic/duplicate_judge.v1.md`, `prompts/research/notes.v1.md`, `prompts/research/extract_sources.v1.md` (underscores, the prompt naming rule in prompts/README.md), with schemas; fixtures checked by `tests/lint/test_fixtures.py`.
- [X] T053 [US2] Build topic selection with YouTube interest signals and duplicate prevention in workflows/stage/stage-topic-select.json
  - Depends: T050, T040, T043, T052, T030
  - Files: `workflows/stage/stage-topic-select.json`
  - Do: generate candidates; reject those with `pg_trgm` similarity ≥ `topic_similarity_threshold` against the channel's topics from the last 365 days (used, in progress, rejected); judge 0.30–threshold with `cap-llm`; score top candidates with YouTube stats; save `topics`; assign `videos.sequence_no`; create the video Drive folder and `/work` dir; `skipped` with reason when nothing qualifies (FR-107, FR-109, FR-306).
  - Verify: covered by T056.
  - Done: each planned video has a unique topic or a recorded skip.
  - Implemented (Milestone 3): tested in `tests/e2e/test_scheduling.py` (topic saved with `sequence_no` and work folder; the next video's identical candidate is saved as `discarded` with "duplicate of … (similarity 1.00)").
- [X] T054 [US2] Build topic research with source collection and the two-domain rule in workflows/stage/stage-research.json
  - Depends: T053, T041
  - Files: `workflows/stage/stage-research.json`
  - Do: call `cap-web-research`; require ≥ 2 independent domains (BR-104) else `failed` (not retryable after the attempt limit); write `research_sources.json` per [contracts/artifacts.md](../011-drive-assets/contracts/artifacts.md) via `int-drive-file`; store notes in `stage_runs.outputs` (FR-108).
  - Verify: covered by T056 and T077.
  - Done: AC-103 satisfied for produced videos.
  - Implemented (Milestone 3): fewer than two independent domains → `failed` with `insufficient_sources`, retryable until `max_attempts`. Tests: `tests/e2e/test_scheduling.py` (sources and `research_sources.json` stored as an asset; one-domain variant retried later).

## Phase 10: Channel names per niche (Operator decision 2026-12-06)

- [ ] T142 Add the channel name columns and functions in db/migrations/20261206000020_niche_channel_names.sql
  - Do: data-model.md `niches` (FR-209); `niche/evaluate` version 2 in `settings.prompt_versions`.
  - Verify: tests/web/test_niches.py, tests/e2e/test_channels.py, tests/db/test_migrations.py.
- [ ] T143 Suggest channel names in niche discovery: prompts/niche/evaluate.v2.md and its schema, fixtures/llm/niche/evaluate.json, workflows/main/main-niche-discovery.json
  - Verify: tests/e2e/test_niche_discovery.py, tests/lint.
- [ ] T144 Take the channel name with a niche approval and add the `set_channel_name` action in workflows/ui/ui-review-decision.json; use the niche's name in workflows/ui/ui-channel-onboarding.json
  - Do: contracts/review-webhooks.md; onboarding fields Display name and Channel slug become optional.
  - Verify: tests/web/test_niches.py, tests/e2e/test_channels.py.
- [ ] T145 Choose and change the channel name in the web application: web/src/components/channel-name-picker.tsx, channel-name-form.tsx, decision-buttons.tsx, web/src/app/niches/, web/src/app/review/page.tsx, web/src/server/schemas.ts
  - Do: contracts/web-app.md `/niches`; slug preview matches `channel_slug()` (web/src/lib/channel-name.ts).
  - Verify: web/tests/schemas.test.ts, web/tests/channel-name.test.ts, tests/web/test_niches.py.
- [ ] T148 More AI channel names on request: db/migrations/20261206000021_niche_channel_name_requests.sql, prompts/niche/channel_names.v1.md and its schema, fixtures/llm/niche/channel_names.json, workflows/main/main-niche-names.json (scripts/wfgen/niche_names.py), the `suggest_channel_names` action in workflows/ui/ui-review-decision.json, web/src/components/suggest-names-button.tsx on the niche page
  - Do: FR-209; contracts/review-webhooks.md, contracts/web-app.md, data-model.md (at most 10 suggestions), prompts/README.md.
  - Verify: tests/web/test_niches.py (mock model), web/tests/schemas.test.ts, workflow lint.
  - Evidence (2026-12-06): functions checked in a rolled-back transaction (slug duplicates dropped, 5 per request, 10 kept, a second request refused while one runs); workflow lint clean; web unit tests passed (108). On the running stack the button on niche 1 returned 202, the page showed the request running and then 5 new names from the live model (cost 0.0041 USD on channel _global). tests/web/test_niches.py not run yet.

## Phase 13: Lower AI cost (Operator decision 2026-12-07)

- [ ] T151 Lower the AI cost of discovery and research: db/migrations/20261207000023_cost_routes_research_memory.sql (Sonnet 5.5 and Haiku 5.5 prices, web_research on Sonnet 5.5, llm route `extract`, `niches.embedding`, `research_memory()`, prompt research/notes v2); prompts/research/notes.v2.md; workflows/cap/cap-web-research.json (`known_sources`, cited ones kept as reused); workflows/stage/stage-research.json (reuse, 2 searches, extract route); workflows/main/main-niche-discovery.json (3 searches, extract route, name embeddings and the same-meaning check); smaller output budgets in scripts/wfgen/niche_names.py (4,000) and workflows/stage/stage-topic-select.json (duplicate judge 2,000)
  - Do: FR-111, FR-112, FR-1410; contracts/capabilities.md, contracts/artifacts.md, data-model.md, plan.md, research.md (R6, R10), prompts/README.md.
  - Verify: tests/db/test_research_memory.py; tests/e2e/test_caps_text.py (known sources); tests/e2e/test_niche_discovery.py (same-meaning candidate dropped); tests/lint.
  - Evidence (2026-12-07): baseline from the live run nd-20261206-202930-05de5f: $0.78 (web research $0.62 with 115k input tokens and 5 searches, evaluation $0.11, extraction $0.05).
  - Evidence (2026-12-07): migration applied on the stack (web_research on claude-sonnet-5-5, llm route extract on claude-haiku-5-5, both priced; research/notes v2; research_memory() answers); workflows imported; on a fresh test stack tests/db/test_research_memory.py, tests/db/test_embeddings.py, tests/e2e/test_niche_discovery.py and the cap-web-research tests in tests/e2e/test_caps_text.py passed (34); test stack removed; workflow lint clean; tests/lint passed (66).
  - Not yet verified: stage-research reusing earlier research end to end (needs two researched videos on one channel with topic embeddings), and any live call on the new models (no paid run made). Live reuse and the same-meaning check need an active embedding provider.
