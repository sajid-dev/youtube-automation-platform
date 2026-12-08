# Provider prices and quotas

The stack refuses any paid call whose price is missing (`pricing_missing`). Seeds contain only zero
prices for the `mock` provider. **Prices are never hardcoded and none are given here**: read them
from each provider's current price page.

## How to enter a price

Web application → **Settings → Providers, prices and quotas → Prices**: provider, model (exactly as
in the provider configuration), unit, USD per unit, start date → **Add price**. Rows are only added:
a price change is a new row with a later date, so earlier costs keep their price. The next paid step
uses the newest row whose date is not in the future.

SQL fallback:

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES ('<provider>', '<model>', '<unit>', <usd>, CURRENT_DATE);"
```

## Units by provider

| Provider | Used for | Units to price | Where to read the price |
| -------- | -------- | -------------- | ----------------------- |
| `anthropic` | text and web research | `input_mtok`, `output_mtok`, `cache_read_mtok`, `cache_write_mtok` (USD per million tokens), `web_search_1k` (USD per 1,000 searches) | Anthropic pricing page / Console |
| `fal` | images | `image` (USD per image), one row per image model | the model's page on fal.ai |
| `fal` | video clips | `video_second` (USD per second of clip), one row per clip model | the model's page on fal.ai |
| `elevenlabs` | voiceover | `tts_1k_chars` (USD per 1,000 characters) | your ElevenLabs plan |
| `voyage` | embeddings (optional) | `embed_mtok` (USD per million tokens) | Voyage AI pricing page (MongoDB Atlas) |
| `openai` | embeddings (optional, instead of `voyage`) | `embed_mtok` (USD per million tokens) | OpenAI pricing page |

Credentials and model selection: [provider-keys.md](provider-keys.md).

## Budgets that use these prices

Caps are on the **Settings** page: per video (`cap_per_video_usd`, no maximum; 100 when left empty), per day
(`daily_cap_usd`, no maximum; 100 when left empty), per channel (allocations, together at most the daily cap).
`estimated_cost_usd` decides whether a planned video may start at all.

A **fallback** is a second provider configuration saved with *active* false and *fallback for* set
to the configuration it replaces (same capability). When a video does not fit its cap, the day or the
channel allocation, it is retried once with the fallbacks before it is blocked. Only configurations
you enter this way are ever used.

## YouTube quota numbers

YouTube is not billed per call but limited per day, in three buckets: `youtube_upload`
(`videos.insert`, 100 calls), `youtube_search` (`search.list`, 100 calls) and `youtube_default`
(every other method, 10,000 units). In Google Cloud Console → APIs & Services → YouTube Data API v3
→ Quotas, read your project's limits, and check the per-method costs at
<https://developers.google.com/youtube/v3/determine_quota_cost>. Enter any difference on the
Providers page under **Quotas** and set *confirmed* to true. Unconfirmed rows hold the defaults
described in [channel-onboarding.md](channel-onboarding.md) "YouTube quota numbers".
