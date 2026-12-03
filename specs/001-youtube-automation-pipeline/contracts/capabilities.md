# Capability Workflow Contracts

Called with n8n Execute Workflow by stage workflows. Each capability picks the provider from
`provider_configs` (`capability`, `route`, channel override), calls `budget_reserve` before and
`budget_settle` after every paid request, and returns the common envelope. Provider names never
appear in stage inputs.

## Common input fields

| Field | Type | Notes |
| ----- | ---- | ----- |
| `channel_id` | int | required (`_global` channel for discovery) |
| `video_id` | int or null | null only for discovery |
| `stage_run_id` | int or null | links cost entries to the attempt |
| `route` | string | configuration route, e.g. `script_write` |
| `dry_run` | boolean | forces the `mock` provider |

## Common output envelope

```json
{
  "ok": true,
  "result": {},
  "provider": "anthropic",
  "model": "claude-opus-5-5",
  "usage": { "input_mtok": 0.0123, "output_mtok": 0.0031, "web_search_1k": 0.003 },
  "cost": { "estimated_usd": 0.1120, "actual_usd": 0.1094, "is_estimated_actual": false, "cost_entry_ids": [812] },
  "prompt_version": "script_write.v3",
  "error": null
}
```

On failure `ok` is false, `result` is null, and `error` is the normalized error object from
[stage-workflow.schema.json](stage-workflow.schema.json). Budget refusals return
`budget_exceeded_*` with `retryable: false`.

## `cap-llm`

Input: `prompt_name`, `variables` (object), `output_schema` (JSON schema or null), optional
`max_output_tokens`.
Result: `{ "json": {...} | null, "text": "..." | null, "stop_reason": "end_turn" }`.
Rules: Messages API, `anthropic-version: 2026-10-21`; structured output via `output_config.format`
when a schema is given; effort and model from config params; server-side refusal fallback enabled;
`stop_reason: "refusal"` after fallback → `provider_refused` (not retryable); `max_tokens` stop →
one retry with a higher limit, then `invalid_output`.

## `cap-web-research`

Input: `prompt_name`, `variables`, `max_searches`, optional `allowed_domains` / `blocked_domains`.
Result:

```json
{
  "notes": "free-text findings with citations",
  "sources": [
    { "id": "s1", "url": "https://…", "title": "…", "page_age": "…", "domain": "example.org" }
  ],
  "search_count": 4
}
```

Rules: server tool `web_search_20260209` with `max_uses`; sources taken from
`web_search_tool_result` blocks, de-duplicated by URL; `pause_turn` continued automatically;
web-search errors arrive inside result blocks and map to `provider_error` (retryable when the
error code is transient).

## `cap-image`

Input: `prompt`, `negative_prompt` (optional), `aspect_ratio` (`9:16`, `16:9`), `width`,
`height`, `style` (channel style tokens), `output_path` (under `/work`).
Result: `{ "path": "/work/…/images/scene-04.png", "width": 1080, "height": 1920 }`.
Units: `image` × count.

## `cap-video-clip`

Two operations, because clips are asynchronous.

- `submit`: `image_path`, `prompt`, `duration_s` (≤ configured max), `aspect_ratio` →
  `{ "job_id": "…", "poll_after_seconds": 30 }`; budget reserved at submit.
- `poll`: `job_id`, `output_path` → `{ "status": "queued|running|done|failed", "path": "…" }`;
  settles cost on `done`, releases or keeps the charge on `failed` per provider rules.

Units: `video_second` × seconds.

## `cap-tts`

Input: `text`, `voice` (from channel), `speed` (default 1.0), `previous_text`, `next_text`,
`output_path`.
Result:

```json
{
  "path": "/work/…/audio/scene-04.mp3",
  "alignment_path": "/work/…/audio/scene-04.alignment.json",
  "duration_ms": 8420,
  "characters": 512
}
```

Units: `tts_1k_chars` × characters / 1000.

## Mock provider (all capabilities)

Returns fixture files from `/data/fixtures/<capability>/` (copied to the requested path), fixed
usage, and zero cost; honours the same output schema so stages cannot tell the difference. Fixture
audio and alignments have known durations so caption and render checks are deterministic.
