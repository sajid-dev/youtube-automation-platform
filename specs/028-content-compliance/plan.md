# Implementation Plan: Content Compliance and Safety Checks

**Feature ID**: 028 · **Spec**: [spec.md](spec.md) · Shared architecture: [foundation plan](../000-platform-foundation/plan.md)

## Summary

A new production stage, `compliance`, runs between `validate` and `package`. It judges the text, links, thumbnails
and video frames against YouTube's rules. Nothing can be overridden: a finding sends the video back to the stage
that made the content, the AI fixes it and the check runs again, up to `compliance_fix_limit` rounds. After that the
video fails. Approval, upload and publishing refuse a video without a passing check of the current files.

## Technical Context

SQL (PostgreSQL, dbmate), n8n workflow JSON from `scripts/wfgen/`, Python (FastAPI, FFmpeg) in `renderer/`,
Next.js in `web/`. Existing `cap-llm`, `int-budget`, stage send-back. Judge: Claude (`claude-haiku-5-5`), no new
credential, dependency or container. Tests: pytest (db, e2e, renderer, web) against mocks.

**Scale**: at most 160 frames and 2 thumbnails a check, about $0.01; capped at $0.10 a video.

## Constitution Check

| Principle | Result |
| --------- | ------ |
| I Workflows | Pass: its own stage workflow; FFmpeg work stays in the renderer |
| II, VI Integrations, AI providers | Pass: image input is added to `cap-llm`; the prompt is versioned; mock fixtures |
| III Credentials | Pass: none added |
| IV Isolation | Pass: results and costs carry the video and channel |
| V Approval | Pass: the gate is added to the decision and upload checks; approval stays manual |
| VII Budget | Pass: pre-flight through `int-budget` with a per-video compliance cap |
| VIII Idempotency | Pass: an ordinary stage with bounded fix rounds |
| IX Data | Pass: new table by migration; the web role only reads |
| XI Tests, XII Web app | Pass: tests below; the web app only reads results |

Re-checked after design: unchanged. This changes the approval gate and upload, so the Operator reviews it before
production import (constitution, quality gate 5).

## Design

[research.md](research.md) holds the decisions, [data-model.md](data-model.md) the schema and
[contracts/compliance.md](contracts/compliance.md) the stage, renderer, capability and web contracts.

## Project Structure

- `db/migrations/…_compliance_stage.sql` (enum value only), `…_compliance.sql`
- `prompts/compliance/youtube.v1.md` and schema; new versions of `metadata/write` and `thumbnail/text` with
  `{{feedback}}`; `fixtures/llm/compliance/youtube.json` and `--fail.json`
- `scripts/wfgen/compliance.py` → `workflows/stage/stage-compliance.json`
- `workflows/cap/cap-llm.json` (image input, edited directly)
- `scripts/wfgen/stages_m4a.py`, `stages_m4c.py`: read the fix feedback; `voiceover` and `thumbnail` reuse on a redo
- `renderer/app/frames.py` and `POST /contact-sheets` in `main.py`
- `web/src/lib/progress.ts`, a compliance panel on `review/videos/[id]` and `videos/[id]`, its query
- `specs/000-platform-foundation/contracts/stage-workflow.schema.json` (stage enum)

## Complexity Tracking

None.

## Risks

- A sampled check can miss something shown for less than the sampling interval (about 4 s on a 10-minute video).
- The judge can be wrong both ways. With no override, a false positive that survives the fix rounds ends the video;
  Retry gives it new rounds, Abandon drops it.
- A script fix makes a new storyboard, which waits for story approval again (FR-1722) before production goes on.
- Videos already waiting for review or approved, but not uploaded, are sent back to be checked and lose their
  approval.
