# Implementation Plan: Video Strike and Violation Reporting

**Feature ID**: 029 · **Spec**: [spec.md](spec.md) · Shared architecture: [foundation plan](../000-platform-foundation/plan.md)

## Summary

The Operator reports a strike, restriction or removal on an uploaded video. `main-violation-analysis` looks up
YouTube's current policy pages, judges the video's frames, thumbnails and text against the pasted notice, and
stores a report on the video. Its proposed lessons change nothing until the Operator approves them; approved ones
are added to the generation prompts and the content check (028).

## Technical Context

SQL (PostgreSQL with pgvector, dbmate), n8n workflow JSON from `scripts/wfgen/`, Next.js in `web/`. Existing
`cap-web-research`, `cap-llm`, `cap-embed`, `int-local-asset`, renderer `/contact-sheets`. No new credential,
dependency or container. Tests: pytest (db, e2e, web) and Vitest against mocks.

**Scale**: a few reports a year; one analysis at most `violation_cap_usd` ($2).

**Depends on**: 028, whose stack tests have not yet run.

## Constitution Check

| Principle | Result |
| --------- | ------ |
| I Workflows | Pass: a `ui-` webhook starts a `main-` analysis workflow |
| II, VI Integrations, AI providers | Pass: only existing capabilities; prompts versioned; mock fixtures |
| III Credentials | Pass: none added |
| IV Isolation | Pass: reports carry the channel; similarity search stays in it; an all-channel lesson is an explicit global rule |
| V Approval | Pass: no publishing change; lessons need a person |
| VII Budget | Pass: pre-flight through `int-budget` with a per-analysis cap |
| VIII Idempotency | Pass: one analysis per video at a time; retry replaces only undecided lessons |
| IX Data | Pass: two tables by migration; the web role only reads |
| XI Tests | Pass: [quickstart.md](quickstart.md) |
| XII Web app | Pass: one new write route through n8n; justified as part of video review |

Re-checked after design: unchanged. It adds to the web write path, so the Operator reviews it before production
import (quality gate 5).

## Design

[research.md](research.md) holds the decisions, [data-model.md](data-model.md) the schema and
[contracts/violations.md](contracts/violations.md) the web, workflow and prompt contracts.

## Project Structure

- `db/migrations/…_violations.sql`
- `prompts/violation/policies.v1.md`, `analyze.v1.md` and schema; new versions of the six prompts that take
  `{{lessons}}`; `fixtures/web_research/violation/`, `fixtures/llm/violation/`
- `scripts/wfgen/violations.py` → `workflows/ui/ui-violations.json`, `workflows/main/main-violation-analysis.json`
- `scripts/wfgen/stages_m4a.py`, `stages_m4c.py`, `compliance.py` and the topic-select workflow: pass `lessons`
- `web/`: `api/violations` route, schema, permission and webhook entry, report panel and form on `videos/[id]`
- `docs/runbooks/web-app.md`

## Complexity Tracking

None.

## Risks

- The reasons are an AI's guess; YouTube does not explain more than its notice.
- The analysis counts against the video's own cost cap (constitution VII). A video near its cap fails with a
  budget code until the cap is raised.
- Too many or vague lessons can restrict later videos; each can be edited or rejected on its report.
