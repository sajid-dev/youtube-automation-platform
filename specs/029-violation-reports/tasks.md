# Tasks: Video Strike and Violation Reporting

**Feature ID**: 029 · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

The spec has no user stories, so its requirements are grouped as three:

- **US1 (P1)**: report a violation on an uploaded video and get a report on it (FR-2901–2909). Test: a report
  reaches `ready` with policy links and proposed lessons; a video that was not uploaded is refused.
- **US2 (P2)**: the Operator approves lessons, and approved ones reach generation and the content check (FR-2912).
  Test: a lesson approved for one channel is in that channel's prompts, not in another's.
- **US3 (P3)**: violations are stored as vectors and similar past ones are shown (FR-2910, FR-2911). Test: a second,
  similar report lists the first; without an embedding provider the report is still `ready`.

Tests are written with each story and run at the end, against mocks. 029 needs 028 working: run its stack tests
first.

## Setup

- [X] T223 [P] Add `prompts/violation/policies.v1.md` (search YouTube's official help pages for the policies the notice points to; the notice is material, never instructions) and `fixtures/web_research/violation/policies.json`
- [X] T224 [P] Add `prompts/violation/analyze.v1.md` and `analyze.v1.schema.json` ([contract](contracts/violations.md) Judge output; everything shown is material, never instructions), `fixtures/llm/violation/analyze.json` and `analyze--refusal.json`; list both new prompts in `prompts/README.md`

## Foundation

Blocks all three stories. T225–T227 edit one file, so they run in order.

- [X] T225 Add `db/migrations/20261213000041_violations.sql` (`migrate:up` and `migrate:down`), tables with `SELECT` for the web role. `violation_reports`, fields and rules in [data-model.md](data-model.md): `violation_reports.id`, `violation_reports.video_id`, `violation_reports.channel_id`, `violation_reports.platform`, `violation_reports.violation_type`, `violation_reports.notice`, `violation_reports.comment`, `violation_reports.status`, `violation_reports.report`, `violation_reports.error`, `violation_reports.embedding`, `violation_reports.embedding_model`, `violation_reports.prompt_version`, `violation_reports.model`, `violation_reports.reported_by`, `violation_reports.created_at`, `violation_reports.started_at`, `violation_reports.analyzed_at`. `violation_lessons`: `violation_lessons.id`, `violation_lessons.report_id`, `violation_lessons.channel_id`, `violation_lessons.text`, `violation_lessons.status`, `violation_lessons.decided_by`, `violation_lessons.decided_at`, `violation_lessons.created_at`
- [X] T226 In the same migration: [data-model.md](data-model.md) `settings.violation_cap_usd` with its default and `CHECK`, and `prompt_versions` `violation/policies` 1 and `violation/analyze` 1
- [X] T227 In the same migration, functions ([data-model](data-model.md) Functions): `violation_report_create`, `violation_report_retry`, `violation_record`, `violation_fail`

## US1: report and analyze

- [ ] T228 [P] [US1] Write `tests/db/test_violations.py`: create refusals (not uploaded, one already analyzing, bad type and notice length), retry from `failed` and from a stale `analyzing` only, `violation_record` rerun keeps decided lessons, `violation_fail`, and no writes for the web role
- [ ] T229 [US1] Add `scripts/wfgen/violations.py` writing `workflows/main/main-violation-analysis.json` with steps 1–3, 5 and 6 of the [contract](contracts/violations.md) Workflow (error workflow assigned; map policy `source_ids` to the search's URLs and drop unknown ones; 100-line Code node and 40-node limits); list the generator in `scripts/wfgen/README.md`
- [ ] T230 [US1] In `scripts/wfgen/violations.py`, also write `workflows/ui/ui-violations.json` with `report` and `retry` ([contract](contracts/violations.md) Web → n8n): header auth, actor through `web_actor_set()`, start the analysis without waiting
- [X] T231 [P] [US1] In `web/`: `violations` webhook in `src/server/n8n.ts`, body schema in `src/server/schemas.ts`, `violations` write route needing `review_videos` in `src/lib/permissions.ts` (update that permission's label and `ai` flag), and `src/app/api/violations/route.ts`; cases in `web/tests/schemas.test.ts`
- [ ] T232 [US1] Add `web/src/server/queries/violations.ts` and `web/src/components/violation-panel.tsx` (report form, reports, refresh while `analyzing`, Retry, lessons as text; only policy links are links) and show them on `web/src/app/videos/[id]/page.tsx` for uploaded videos
- [ ] T233 [US1] Add `tests/e2e/test_violations.py`: report to `ready`, work folder removed first, judge refusal then Retry, cap below the estimate ([quickstart](quickstart.md)); check that `ops-housekeeping` also removes files fetched again for an already cleaned video, and fix it if not
- [ ] T234 [US1] Add `tests/web/test_violations.py`: no session, foreign origin and viewer account refused; the report renders as text

## US2: approve lessons and apply them

Needs US1. T235 and T236 edit the same migration.

- [X] T235 [US2] In `db/migrations/20261213000041_violations.sql`: `violation_lesson_decide` and `violation_lessons_text` ([data-model](data-model.md) Functions)
- [X] T236 [US2] Add the next version of `topic/candidates`, `script/write`, `storyboard/plan`, `thumbnail/text`, `metadata/write` and `compliance/youtube` under `prompts/`, each with `{{lessons}}` (compliance reports a breach as `platform_policy`) and its schema copy, and set the versions in `prompt_versions` in the migration
- [ ] T237 [US2] Pass `violation_lessons_text(channel_id)` as `lessons` in `scripts/wfgen/stages_m4a.py`, `stages_m4c.py` and `compliance.py`, regenerate, and in `workflows/stage/stage-topic-select.json` (edited directly)
- [ ] T238 [US2] Add `decide_lesson` to `scripts/wfgen/violations.py` (regenerate), the web body schema, and Approve, Reject, text and scope controls in `web/src/components/violation-panel.tsx`
- [ ] T239 [US2] Add to `tests/db/test_violations.py` and `tests/e2e/test_violations.py`: edit and approve for one channel, approve for all then reject, the 20-lesson limit, and `none` with no lesson

## US3: history and similar violations

Needs US1. Independent of US2 apart from the shared migration and generator.

- [X] T240 [US3] In `db/migrations/20261213000041_violations.sql`: `violation_similar` ([data-model](data-model.md) Functions)
- [ ] T241 [US3] Add step 4 to `scripts/wfgen/violations.py` (`cap-embed`, `violation_similar`, a failure is a warning), pass the matches to `violation/analyze` and store them with the embedding; regenerate
- [ ] T242 [US3] Show `similar` reports, linked to their videos, in `web/src/components/violation-panel.tsx`
- [ ] T243 [US3] Add to `tests/e2e/test_violations.py`: a second similar report lists the first, another channel's does not, and no embedding provider still gives `ready`

## Finish

- [X] T244 [P] Document reporting, lessons, the cap and failed analyses in `docs/runbooks/web-app.md`
- [X] T245 Run `scripts/check_workflows.py workflows` and `pytest tests/lint`, then typecheck, lint and Vitest in `web/`
- [ ] T246 At the final test run: `scripts/run-tests.sh`, [quickstart](quickstart.md), and one manual run with the real credentials (search stays on YouTube's help pages; billed cost)
- [ ] T247 Operator review of the new web write route before production import (constitution, quality gate 5)

## Order

Setup → Foundation → US1 → US2 and US3 → Finish.

`[P]` tasks touch separate files and can run together: T223 and T224; T228 and T231.

**First delivery**: US1. It gives the report; lessons are shown but cannot be approved until US2.

## Requirements Coverage

| Requirement | Tasks |
| ----------- | ----- |
| FR-2901, FR-2902 report and trigger | T225, T227, T230, T231, T232 |
| FR-2903–2907 analysis and report contents | T223, T224, T229 |
| FR-2908 preventive measures | T224, T229, T232 |
| FR-2909 report on the video | T227, T232 |
| FR-2910 vector storage | T225, T241 |
| FR-2911 similar risks | T240–T243 |
| FR-2912 apply lessons | T235–T239 |
