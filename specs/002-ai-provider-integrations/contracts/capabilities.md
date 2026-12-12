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
| `run_key` | string or null | the run outside a video (`nd-…`, `cn-…`); recorded on the cost entry (FR-1412) |
| `step` | string or null | what the call is for, recorded on the cost entry; cap-llm uses `prompt_name` when not given |

Each capability passes `run_key`, `route` and `step` with its `int-budget` reservation; `cap-web-research`
passes `run_key` on to its extraction call.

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
[stage-workflow.schema.json](../../000-platform-foundation/contracts/stage-workflow.schema.json). Budget refusals return
`budget_exceeded_*` with `retryable: false`.

## `cap-llm`

Input: `prompt_name`, `variables` (object), `output_schema` (JSON schema or null), optional
`max_output_tokens`.
Result: `{ "json": {...} | null, "text": "..." | null, "stop_reason": "end_turn" }`.
Rules: Messages API, `anthropic-version: 2026-10-21`; structured output via `output_config.format`
when a schema is given; effort and model from config params; server-side refusal fallback off unless
the route's config names an approved fallback model with pricing (research R6); usage settled
against the model the response reports; `stop_reason: "refusal"` → `provider_refused` (not retryable); `max_tokens` stop →
one retry with a higher limit, then `invalid_output`.

Implementation (Milestone 3, `workflows/cap/cap-llm.json`): also accepts `mock_variant` and
`limit_usd` (a run's own cap, `budget_exceeded_run`). `prompt_version` is `area/name.vN`. Mock
provider: the response comes from `fixtures/llm/<area>/<name>[--<variant>].json` (`{stop_reason,
usage, json | text}`; `settings.mock_llm` can name the variant per prompt) through the same budget,
retry and parsing nodes; a missing fixture → `mock_fixture_missing`. The server-side refusal
fallback is not implemented (off by default per research R6; enabling it needs the beta to be
verified at setup with a real key). The live Anthropic call has not been exercised (no key in this
environment; docs/runbooks/provider-keys.md). Milestone 4 adds `mock_fallback_variant`: the variant used
when neither `mock_variant` nor `settings.mock_llm` names one (the script and storyboard stages pass the
video format, so the mock reads `script/write--short` or `--long`).

## `cap-web-research`

Input: `prompt_name`, `variables`, `max_searches`, optional `allowed_domains` / `blocked_domains`,
optional `known_sources` (2026-12-07, FR-112: at most 20 `{url, title}` pages of earlier research
that the prompt offers for reuse).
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

Implementation (Milestone 3, `workflows/cap/cap-web-research.json`): `max_searches` (else the
config's `params.max_uses`, else 5; at most 20) becomes `max_uses`; up to 5 `pause_turn`
continuations; source domains have `www.` removed; search errors become `warnings` and only fail the
call when no source was found. Optional extraction: `extract_prompt` (with `extract_variables`, plus
`notes` and `sources`) runs `cap-llm` on the notes and returns `result.extracted`. Result also has
`warnings` and `extracted`. Known sources are numbered `k1`.. and added to the extraction's source
list; `result.sources` then also holds the ones the extraction cites (any `k<n>` string in its
JSON), marked `reused: true` (uncited ones are left out, and without an extraction none is kept); a
call with known sources does not fail for finding no new source. The extraction runs on
`extract_route` (`extract`: Claude Haiku 5.5, low effort, 8,000 output tokens, FR-1410). The
default route's model is Claude Sonnet 5.5 (migration `20261207000023`). Units include `web_search_1k`. Mock fixtures:
`fixtures/web_research/<area>/<name>[--<variant>].json` (`{stop_reason, usage, notes, results}` or
`{turns: [...]}`; `settings.mock_web_research` names a variant per prompt). The live call has not
been exercised.

## `int-youtube-research` (public YouTube data, API key)

Input: `query` (1–200 characters), `max_results` (1–25, default 10), optional `published_after`
(RFC 3339), `region_code`, `relevance_language`, `mock_variant`. Charges `search.list` with
`quota_charge()`, then `videos.list` + `channels.list` together. Result: `{items: [{video_id, title,
channel_id, channel_title, published_at, view_count, like_count, comment_count,
channel_subscriber_count}], partial, partial_reason, quota_units}`. When the search itself does not
fit the quota → `quota_exhausted` (not retryable until `resets_at`); when only the statistics do not
fit, the items are returned with null statistics and `partial: true`, `partial_reason:
"quota_exhausted"` (FR-110). Credential `youtube-api-key` (query auth `key`, created as an empty
placeholder by `scripts/setup-credentials.sh`). Mock: `fixtures/youtube_research/search[--variant].json`.
The live call has not been exercised.

## `cap-image`

Input: `prompt`, `negative_prompt` (optional), `aspect_ratio` (`9:16`, `16:9`), `width`,
`height`, `style` (channel style tokens), `output_path` (under `/work`).
Result: `{ "path": "/work/…/images/scene-04.png", "width": 1080, "height": 1920 }`.
Units: `image` × count.

Implementation (Milestone 4, `workflows/cap/cap-image.json`): one image per call; result adds `bytes` and
`sha256` (from the renderer probe). Provider row `capability = image`: fal.ai synchronous endpoint
`https://fal.run/<model>` with credential `fal-api`, request `{prompt (style first), image_size {width,
height}, num_images 1, output_format png, enable_safety_checker true, negative_prompt?}` plus
`params.request`; the image at `images[0].url` is downloaded at once; a flagged NSFW result →
`provider_refused`. Failures after the reservation release it. Usability (decodes, size, not blank) is
checked by the caller through the renderer's `/image-check`. **The live fal.ai call is unverified.**

## `cap-video-clip`

Two operations, because clips are asynchronous.

- `submit`: `image_path`, `prompt`, `duration_s` (≤ configured max), `aspect_ratio` →
  `{ "job_id": "…", "poll_after_seconds": 30 }`; budget reserved at submit.
- `poll`: `job_id`, `output_path` → `{ "status": "queued|running|done|failed", "path": "…" }`;
  settles cost on `done`, releases or keeps the charge on `failed` per provider rules.

Units: `video_second` × seconds.

Implementation (Milestone 4, `workflows/cap/cap-video-clip.json`): `job_id` is an opaque JSON string that
carries the reservation, provider, model, aspect and length, and for fal.ai the queue's own `status_url`
and `response_url` (queue `https://queue.fal.run/<model>`, image sent as a data URI). Poll returns
`running` while the queue reports anything but `COMPLETED` (a failed status request also counts as
running); `COMPLETED` with an error or without `video.url` → `failed` with the reservation released
(assumes fal.ai charges only delivered results; to confirm at setup). Done clips are downloaded,
probed (`duration_ms`, `width`, `height`, `bytes` in the result) and settled. **The live fal.ai calls are
unverified.**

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

Implementation (Milestone 4, `workflows/cap/cap-tts.json`): ElevenLabs `POST /v1/text-to-speech/<voice_id>/
with-timestamps?output_format=<params.output_format | mp3_44100_128>` with credential `elevenlabs-api`,
body `{text, model_id, voice_settings {...voice.settings, speed}, previous_text?, next_text?}`; the audio
(`audio_base64`) and `alignment` (characters with start and end seconds) are written to `output_path` and
`alignment_path`. Checked before anything is reserved: `text_too_long` (over `params.max_chars`, default
5000), `voice_not_configured` (live provider without `voice.voice_id`), speed 0.5-2. Duration comes from
the renderer probe. **The live ElevenLabs call is unverified.**

## `int-renderer` (Milestone 4)

`workflows/int/int-renderer.json`, input `{operation, ...request}`: `workdir`, `probe`, `image_check`,
`audio_concat`, `captions`, `thumbnail` (synchronous, 120 s), `submit_job` / `get_job` (render jobs,
Milestone 5; a repeated `idempotency_key` returns the existing job as a success) and `remove_scratch`
(Milestone 5, `POST /scratch/remove`). Returns `{ok, result, error}`; renderer errors keep their `code` and
`retryable` flag ([renderer-api.yaml](../../010-rendering-and-quality/contracts/renderer-api.yaml)); no answer → `renderer_unavailable` (retryable).
A failed job is a successful `get_job` call whose `result.status` is `failed` and `result.error` holds the
job's error; `stage-render` turns that into the stage error, and an unknown job ID (`not_found`) into
`render_job_lost` (retryable: the job is submitted again).

## `int-manifest` (Milestone 5)

`workflows/int/int-manifest.json`, input `{channel_id, date}`: writes `channel_manifest(channel_id, date)`
to `/work/<slug>/<date>/manifest.json` and stores it with `int-drive-file` `store_channel_file` into
`Daily-Production/<date>`, replacing the earlier Drive file. Returns `{ok, drive_file_id, videos (count),
error}`. Called by `stage-package` and `ops-daily-summary`.

## `int-youtube` operations and publishing helpers (Milestone 6)

`int-youtube` accepts `channel_check`, `api_request`, `upload_video`, `upload_captions`
(`file_path`, `request {videoId, language, name}`) and `set_thumbnail` (`file_path`,
`request {videoId}`), each charged to its `method_name` quota. The channel adapter template
implements captions as a resumable upload and the thumbnail as a media upload.

| Workflow | Input → output |
| -------- | -------------- |
| `int-local-asset` | `{channel_id, video_id, relative_path, sha256}` → `{ok, local_path, sha256, downloaded, error}`; restores the file from Drive when missing or different; `file_changed` if the Drive copy differs too |
| `int-youtube-find-upload` | `{channel_id, title, since, duration_ms}` → `{ok, found, youtube_video_id, error}`; private, same title, after the upload intent, duration within 1 s; `upload_unverified` (retryable) while a candidate has no duration |
| `int-youtube-extras` | captions and thumbnail of an uploaded video → `{ok, captions_uploaded, thumbnail_applied, thumbnail_error, error, retry_after}`; a thumbnail refusal is tolerated for Shorts |

The mock adapter keeps uploaded videos in `settings.mock_youtube_state` and answers `channels.list`,
`playlistItems.list`, `videos.list` and `videos.update` from it. Failure variants in
`settings.mock_youtube`: `upload` (`fail`, `crash_after_create`), `processing` (`pending`,
`failed`), `captions`, `thumbnail`, `privacy` (`fail`). **No live YouTube call has been made.**

## Reliability additions (Milestone 7)

- Every capability picks its configuration with `provider_config_for(capability, input)`: the active
  row, or its `fallback_for` row when the video was switched to fallbacks after a budget refusal
  (tried once per video, then `budget_blocked`; BR-1403).
- `int-notify` accepts `resend`; failure kinds are de-duplicated (`notification_suppressed`), a
  budget block is notified once per video, and mail the server refuses is kept as
  `notification_undelivered` with its content for `ops-housekeeping`.
- `int-renderer` adds `disk` and `remove_workdir`.

## `int-brand-file` (T075, T082)

Input `{channel_id, kind: logo | font}` → `{ok, kind, path, sha256, note, error}`. Reads
`channels.branding.<kind>`, uses `/work/<slug>/brand/<file>` when its hash matches, otherwise
downloads it with `int-drive-file` `download_channel_file` (only files named in that channel's
branding, only into a `brand/` folder). `path` is null without a usable file (SVG logos cannot be
drawn). Used by `stage-thumbnail` (logo, font) and `stage-render` (logo).

## `cap-embed` (2026-12-06)

Input `{channel_id, video_id?, stage_run_id?, texts (1–64, ≤ 8,000 characters each), input_type?
(document | query), route?, dry_run?}` → `{ok, result {embeddings, dimensions: 1024, tokens},
provider, model, usage {embed_mtok}, cost, error}`. Reserved and settled through `int-budget`.
Providers (Anthropic offers no embedding model, so there is no Claude option):
- `mock`: deterministic hashed words.
- `voyage`: `POST <params.endpoint>/embeddings` with `{input, model, input_type, output_dimension: 1024,
  truncation: true}`, credential `voyage-api`. `params.endpoint` is `https://ai.mongodb.com/v1` (default,
  Atlas model API keys) or `https://api.voyageai.com/v1` (older Voyage platform keys); any other value is
  `invalid_config`.
- `openai`: `POST https://api.openai.com/v1/embeddings` with `{input, model, dimensions: 1024,
  encoding_format: "float"}`, credential `openai-api`. The model must be a `text-embedding-3` model
  (older models do not accept `dimensions`).

Both live providers answer `data[] {embedding, index}` and `usage.total_tokens`. Errors:
`provider_not_configured`, `provider_not_supported`, `invalid_config` (dimension other than 1024, model
still `set-at-setup`, unsupported model or endpoint; checked before the budget reservation),
`invalid_output`, the usual HTTP mapping. **The live Voyage AI and OpenAI calls are unverified.**
`stage-topic-select` uses it for the meaning check, compares only with topics whose `embedding_model`
is the model that answered, and skips the check (`semantic_check: "skipped: <code>"`) when it fails.

## Mock provider (all capabilities)

Returns fixture files from `/data/fixtures/<capability>/` (copied to the requested path), fixed
usage, and zero cost; honours the same output schema so stages cannot tell the difference. Fixture
audio and alignments have known durations so caption and render checks are deterministic.

Any provider whose name starts with `mock` takes the mock path (so a second mock row, e.g. `mock_alt`
with its own price, tests a per-channel provider switch). Media failure variants come from the call's
`mock_variant` or `settings.mock_media` (`image`: `blank`, `refuse`; `video_clip`: `refuse`, `fail`,
`pending`, `fail_scene_NN`; `tts`: `slow`, `very_slow`); the mock voice picks the tone nearest to
14 characters per second times the speed and spreads the characters evenly over it
([fixtures/README.md](../../../fixtures/README.md)).
