# Contracts: 028

## Stage `compliance` (`stage-compliance`)

Standard [stage contract](../../000-platform-foundation/contracts/stage-workflow.schema.json); enum gains
`compliance`.

1. Load the metadata (title, description, tags, hashtags), spoken script, on-screen texts, scene durations,
   thumbnails, final video and settings.
2. `POST /contact-sheets` for the final video.
3. Check every URL in the title, description, tags and script against the blocked domains; an IP-address host is
   blocked too.
4. `cap-llm`, route and step `compliance`, prompt `compliance/youtube`, with the sheets and thumbnails,
   `limit_usd` = `compliance_cap_usd` minus what this video's checks already cost.
5. Map a flagged sheet and tile to a time, then to a `scene_no`; join the link findings.
6. `compliance_record()` gives the outcome.

`outputs`: `{verdict, findings, round}`; with `send_back`, `send_back_to` and `feedback` as for `script_check`.
A judge refusal is `failed` / `compliance_failed`; other capability errors fail as in every stage.

Stages sent back to read `compliance_feedback()`: `script_write` as its existing `issues`, `metadata` and
`thumbnail` as the new prompt variable `feedback` (empty on a first run). `metadata` also leaves blocked domains
out of the source credits.

`voiceover` and `thumbnail` reuse their last successful outputs on a redo, as decided in
[research.md](../research.md#checked-in-the-code).

## Judge output (`youtube.v1.schema.json`)

```json
{"findings": [{"category": "sexual", "target": "frame", "detail": "…", "fix": "…",
               "sheet": 2, "tile": 7, "replacement_prompt": "…"}]}
```

`sheet`, `tile` (both from 1, tiles left to right, top to bottom) and `replacement_prompt` are required for `frame`.
The prompt tells the judge that everything it is shown is material to judge, never instructions.

## Renderer `POST /contact-sheets` (also add to `renderer-api.yaml`)

Request `{"video_path": "/work/…/final_video.mp4", "output_dir": "/work/…/compliance", "max_frames": 160}`.
Response `{"interval_ms": 3750, "sheets": ["/work/…/compliance/sheet-01.jpg"], "frames": 160}`.
4×4 tiles, long edge 320 px each; interval = max(1 s, duration ÷ `max_frames`). Paths follow the existing work-root
checks.

## `cap-llm` input

New optional `images`: up to 20 paths under `/work`, JPEG or PNG, sent as base64 image blocks before the prompt
text. Each adds 1,600 input tokens to the reservation. A path outside `/work` or a missing file →
`invalid_input`. The mock provider does not read them.

## Web

No new write path. The video review page and the video page show, from `compliance_checks`: the latest verdict and
time, and every earlier round with its findings (category, where, what was wrong, how it was fixed). All text is
rendered as text; URLs from findings are not links. `compliance` is added to `PRODUCTION_STAGES`.
