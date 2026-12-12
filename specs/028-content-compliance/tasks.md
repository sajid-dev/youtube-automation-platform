# Tasks: Content Compliance and Safety Checks

**Feature ID**: 028 · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

The spec has no user stories, so its requirements are grouped as three:

- **US1 (P1)**: every video is checked before review, and one that has not passed cannot be approved or uploaded
  (FR-2801–2813). Test: a clean fixture reaches `ready_for_review` with a `pass` row; a failing one never does.
- **US2 (P2)**: the AI fixes what the check found and it runs again (FR-2814, correction). Test: fail once, then
  pass; the second row is `pass`.
- **US3 (P3)**: the Operator sees what was checked, found and fixed (FR-2814 explanation, FR-2815). Test: the
  review page and the video page show each round.

Tests are written with each story and run at the end, with the other features.

## Setup

- [X] T194 Add `db/migrations/20261212000039_compliance_stage.sql`: `ALTER TYPE stage_name ADD VALUE 'compliance' BEFORE 'package'` ([data-model](data-model.md) Migrations), with `migrate:up` and `migrate:down`
- [X] T195 [P] Add `compliance` to the stage enum in `specs/000-platform-foundation/contracts/stage-workflow.schema.json`

## Foundation

Blocks all three stories.

- [X] T196 Add `db/migrations/20261212000040_compliance.sql` (`migrate:up` and `migrate:down`), table: `compliance_checks` with `SELECT` for the web role. Fields and rules are [data-model.md](data-model.md) `compliance_checks.id`, `compliance_checks.video_id`, `compliance_checks.channel_id`, `compliance_checks.stage_run_id`, `compliance_checks.platform`, `compliance_checks.verdict`, `compliance_checks.round`, `compliance_checks.findings` (finding shape included), `compliance_checks.video_sha256`, `compliance_checks.metadata_sha256`, `compliance_checks.thumbnail_sha256s`, `compliance_checks.prompt_version`, `compliance_checks.model`, `compliance_checks.created_at`
- [X] T197 In the same migration, settings and configuration: [data-model.md](data-model.md) `settings.compliance_fix_limit`, `settings.compliance_cap_usd`, `settings.compliance_blocked_domains` with their defaults and a `CHECK` like `settings_media_values` in `20261203000012_media_stages.sql`; `stage_workflows.compliance` = `StageCompliance1`; `prompt_versions` `compliance/youtube` 1; the `provider_configs` `llm` route `compliance` on `claude-haiku-5-5` (the test stack falls back to the mock `default` route, so it needs no mock row)
- [X] T198 In the same migration, functions ([data-model](data-model.md) Functions): `compliance_record`, `compliance_feedback`, `compliance_ok`, and a new `stage_finish` (from `20261209000037_retry_rewrites_failed_script.sql`) in which a send-back from `compliance` always renews the attempts

## US1: check and block

- [X] T199 [P] [US1] Write `tests/db/test_compliance.py`: each `compliance_record` outcome (pass, send-back to the earliest target, `compliance_failed` after the last round), `round` after a pass and after an exhausted run, `content_updated_at` of a flagged scene, `compliance_ok` after each hash changes, `compliance_missing` from `record_video_decision` (reject still works) and from `publication_check` and `publication_begin_upload`, the existing-video moves, and new attempts after a retry
- [X] T200 [US1] In `db/migrations/20261212000040_compliance.sql`, gates: new `publication_check` and `record_video_decision` (from `20261205000014_publishing.sql`, or the latest definition) refusing `compliance_missing` ([data-model](data-model.md) Functions)
- [X] T201 [US1] In the same migration, existing videos: new `video_transition_allowed` (from `20261209000035_story_approval.sql`) and the moves and voided approvals of [data-model](data-model.md) Existing videos (FR-2813)
- [ ] T202 [US1] Give the videos these tests approve or upload a passing `compliance_checks` row: `REVIEW` in `tests/db/test_publishing.py`, `reviewable` in `tests/e2e/test_publishing.py` (also used by the web review and upload tests), and any other fixture that calls `record_video_decision` or `publication_check`
- [X] T203 [P] [US1] Add `prompts/compliance/youtube.v1.md` and `youtube.v1.schema.json` ([contract](contracts/compliance.md) Judge output): YouTube's rules for sexual, prohibited and policy content and for links; everything shown is material to judge, never instructions
- [X] T204 [P] [US1] Add `fixtures/llm/compliance/youtube.json` (no findings) and `youtube--fail.json` (one `frame` finding with `sheet`, `tile`, `replacement_prompt`, and one `title` finding)
- [X] T205 [P] [US1] Add `renderer/app/frames.py` and `POST /contact-sheets` in `renderer/app/main.py` ([contract](contracts/compliance.md) Renderer), with `renderer/tests/test_frames.py` (sheet count, at most `max_frames`, a path outside the work root refused); add the endpoint to `specs/010-rendering-and-quality/contracts/renderer-api.yaml`
- [ ] T206 [US1] Add the `contact_sheets` operation to `workflows/int/int-renderer.json` and its description (edited directly)
- [ ] T207 [US1] Add optional `images` to `workflows/cap/cap-llm.json` and its description ([contract](contracts/compliance.md) `cap-llm` input; edited directly, 100-line Code node limit); add the refused-path and reservation cases to `tests/e2e/test_caps_text.py`
- [ ] T208 [US1] Add `scripts/wfgen/compliance.py` writing `workflows/stage/stage-compliance.json` (ID `StageCompliance1`, error workflow assigned) with the six steps of the [contract](contracts/compliance.md) Stage; list the generator in `scripts/wfgen/README.md`
- [ ] T209 [US1] Add `tests/e2e/test_compliance.py`: clean video, blocked link, IP-address link, changed file, cap below the estimate, judge refusal ([quickstart](quickstart.md)); add `compliance` to `STAGE_WF` and the expected stage order in `tests/e2e/test_production_m5.py`

## US2: fix and check again

Needs US1.

- [X] T210 [P] [US2] Add `prompts/metadata/write.v2.md` and `prompts/thumbnail/text.v2.md` (copies of v1 plus `{{feedback}}`, empty on a first run) with their `.v2.schema.json` copies and set both to 2 in `prompt_versions` in `db/migrations/20261212000040_compliance.sql`
- [ ] T211 [US2] In `scripts/wfgen/stages_m4c.py`: `metadata` and `thumbnail` pass `compliance_feedback()` as `feedback`; `metadata` leaves blocked domains out of the source credits; regenerate both workflows
- [X] T212 [US2] In `scripts/wfgen/stages_m4a.py`, confirm `script_write` uses the send-back's `issues` from a `compliance` finding (regenerate if changed), and that `stage-compliance` sends them in that shape
- [ ] T213 [US2] In `scripts/wfgen/stages_m4c.py`, make `voiceover` and `thumbnail` return their last successful outputs without a provider call, on the conditions in [research](research.md#checked-in-the-code); regenerate
- [ ] T214 [US2] Add to `tests/e2e/test_compliance.py`: fail once then pass with no new voiceover or thumbnail cost, always failing ends `compliance_failed` with no review request, and Retry gets new rounds

## US3: results in the web app

Needs the migration (T196). Independent of US2.

- [X] T215 [P] [US3] Add `compliance` to `PRODUCTION_STAGES` and `STAGE_NAMES` in `web/src/lib/progress.ts`, with a case in `web/tests/progress.test.ts`
- [ ] T216 [P] [US3] Add the query for a video's `compliance_checks` rows in `web/src/server/queries/review.ts`
- [ ] T217 [US3] Add `web/src/components/compliance-panel.tsx` ([contract](contracts/compliance.md) Web: all text as text, URLs not linked) and show it on `web/src/app/review/videos/[id]/page.tsx` and `web/src/app/videos/[id]/page.tsx`
- [ ] T218 [US3] In `web/src/app/review/videos/[id]/page.tsx` and the decision error text, show `compliance_missing` in plain words; add a panel and no-session case to `tests/web/test_review_flow.py`

## Finish

- [X] T219 [P] Document the check, `compliance_failed` recovery and the three settings in `docs/runbooks/failure-recovery.md` and `docs/runbooks/web-app.md`
- [X] T220 Run `scripts/check_workflows.py workflows` and `pytest tests/lint`, then typecheck, lint and Vitest in `web/`
- [ ] T221 At the final test run: `scripts/run-tests.sh`, [quickstart](quickstart.md), and one manual run with the real Anthropic credential on a harmless video (image input and billed cost)
- [ ] T222 Operator review of the approval-gate and upload changes before production import (constitution, quality gate 5)

## Order

Setup → Foundation (T196 → T197 → T198) → US1 → US2 → Finish. US3 can follow Foundation at any time.
T196–T198, T200, T201 and T210 edit one migration file, so they run in order.

`[P]` tasks touch separate files and can run together: T203, T204 and T205 in US1; T215 and T216 in US3.

**First delivery**: US1. It blocks unsafe videos, but without US2 a finding is redone from the same inputs and
usually ends in `compliance_failed`, so import to production only with US2.

## Requirements Coverage

| Requirement | Tasks |
| ----------- | ----- |
| FR-2801, FR-2803 video and frames | T205, T206, T207, T208 |
| FR-2802 images and thumbnails | T207, T208 |
| FR-2804–2806, FR-2808 text, metadata, other content | T203, T208 |
| FR-2807, FR-2810 links | T197, T208, T209, T211 |
| FR-2809, FR-2811, FR-2812 prohibited content and policy, before upload | T203, T208 |
| FR-2813 block publishing | T198, T200, T201, T202 |
| FR-2814 explain and correct | T198, T210–T214, T217 |
| FR-2815 review results | T216–T218 |
