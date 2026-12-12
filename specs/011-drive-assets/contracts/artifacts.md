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

Rule: `independent_domains` ≥ 2 (BR-104). A source reused from the channel's earlier research
(FR-112) has `"reused": true`; it is listed only when the new research cites it.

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
    { "name": "audio_present", "passed": true, "integrated_lufs": -14.4, "max_silence_ms": 0 },
    { "name": "av_length_match", "passed": true, "tolerance_ms": 500, "actual": 40, "voiceover_ms": 52300 },
    { "name": "plays_fully", "passed": true },
    { "name": "caption_timing", "passed": true, "tolerance_ms": 300, "actual": 0 },
    { "name": "artifacts_complete", "passed": true, "missing": [] },
    { "name": "script_check", "passed": true },
    { "name": "sources", "passed": true, "independent_domains": 3 },
    { "name": "metadata_limits", "passed": true, "title_chars": 49, "description_chars": 525, "tag_chars": 96 },
    { "name": "duplicate_topic", "passed": true, "max_similarity": 0.21, "threshold": 0.45 },
    { "name": "policy_flags", "passed": true, "flags": [] },
    { "name": "clip_limit", "passed": true, "limit": 2, "actual": 2 }
  ],
  "auto_fix_attempted": false,
  "final_video_sha256": "…"
}
```

Checks `dimensions`, `duration`, `audio_present`, `av_length_match` and `plays_fully` are the
technical checks: when only these fail on the first validation, the video goes back to `render`
once (`auto_fix_attempted` becomes true); any other failure, or a second technical failure, ends in
`quality_failed`. Thresholds come from the `quality_thresholds` setting (data-model.md).
`final_video_sha256` ties the report to the exact file reviewed.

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
  ],
  "open_reservations": 0
}
```

Rule: `total_usd` equals the sum of `entries[].usd` and of the database ledger (`videos.spent_usd`)
to the cent (AC-1402); `stage-package` fails with `cost_mismatch` otherwise and stores nothing.
The report is built by the database function `video_cost_report(video_id)`.

## `manifest.json` (channel folder, per date)

`schema_version`, `channel`, `date`, `generated_at`, `videos[]` with `video_id`, `sequence_no`,
`slot_number`, `format`, `title`, `status`, `reason`, `drive_folder_id`, `youtube_url`,
`publication_status`, `cost_usd`, `updated_at`. Built by `channel_manifest(channel_id, date)` and
written by `int-manifest` to `<channel>/Daily-Production/<date>/manifest.json`, replacing the same
Drive file. It is rewritten by `stage-package` for each video it packages and by
`ops-daily-summary` at the end of the day, so the status of a video is as of the last rewrite.

## `Daily-Summaries/YYYY-MM-DD.json` (global)

`schema_version`, `date`, `timezone`, `planned`, `produced`, `skipped` (with reasons), `failed`,
`awaiting_review`, `published`, `spend_usd` (total, by provider, model, channel, video),
`publications` (counts of `public`, `scheduled`, `private` reached that day; Milestone 6),
`daily_cap_usd`, `avg_cost_7d_usd`, `target_cost_usd`, `approval_rate_7d`, `warnings[]`. Built by
`daily_summary(date)`; written by `ops-daily-summary` (23:55 when the scheduler is enabled, or on
demand) to the `_global` folder `Daily-Summaries/`. A non-empty `warnings[]` (for example the
7-day average cost above the target) also sends a `cost_warning` notification.

## `intermediate/`

Render inputs that are not deliverables: `render_spec.json` (the job sent to the renderer) and,
for Shorts, `captions.ass` (burn-in subtitles). Renderer scratch under `/work/.../intermediate/render/`
(segments, temporary files) is never uploaded and is deleted after packaging (spec FR-906).
