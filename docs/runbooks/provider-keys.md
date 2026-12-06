# AI provider and YouTube research keys (Milestones 3 and 4)

What the Operator sets up before niche discovery, topic selection and research can run against real
services. Until then the stack works only in mock mode (the test stack, or `dry_run`).

> **Status: not verified live.** The workflows below were built against the provider documentation
> and tested only with mock providers (`scripts/run-tests.sh`). No Anthropic, YouTube Data API, fal.ai
> or ElevenLabs call has been made from this installation. Do the checks in "First live check" and record the result
> in the table at the end before relying on it.

## 1. Anthropic API key (credential `anthropic-api`)

Used by `cap-llm` and `cap-web-research` (Claude Messages API, `anthropic-version: 2026-10-21`,
default model `claude-opus-5-5`, research R6).

1. In the Anthropic Console create an API key for this installation (one key, not shared with other
   projects). Set a monthly spend limit in the Console as a second guard behind the stack's own caps.
2. Run `scripts/setup-credentials.sh` (once; it is safe to rerun). It creates an empty placeholder
   credential `anthropic-api` (Header Auth, header `x-api-key`) and never overwrites it.
3. n8n editor (<http://localhost:5678>) → Credentials → `anthropic-api` → paste the key as the
   header value → Save. The key lives only in n8n's encrypted credential store: never in `.env`,
   a workflow, a prompt, the database or the web application.
4. Web search: `cap-web-research` uses the server tool `web_search_20260209`. Web search must be
   enabled for the organization in the Console (Settings → Privacy / tools), otherwise research calls
   fail with a `provider_error` warning and no sources.

The server-side refusal fallback (research R6) is not implemented and stays off.

## 2. YouTube Data API key (credential `youtube-api-key`)

Used by `int-youtube-research` (public search, video and channel statistics) for niche discovery and
topic interest scores. This is an API key, separate from the per-channel OAuth credentials used for
uploads.

1. In the Google Cloud project from [channel-onboarding.md](channel-onboarding.md) step 1: APIs &
   Services → Credentials → Create credentials → API key. Restrict it: API restrictions → YouTube
   Data API v3 only; application restrictions → IP addresses (this Mac's public IP) if it is stable.
2. `scripts/setup-credentials.sh` creates the empty placeholder `youtube-api-key` (Query Auth,
   parameter `key`).
3. n8n editor → Credentials → `youtube-api-key` → paste the key → Save.
4. Quota: searches cost 100 units, statistics 1 unit per call, from the same daily bucket as uploads
   (`youtube_default`, 10,000 units by default). Confirm the numbers as in
   [channel-onboarding.md](channel-onboarding.md) "YouTube quota numbers". When the bucket is used up,
   discovery and topic selection continue with `partial` results (no statistics) and the search is
   refused with `quota_exhausted` until midnight Pacific time.

## 3. Prices (`provider_pricing`)

The stack refuses any paid call whose price is missing (`pricing_missing`, constitution VII). Seeds
contain only zero prices for the `mock` provider; real prices are entered by the Operator from the
provider's current price page (do not copy numbers from this repository).

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "
INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
  ('anthropic', 'claude-opus-5-5', 'input_mtok',       <USD per million input tokens>,  CURRENT_DATE),
  ('anthropic', 'claude-opus-5-5', 'output_mtok',      <USD per million output tokens>, CURRENT_DATE),
  ('anthropic', 'claude-opus-5-5', 'cache_read_mtok',  <USD>, CURRENT_DATE),
  ('anthropic', 'claude-opus-5-5', 'cache_write_mtok', <USD>, CURRENT_DATE),
  ('anthropic', 'claude-opus-5-5', 'web_search_1k',    <USD per 1,000 searches>, CURRENT_DATE);"
```

A price change is a new row with a later `effective_from`; old rows stay for history.

## 4. Images and clips: fal.ai (credential `fal-api`) — Milestone 4

Used by `cap-image` (synchronous `https://fal.run/<model>`) and `cap-video-clip` (queue
`https://queue.fal.run/<model>`, then the `status_url` / `response_url` the queue returns), research R7.

1. In the fal.ai dashboard create an API key for this installation and set a spending limit there.
2. `scripts/setup-credentials.sh` creates the placeholder `fal-api` (Header Auth, header
   `Authorization`). n8n editor → Credentials → `fal-api` → value `Key ` followed by the key → Save.
3. Choose the models and write them into the provider rows (they start inactive with model
   `set-at-setup`). Use the model IDs from fal.ai's model pages; this repository does not pick them:

   ```bash
   docker compose exec -T postgres psql -U ytauto -d ytauto -c "
   UPDATE provider_configs SET model = '<image model ID, e.g. a text-to-image endpoint>', is_active = true
    WHERE capability = 'image' AND provider = 'fal' AND channel_id IS NULL;
   UPDATE provider_configs SET model = '<image-to-video model ID>', is_active = true,
          params = '{\"poll_after_seconds\": 30}'
    WHERE capability = 'video_clip' AND provider = 'fal' AND channel_id IS NULL;"
   ```

   Check on the model page that the request fields the workflows send exist for that model:
   images `prompt`, `image_size {width, height}`, `num_images`, `output_format`, `enable_safety_checker`
   (`negative_prompt` when given); clips `prompt`, `image_url` (sent as a data URI), `duration` (seconds,
   as a string) and `aspect_ratio`. Model-specific extras go in `params.request` (merged into the body).
   If the model's result shape differs from `images[0].url` (images) or `video.url` (clips), the call
   fails with `invalid_output` / `provider_failed` and needs a workflow change.
4. Prices: one row per model, unit `image` (USD per image) and `video_second` (USD per second of clip).
5. Assumption to confirm: fal.ai charges only for delivered results, so a failed clip job's reservation
   is released (no charge recorded). If the invoice shows charges for failed jobs, record them by hand
   and tell the developer.

## 5. Voiceover: ElevenLabs (credential `elevenlabs-api`) — Milestone 4

Used by `cap-tts`: `POST https://api.elevenlabs.io/v1/text-to-speech/<voice_id>/with-timestamps`
(research R8), which returns the audio and a per-character alignment the captions are built from.

1. Create an API key in ElevenLabs (restrict it to text-to-speech if offered) and set a credit limit.
2. `scripts/setup-credentials.sh` creates `elevenlabs-api` (Header Auth, header `xi-api-key`); paste
   the key in the n8n editor.
3. Activate the provider row with the model you chose, and its character limit per request (the stage
   sends one scene at a time; a longer scene fails with `text_too_long` before any request):

   ```bash
   docker compose exec -T postgres psql -U ytauto -d ytauto -c "
   UPDATE provider_configs SET model = '<model ID, e.g. eleven_multilingual_v2>', is_active = true,
          params = '{\"max_chars\": <limit of that model>, \"output_format\": \"mp3_44100_128\"}'
    WHERE capability = 'tts' AND provider = 'elevenlabs' AND channel_id IS NULL;"
   ```

4. Each channel needs its voice (the web application has no field for it yet):

   ```bash
   docker compose exec -T postgres psql -U ytauto -d ytauto -c "
   UPDATE channels SET voice = '{\"voice_id\": \"<ID from the voice library>\",
                                \"settings\": {\"stability\": 0.5, \"similarity_boost\": 0.75}}'
    WHERE slug = '<channel slug>';"
   ```

   Without `voice_id` the voiceover fails with `voice_not_configured`, before anything is charged.
5. Price: unit `tts_1k_chars` (USD per 1,000 characters) for the model.
6. Length control: `settings.voice_speed_range` (default `[0.8, 1.2]`) bounds the speed the voiceover
   stage may use to bring a slightly long or short voiceover into the format's range; check the
   chosen model accepts `voice_settings.speed` in that range.

Brand logo and font: the files uploaded at onboarding (Drive `Brand/`) are used in thumbnails (logo
and font) and renders (logo, top right). Logos must be PNG or JPEG, fonts TTF or OTF. Colours come
from `branding.primary_color` / `accent_color` (hex `#RRGGBB`).

## 5b. Embeddings: Voyage AI or OpenAI — optional

Used by `cap-embed` so topic selection also rejects topics that mean the same as a recent one
(research R10). Without it, duplicate checks work on wording only, as before. Claude cannot do this
part: Anthropic offers no embedding model. Activate **one** of the two providers below.

**Voyage AI** (credential `voyage-api`)

1. Create a model API key in MongoDB Atlas (AI Model APIs) and set a spending limit there.
2. `scripts/setup-credentials.sh` creates `voyage-api` (Header Auth, header `Authorization`). n8n
   editor → Credentials → `voyage-api` → value `Bearer ` followed by the key → Save.
3. Web application → Settings → Providers, `embedding` / `voyage` row: set the model (for example
   `voyage-4`; it must support 1024 output dimensions) and *active* true. The request goes to
   `https://ai.mongodb.com/v1` (Atlas keys). For an older key from the Voyage AI platform add
   `"endpoint": "https://api.voyageai.com/v1"` to params.

**OpenAI** (credential `openai-api`)

1. Create an API key at OpenAI and set a usage limit there.
2. `scripts/setup-credentials.sh` creates `openai-api` (Header Auth, header `Authorization`). n8n
   editor → Credentials → `openai-api` → value `Bearer ` followed by the key → Save.
3. Settings → Providers, `embedding` / `openai` row: set the model to `text-embedding-3-small` or
   `text-embedding-3-large` (both are asked for 1024 dimensions) and *active* true.

Then, for either one:

- Add its price, unit `embed_mtok` (USD per million tokens), on the Providers page.
- Leave the other embedding row inactive. Vectors of different models are not comparable: after a
  switch, earlier topics are compared by wording only (the meaning check uses topics embedded with the
  active model).
- `semantic_similarity_threshold` (default 0.88) on the Settings page sets how close in meaning counts
  as a duplicate. Different models give different scores for the same pair, so check it after a switch.

**Not verified live**: no Voyage AI or OpenAI call has been made from this installation.

## 6. Schedules

- **Production tick** (`main-production-tick`, every 2 minutes): runs while
  `settings.scheduler_enabled` is `true` (the default; the test stack sets it `false`). It creates
  the day's plan after `daily_start_time` and advances videos. A video whose
  clip jobs are still running waits `settings.clip_poll_seconds` (default 30) between polls.
- **Niche discovery** runs when the Operator presses "Run niche discovery" on the Niches page. The
  weekly schedule in `main-niche-discovery` is disabled by default (FR-106); to use it, open the
  workflow in the n8n editor, enable the "Weekly schedule" node and publish. Re-importing the workflows
  (`scripts/stack.sh setup` after an update) disables it again; enable it once more afterwards. Each run stops at
  `settings.niche_discovery_cap_usd` (default 3 USD), charged to channel `_global`.

## 7. First live check

With the keys and prices in place, and `settings.timezone` / `operator_name` / `notify_email` set:

1. Niches page → Run niche discovery. Expected within a few minutes: an email "Niche discovery
   completed", 2–5 recommended niches each with five scores, pillars, at least three example topics
   and at least three evidence links; the run's cost on the Overview page is below the discovery cap.
2. Approve one niche, link and verify a channel (channel-onboarding.md), then on the channel page
   press "Produce a Short now". Within a few ticks the video shows every stage from `topic_select` to
   `review_request` succeeded and waits for your review.
3. Check the video's Drive folder: `research_sources.json` with at least two different domains,
   `script.md` (check_status passed), `storyboard.json`, `images/`, `video_clips/`, `audio/`,
   `voiceover.mp3`, the captions, `thumbnail.png` (and `thumbnail-9x16.png` for a Short) and
   `metadata.json`. Listen to the voiceover and look at three images before trusting the settings.

| Date | Check | Result | Notes |
| ---- | ----- | ------ | ----- |
| | Niche discovery with Anthropic + YouTube keys | not run | |
| | Topic selection and research for one video | not run | |
| | fal.ai image (one scene) | not run | |
| | fal.ai clip job submitted, polled, downloaded | not run | |
| | ElevenLabs voiceover with timestamps (one scene) | not run | |
| | One Short from script to metadata with live providers | not run | |
