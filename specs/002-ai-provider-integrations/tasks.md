# Tasks: AI provider integrations

**Feature ID**: 002 · **Original IDs**: Constitution VI; plan §6 · **Status**: 3 of 4 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 3: Milestone 3 — Niche discovery and scheduling

- [X] T038 [P] Create mock fixtures for text and web research capabilities in fixtures/llm/ and fixtures/web_research/
  - Depends: T001
  - Files: `fixtures/llm/*.json` (one per route: niche candidates, niche scoring, topic candidates, script, script check pass/fail, storyboard short/long, thumbnail text, metadata), `fixtures/web_research/*.json`
  - Do: each fixture validates against the route's output schema; at least one failing script check and one refusal fixture.
  - Verify: `tests/lint/test_fixtures.py` validates every fixture against its schema.
  - Done: deterministic mock outputs.
  - Implemented (Milestones 3 and 4): Milestone 3 routes plus `script/write--short|--long`, `script/check` and `check--fail`, `storyboard/plan--short|--long`, `thumbnail/text`, `metadata/write` and `write--too_long`; refusal, max-tokens and invalid-JSON variants from Milestone 3. The script and storyboard fixtures agree word for word (fixtures/README.md). Every fixture is checked against its schema by `tests/lint/test_fixtures.py`. Evidence: `scripts/run-tests.sh` on a fresh test stack, all six steps passed (2026-12-05: lint 43 workflow files, static 57, renderer and web image tests, stack 393).
  - Partly implemented (Milestone 3), left open: fixtures for the Milestone 3 routes (niche candidates and evaluation, topic candidates and duplicate judge, research notes and extraction, YouTube search) plus refusal, max-tokens and invalid-JSON variants, validated by `tests/lint/test_fixtures.py`. Still to do with Milestone 4: script, script check pass/fail, storyboard, thumbnail text and metadata fixtures.
- [ ] T040 [US2] Build the text capability (Claude Messages over HTTP, structured output, effort per route, server-side refusal fallback, usage → units, mock branch) in workflows/cap/cap-llm.json
  - Depends: T039, T038, T028
  - Files: `workflows/cap/cap-llm.json`
  - Do: per [contracts/capabilities.md](contracts/capabilities.md) `cap-llm` and research R6: `anthropic-version: 2026-10-21`; credential `anthropic-api` (header auth, created by the Operator); `output_config.format` when a schema is given; no temperature or prefill; server-side refusal fallback off unless the route's config names an approved fallback model with pricing (research R6), with costs settled against the model the response reports; reserve before, settle after with token and cache units; 429/500/529/timeouts retryable; refusal → `provider_refused`; `max_tokens` stop → one larger retry; explicit timeout.
  - Verify: covered by T042.
  - Done: returns the common envelope.
  - Implemented except one item, left open: mock-verified in `tests/e2e/test_caps_text.py` (success with one settled entry, refusal not retried, max-tokens retry, invalid JSON, budget refusals, pricing missing, input checks). Not done: the server-side refusal fallback for a route that names an approved fallback model (research R6 says to verify the beta at setup; there is no API key here). **The live Anthropic call is unverified.**
- [X] T041 [US2] Build the web research capability (Claude with `web_search_20260209`, sources from result blocks, `pause_turn` continuation, mock) in workflows/cap/cap-web-research.json
  - Depends: T040
  - Files: `workflows/cap/cap-web-research.json`
  - Do: per contracts `cap-web-research`; sources de-duplicated by URL with domain; free-text notes call followed by structured extraction via `cap-llm`; web-search units priced per 1,000 searches.
  - Verify: covered by T042.
  - Done: research returns notes and sources.
  - Implemented (Milestone 3), mock-verified: `tests/e2e/test_caps_text.py` (numbered sources with domains, extraction through `cap-llm`, one-domain variant, domain validation, budget refusal). **The live Anthropic web-search call is unverified** (no key here; docs/runbooks/provider-keys.md).
- [X] T042 [US2] Add capability tests for text and research (success, refusal, budget refusal, missing price) in workflows/test/test-cap-llm.json, workflows/test/test-cap-web-research.json, tests/e2e/test_caps_text.py
  - Depends: T041, T013
  - Files: as named
  - Do: mock success writes one settled cost entry at $0; refusal fixture → `provider_refused`, no retry; daily cap set to 0 with a non-zero mock price → `budget_exceeded_day` and no request sent.
  - Verify: passes in the test stack.
  - Done: constitution VI/VII checks for text capabilities.
  - Implemented (Milestone 3): `tests/e2e/test_caps_text.py` through the `test-harness` workflow (no separate test workflows). Budget refusal uses a test-only mock model priced so one request exceeds the daily cap, so the shared daily cap is not changed: `budget_exceeded_day`, nothing reserved or settled, no request.
