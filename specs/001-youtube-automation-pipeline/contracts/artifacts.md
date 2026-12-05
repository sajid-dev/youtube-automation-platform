# Production Artifact Contracts (files stored in Google Drive)

Every file below lives in the video's folder unless stated. JSON files carry `schema_version`
(starting at 1) so later changes are detectable.

## `research_sources.json`

```json
{
  "schema_version": 1,
  "video_id": 123,
  "topic": "Why bread browns: the Maillard reaction",
  "sources": [
    { "id": "s1", "url": "https://…", "title": "…", "domain": "…", "retrieved_at": "2026-12-03T06:12:00Z" }
  ],
  "independent_domains": 3
}
```

Rule: `independent_domains` ≥ 2 (BR-104).

## `script.md`

Markdown with a front-matter block (`video_id`, `format`, `word_count`, `prompt_version`,
`check_status`), the hook, then sections. Every factual sentence ends with source markers such as
`[s1]`.

## `storyboard.json`

```json
{
  "schema_version": 1,
  "video_id": 123,
  "format": "short",
  "style": { "palette": ["#…"], "look": "…" },
  "scenes": [
    {
      "scene_no": 1,
      "narration": "…",
      "planned_duration_ms": 4000,
      "visual_type": "clip",
      "visual_prompt": "…",
      "motion": "zoom_in",
      "onscreen_text": null,
      "shot": { "framing": "close-up", "transition": "fade" }
    }
  ]
}
```

Rules: narration of all scenes concatenated equals the checked script text; clip scenes ≤ format
clip limit.

## `metadata.json`

```json
{
  "schema_version": 1,
  "title": "≤ 100 characters",
  "description": "≤ 5000 characters, includes source credits",
  "tags": ["…"],
  "hashtags": ["#Shorts"],
  "category_id": "27",
  "default_language": "en",
  "made_for_kids": false,
  "contains_synthetic_media": true
}
```

Rules: tags total ≤ 500 characters; Shorts include `#Shorts`; `made_for_kids` copied from the
channel; `contains_synthetic_media` default true, final value from the approval.

## `captions.json`

```json
{ "schema_version": 1, "duration_ms": 52340, "cues": [
  { "start_ms": 0, "end_ms": 1450, "text": "Why does bread", "words": [
    { "w": "Why", "start_ms": 0, "end_ms": 210 }
  ] }
] }
```

## `quality_report.json`

```json
{
  "schema_version": 1,
  "video_id": 123,
  "passed": true,
  "checked_at": "…",
  "checks": [
    { "name": "dimensions", "passed": true, "expected": "1080x1920", "actual": "1080x1920" },
    { "name": "duration", "passed": true, "expected": "30000-60000 ms", "actual": 52340 },
    { "name": "audio_present", "passed": true },
    { "name": "av_length_match", "passed": true, "tolerance_ms": 500, "actual": 40 },
    { "name": "caption_timing", "passed": true, "tolerance_ms": 300, "actual": 0 },
    { "name": "artifacts_complete", "passed": true, "missing": [] },
    { "name": "script_check", "passed": true },
    { "name": "sources", "passed": true, "independent_domains": 3 },
    { "name": "metadata_limits", "passed": true },
    { "name": "duplicate_topic", "passed": true, "max_similarity": 0.21 },
    { "name": "policy_flags", "passed": true, "flags": [] }
  ],
  "auto_fix_attempted": false
}
```

## `cost_report.json`

```json
{
  "schema_version": 1,
  "video_id": 123,
  "channel": "cooking-science",
  "format": "short",
  "cap_usd": 5.0,
  "total_usd": 3.4120,
  "by_stage": { "script_write": 0.21 },
  "by_provider": { "anthropic": 0.55, "fal": 2.10, "elevenlabs": 0.76 },
  "entries": [
    { "id": 812, "stage": "script_write", "attempt": 1, "provider": "anthropic", "model": "claude-opus-5-5", "usd": 0.1094, "estimated": false }
  ]
}
```

Rule: `total_usd` equals the sum of `entries[].usd` and of the database ledger to the cent (AC-1402).

## `manifest.json` (channel folder, per date)

`schema_version`, `channel`, `date`, `videos[]` with `sequence_no`, `format`, `title`, `status`,
`drive_folder_id`, `youtube_url`, `cost_usd`, `updated_at`.

## `Daily-Summaries/YYYY-MM-DD.json` (global)

`schema_version`, `date`, `timezone`, `planned`, `produced`, `skipped` (with reasons), `failed`,
`awaiting_review`, `published`, `spend_usd` (total, by provider, model, channel, video),
`daily_cap_usd`, `avg_cost_7d_usd`, `warnings[]`.

## `intermediate/`

Render inputs that are not deliverables: `render_spec.json` (the job sent to the renderer) and,
for Shorts, `captions.ass` (burn-in subtitles). Renderer scratch under `/work/.../intermediate/render/`
(segments, temporary files) is never uploaded and is deleted after packaging (spec FR-906).
