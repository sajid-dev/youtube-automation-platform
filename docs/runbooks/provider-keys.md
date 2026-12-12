# AI provider and YouTube research keys (Milestones 3 and 4)

What the Operator sets up before niche discovery, stories and videos can run against real services. Until
then the stack works only in mock mode (the test stack, or `dry_run`). Keys are entered only in n8n
credentials. Models, prices and each channel's voice are set in the web application (**Settings →
Providers**), then videos are started on the **Stories** page.

> **What has run live** (as of 2026-12-09): Anthropic text and web research; ElevenLabs voiceover
> (`eleven_multilingual_v2`); fal.ai images (`fal-ai/nano-banana-pro`) and clips
> (`fal-ai/kling-video/o3/standard/image-to-video`). **Not** run live: ElevenLabs images and clips, Voyage
> AI and OpenAI embeddings.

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
4. Quota: searches have their own daily bucket (`youtube_search`, 100 calls); statistics cost 1 unit per
   call from `youtube_default` (10,000 units), which uploads also use. Confirm the numbers as in
   [channel-onboarding.md](channel-onboarding.md) "YouTube quota numbers". When the bucket is used up,
   discovery and topic selection continue with `partial` results (no statistics) and the search is
   refused with `quota_exhausted` until midnight Pacific time.

## 3. Prices (`provider_pricing`)

The stack refuses any paid call whose price is missing (`pricing_missing`, constitution VII). Seeds
contain only zero prices for the `mock` provider; real prices are entered by the Operator from the
provider's current price page (do not copy numbers from this repository).

Enter them on **Settings → Providers → Prices** ([provider-pricing.md](provider-pricing.md)); for Claude the
units are `input_mtok`, `output_mtok`, `cache_read_mtok`, `cache_write_mtok` and `web_search_1k`.

A price change is a new row with a later `effective_from`; old rows stay for history.

## 4. Images and clips: fal.ai (credential `fal-api`) — Milestone 4

Used by `cap-image` (synchronous `https://fal.run/<model>`) and `cap-video-clip` (queue
`https://queue.fal.run/<model>`, then the `status_url` / `response_url` the queue returns), research R7.

1. In the fal.ai dashboard create an API key for this installation (permission preset **API**), add credit
   and set a spending limit there.
2. Run this and paste the key when asked (it stays hidden):

   ```bash
   scripts/set-fal-key.sh
   ```

   It checks the key with fal.ai without generating anything and writes the credential `fal-api` (header
   `Authorization`, value `Key ` followed by the key). To do it by hand instead: n8n → Credentials →
   `fal-api`, **Name** `Authorization`, **Value** `Key fal_sk_…` (the word `Key`, a space, the whole key).
3. In the web application, **Settings → Providers → Images** and **Video**: pick the fal.ai configuration
   (add one under **Add a configuration** if the model is not listed), then **Use**. Models that have run
   with this pipeline:

   | Tab | Model | Params |
   | --- | ----- | ------ |
   | Images | `fal-ai/nano-banana-pro` | `{"request": {"resolution": "2K"}}` |
   | Video | `fal-ai/kling-video/o3/standard/image-to-video` | `{"request": {"generate_audio": false}}` |

   Another model must accept what the workflows send: images `prompt`, `image_size` and `aspect_ratio`,
   `num_images`, `output_format`; clips `prompt`, `image_url` (a data URI), `duration` (seconds as a plain
   string such as `"5"`) and `aspect_ratio`. fal.ai's Veo models do **not** fit: they want `"8s"`. The result
   must be `images[0].url` or `video.url`.
4. Prices: one per model, unit `image` (USD per image) and `video_second` (USD per second of clip).
5. Assumption to confirm: fal.ai charges only for delivered results, so a failed clip job's reservation
   is released (no charge recorded). If the invoice shows charges for failed jobs, record them by hand
   and tell the developer.

## 5. Voiceover: ElevenLabs (credential `elevenlabs-api`) — Milestone 4

Used by `cap-tts`: `POST https://api.elevenlabs.io/v1/text-to-speech/<voice_id>/with-timestamps`
(research R8), which returns the audio and a per-character alignment the captions are built from.

1. Create an API key in ElevenLabs with access to **Text to Speech** and set a credit limit. Voiceover works
   on plans below Pro; images and video through ElevenLabs do not (section 5a).
2. `scripts/setup-credentials.sh` creates `elevenlabs-api` (Header Auth, header `xi-api-key`); paste
   the key in the n8n editor.
3. **Settings → Providers → Audio**: on the ElevenLabs configuration set **Model** (for example
   `eleven_multilingual_v2`) and **Save**. Optional params: `max_chars` (default 5000; one scene is sent at a
   time) and `output_format` (default `mp3_44100_128`).
4. Each channel needs its voice: web application → Settings → Providers → **Audio** → **Voice per channel**,
   paste the voice ID from the ElevenLabs voice library and **Save**. Voice settings such as `stability` are
   set at channel registration (field **Voice settings (JSON)**).

   Without `voice_id` the voiceover fails with `voice_not_configured`, before anything is charged.
5. Price: unit `tts_1k_chars` (USD per 1,000 characters) for the model.
6. Length control: `settings.voice_speed_range` (default `[0.8, 1.2]`) bounds the speed the voiceover
   stage may use to bring a slightly long or short voiceover into the format's range; check the
   chosen model accepts `voice_settings.speed` in that range.

Brand logo and font: the files uploaded at onboarding (Drive `Brand/`) are used in thumbnails (logo
and font) and renders (logo, top right). Logos must be PNG or JPEG, fonts TTF or OTF. Colours come
from `branding.primary_color` / `accent_color` (hex `#RRGGBB`).

## 5a. Images and clips through ElevenLabs, and Nano Banana Pro — either provider

Scene images and AI clips can come from **fal.ai** (section 4) or **ElevenLabs** (its image and video API,
"Flows"). Images and clips are chosen separately, and a channel can use another provider than the default.
Google's **Nano Banana Pro** (Gemini 3 Pro Image) is offered by both. The migration adds these configurations,
all **off**:

| Capability | Provider | Model | Params |
| ---------- | -------- | ----- | ------ |
| image | `elevenlabs` | `gemini-3-pro-image` (Nano Banana Pro) | `{"request": {"resolution": "2K"}, "poll_seconds": 5, "timeout_ms": 180000}` |
| image | `fal` | `fal-ai/nano-banana-pro` | `{"request": {"resolution": "2K"}}` |
| video_clip | `elevenlabs` | `veo-3.1-fast-generate-001` | `{"request": {"generate_audio": false, "resolution": "720p"}, "durations": [4, 6, 8], "poll_after_seconds": 30}` |

**Switch provider:** web application → Settings → Providers → **Images** or **Video**, tick **Active** on the
configuration you want and **Save**. The configuration that was active for the same capability, route and
channel is turned off in the same save. To use another model, change **Model** (and **Params**) on the row:

- ElevenLabs image models: `gemini-3-pro-image` (Nano Banana Pro), `gemini-3.1-flash-image`,
  `gemini-2.5-flash-image`, `gpt-image-2`, `gpt-image-2.5-flare`, … (ByteDance Seedream needs ElevenLabs'
  approval for API use).
- ElevenLabs video models: `veo-3.1-fast-generate-001`, `veo-3.1-generate-001` (4, 6 or 8 seconds, 16:9 or
  9:16). Seedance needs ElevenLabs' approval for API use, and some models are not offered in every country.
- For one channel only: **Add a configuration** with **Channel #** set, **Active** ticked.

ElevenLabs set-up:

1. Plan: generating images or video through the API needs **Pro or above**. On a lower plan (for example
   Creator) the call fails with `402 paid_plan_required`: use fal.ai for images and clips instead (section 4).
2. The same `elevenlabs-api` credential is used. In ElevenLabs → Developers → API keys, give the key access to
   **image and video generation** as well as **Text to Speech** (the docs do not name the permission; it is
   the one for "Image & Video" / Flows), and keep its credit limit.
3. Prices: ElevenLabs charges credits and publishes no fixed price per model. Enter your own estimate in USD in
   Settings → Providers → Prices: unit `image` for the image model and `video_second` for the clip model (the
   provider is `elevenlabs`). Without a price the call is refused (`pricing_missing`).
4. Clip length: ElevenLabs makes whole model lengths, so a 5-second scene clip is ordered, reserved and
   charged as 6 seconds (the next length in `durations`); the render uses the part it needs.
5. Sound: clips are ordered without generated sound (`generate_audio: false`) because the voiceover is made
   separately; this also costs fewer credits. Set `"generate_audio": true` in `params.request` to change it.
6. Region: `params.base_url` may name a regional API host (`https://api.eu.residency.elevenlabs.io`, …); the
   default is `https://api.elevenlabs.io`.

How it works: `int-elevenlabs-flows` submits `POST /v1/flows/image` or `/v1/flows/video` (the clip's scene
image goes as an inline base64 `start_frame`) and asks `GET /v1/flows/<kind>/<id>` until the generation is
`completed` or `failed`; images are waited for inside `cap-image` (every `poll_seconds`, at most `timeout_ms`),
clips are polled by the production tick like fal.ai's. A `moderated` generation is `provider_refused`;
ElevenLabs charges nothing for failed generations, and the reservation is released.

Picture size: ElevenLabs and Nano Banana Pro take an aspect ratio, not a size, and return their own size and
format (for example 1376x768 JPEG at 16:9, 1K). `cap-image` therefore fits every new picture to the size the
scene or thumbnail needs (1920x1080 or 1080x1920) as PNG with the renderer's `image_fit` (scale to cover,
centre crop). fal.ai requests now also carry `aspect_ratio`, which aspect-ratio models such as
`fal-ai/nano-banana-pro` need; check on the model page that your model accepts it.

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

- Add its price, unit `embed_mtok` (USD per million tokens), under **Settings → Providers → Prices**.
- Leave the other embedding row inactive. Vectors of different models are not comparable: after a
  switch, earlier topics are compared by wording only (the meaning check uses topics embedded with the
  active model).
- `semantic_similarity_threshold` (default 0.88) on the Settings page sets how close in meaning counts
  as a duplicate. Different models give different scores for the same pair, so check it after a switch.

**Not verified live**: no Voyage AI or OpenAI call has been made from this installation.

## 6. Schedules

- **Production tick** (`main-production-tick`, every 2 minutes): runs while
  `settings.scheduler_enabled` is `true` (the default; the test stack sets it `false`) and advances stories
  and videos. It creates a daily plan after `daily_start_time` only while `settings.daily_plan_enabled` is
  `true` (default `false`: you create stories yourself). A video whose clip jobs are still running waits
  `settings.clip_poll_seconds` (default 30) between polls.
- **Niche discovery** runs when the Operator presses "Run niche discovery" on the Niches page. The
  weekly schedule in `main-niche-discovery` is disabled by default (FR-106); to use it, open the
  workflow in the n8n editor, enable the "Weekly schedule" node and publish. Re-importing the workflows
  (`scripts/stack.sh setup` after an update) disables it again; enable it once more afterwards. Each run stops at
  `settings.niche_discovery_cap_usd` (3 USD at installation; 100 if left empty), charged to channel `_global`.

## 7. First live check

With the keys and prices in place, and `settings.timezone` / `operator_name` / `notify_email` set:

1. Niches page → Run niche discovery. Expected within a few minutes: an email "Niche discovery
   completed", 2–5 recommended niches each with five scores, pillars, at least three example topics
   and at least three evidence links; the run's cost on the Overview page is below the discovery cap.
2. Approve one niche, link and verify a channel ([channel-onboarding.md](channel-onboarding.md)). On the
   **Stories** page create one Short story, read it when it waits for approval and press **Approve story**.
   The video is then made and waits for your review.
3. Check the video's Drive folder: `research_sources.json` with at least two different domains,
   `script.md` (check_status passed), `storyboard.json`, `images/`, `video_clips/`, `audio/`,
   `voiceover.mp3`, the captions, `thumbnail.png` (and `thumbnail-9x16.png` for a Short) and
   `metadata.json`. Listen to the voiceover and look at three images before trusting the settings.

| Date | Check | Result | Notes |
| ---- | ----- | ------ | ----- |
| | Niche discovery with Anthropic + YouTube keys | not recorded | |
| | One Short from story to review with live providers | not recorded | Listen to the voiceover, look at the images |
