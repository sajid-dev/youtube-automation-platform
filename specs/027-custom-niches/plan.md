# Implementation Plan: Custom Niches and Niche Research

**Feature ID**: 027 · **Spec**: [spec.md](spec.md) · Shared architecture: [foundation plan](../000-platform-foundation/plan.md)

## Summary

A typed niche is one more input to niche discovery: it is researched, scored and named by the same workflow and
lands as `recommended`. Approving a niche makes one AI image for it. One migration, one new workflow, two changed
workflows, two new prompts and one new prompt version. No new dependency or container.

## Technical Context

SQL (PostgreSQL, dbmate migrations), n8n workflow JSON, TypeScript and Next.js in `web/`. Existing `cap-web-research`,
`cap-llm`, `cap-image`, `int-budget`. Tests: pytest (db, e2e, web) and Vitest, run once at the end.

## Constitution Check

| Principle | Result |
| --------- | ------ |
| I Workflows | Pass: `ui-review-decision` is at the 40-node limit, so it gains no node |
| II, VI Integrations, AI providers | Pass: only the capability sub-workflows; prompts are versioned files; mocks cover the new calls |
| III Credentials | Pass: none added |
| IV Isolation | Pass: a niche belongs to no channel; costs go to `_global` as discovery does |
| V Approval | Pass: a typed niche needs the same approval as a discovered one |
| VII Budget | Pass: research stops at `niche_discovery_cap_usd`; the image is reserved and settled by `cap-image` |
| VIII Idempotency | Pass: one research at a time; one image request per niche at a time, none once an image exists |
| IX Data | Pass: new columns by migration; the web role only reads |
| XI Tests, XII Web app | Pass: the web app calls `ui-` webhooks only; the image route serves a file under `/work` |

Re-checked after design: unchanged.

## Design

See [research.md](research.md) for the decisions, [data-model.md](data-model.md) for the schema and
[contracts/niche-research.md](contracts/niche-research.md) for the action, workflow and route contracts.

## Project Structure

- `db/migrations/…_custom_niches.sql`
- `prompts/niche/research_one.v1.md`, `evaluate.v3.md` and schema, `image.v1.md`
- `workflows/main/main-niche-discovery.json` (changed), `main-niche-image.json` (new)
- `workflows/ui/ui-review-decision.json` (changed)
- `web/src/app/niches/` (form, advice, image), `web/src/app/api/niches/[id]/image/route.ts`,
  `web/src/server/{schemas.ts,queries/niches.ts}`

## Complexity Tracking

None. `ui-review-decision` has 40 nodes and `check_workflows.py` (W003) refuses more, so the new actions reuse
its nodes: `research_niche` goes through the discovery route, and the image start (approval or
`generate_niche_image`) through the node chain that starts `main-niche-names`, with the workflow ID taken from
the item.

## Risks

- The image lives in the `work` volume only, not in Drive or the backups. A lost image can be made again.
- The meaning check can reject a typed niche as the same as a known one. The page shows which.
