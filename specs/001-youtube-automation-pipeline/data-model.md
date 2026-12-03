# Data Model: End-to-End AI YouTube Production and Publishing Automation

**Feature**: `001-youtube-automation-pipeline` | **Date**: 2026-12-02 | **Plan**: [plan.md](plan.md)

Database `ytauto` on PostgreSQL 17, separate from n8n's own `n8n` database. All schema changes are
dbmate migrations in `db/migrations/`. This document defines structure and rules; it is not
migration code.

## Conventions

- Primary keys: `bigint generated always as identity` named `id`, unless stated.
- Times: `timestamptz`, stored in UTC; dates that mean "production day" or "budget day" are `date`
  values computed in the configured timezone (`settings.timezone`).
- Money: `numeric(10,4)` in USD.
- Every table has `created_at timestamptz not null default now()`; mutable tables also have
  `updated_at` maintained by a shared trigger.
- Status columns use PostgreSQL enum types (listed below), so invalid states are rejected.
- `channel_id` is `NOT NULL` on every channel-scoped table. Records that exist before any channel
  (niche discovery costs, niche approvals) use the reserved channel row `_global` (constitution IV).

## Relationships

```mermaid
erDiagram
  niches ||--o{ niche_evidence : "supported by"
  niches ||--o| channels : "linked to (one active niche per channel)"
  channels ||--o{ drive_folders : owns
  channels ||--o{ topics : owns
  channels ||--o{ videos : owns
  daily_plans ||--o{ videos : "plans slots"
  topics ||--o| videos : "used by"
  videos ||--o{ scenes : has
  videos ||--o{ stage_runs : has
  videos ||--o{ assets : has
  scenes ||--o{ assets : "scene files"
  videos ||--o{ approvals : "reviewed by"
  videos ||--o| publications : "published as"
  videos ||--o{ cost_entries : incurs
  stage_runs ||--o{ cost_entries : "attempt cost"
  channels ||--o{ cost_entries : "charged to"
  budget_days ||--o{ cost_entries : "counted in"
  provider_pricing ||--o{ cost_entries : "priced by"
  videos ||--o{ events : logs
```

## Enum types

| Type | Values |
| ---- | ------ |
| `niche_status` | `recommended`, `approved`, `rejected`, `retired` |
| `channel_status` | `system`, `onboarding`, `active`, `paused`, `auth_failed` |
| `video_format` | `short`, `long` |
| `video_status` | `planned`, `producing`, `budget_blocked`, `quality_failed`, `failed`, `skipped`, `ready_for_review`, `rejected`, `approved`, `publishing`, `published`, `abandoned` |
| `stage_name` | `topic_select`, `research`, `script_write`, `script_check`, `storyboard`, `images`, `video_clips`, `voiceover`, `captions`, `thumbnail`, `metadata`, `render`, `validate`, `package`, `review_request`, `upload`, `publish` |
| `stage_status` | `running`, `waiting`, `succeeded`, `failed`, `skipped`, `budget_blocked` |
| `topic_status` | `candidate`, `selected`, `used`, `rejected`, `discarded` |
| `visual_type` | `image`, `clip`, `image_motion` (clip fallback) |
| `approval_subject` | `niche`, `channel_link`, `video` |
| `approval_decision` | `approve_publish_now`, `approve_publish_at`, `approve_keep_private`, `approve` (niches, links), `reject` |
| `publication_status` | `queued`, `uploading`, `processing`, `private`, `scheduled`, `public`, `failed` |
| `cost_status` | `reserved`, `settled`, `released` |
| `event_level` | `info`, `warning`, `error` |

## Configuration tables

### `settings`

Key-value configuration edited through `ui-settings` or seeds.

| Column | Type | Rules |
| ------ | ---- | ----- |
| `key` | text PK | |
| `value` | jsonb not null | validated by a CHECK per known key (e.g. caps > 0) |
| `updated_at` | timestamptz | |

Seeded keys (defaults): `timezone` (Operator's, required at install), `daily_start_time`
`"06:00"`, `daily_total` 3, `daily_mix` `{"short":2,"long":1}`, `cap_per_video_usd`
`{"short":5,"long":10}`, `daily_cap_usd` 30, `estimated_cost_usd` `{"short":4,"long":8}`,
`max_parallel_videos` 2, `max_attempts` 3, `retry_base_seconds` 60, `lease_minutes` 20,
`duration_range_s` `{"short":[30,60],"long":[300,600]}`, `clip_limit` `{"short":2,"long":4}`,
`caption_tolerance_ms` 300, `topic_similarity_threshold` 0.45, `review_reminder_hours` 24,
`resume_budget_blocked` false, `niche_discovery_cap_usd` 3, `stage_workflows` (stage → workflow
ID), `prompt_versions` (prompt name → version), `work_retention_days` 7.

### `provider_configs`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `capability` | text not null | `llm`, `web_research`, `image`, `video_clip`, `tts` |
| `route` | text not null default `'default'` | e.g. `script_write`, `metadata`; lets effort/model differ per use |
| `channel_id` | FK channels null | null = global default; set = channel override (e.g. TTS voice) |
| `provider` | text not null | `anthropic`, `fal`, `elevenlabs`, `mock` |
| `model` | text not null | model or endpoint ID |
| `params` | jsonb not null default `{}` | effort, max_tokens, aspect ratio, voice settings … |
| `is_active` | boolean not null | |
| `fallback_for` | FK provider_configs null | marks an approved alternative to another config |

Unique: one active row per `(capability, route, channel_id)` (partial unique index where
`is_active`).

### `provider_pricing`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `provider`, `model` | text not null | |
| `unit` | text not null | `input_mtok`, `output_mtok`, `cache_read_mtok`, `web_search_1k`, `image`, `video_second`, `tts_1k_chars` |
| `usd_per_unit` | numeric(10,4) not null, ≥ 0 | |
| `effective_from` | date not null | newest row ≤ today applies; old rows kept for history |

Unique `(provider, model, unit, effective_from)`. Seeds do **not** invent prices: rows are created
by the Operator following `docs/runbooks/provider-pricing.md`; `mock` rows are seeded at 0.

### `provider_quotas` and `quota_usage`

`provider_quotas`: `provider`, `bucket` (e.g. `youtube_default`, `youtube_uploads`,
`youtube_search`), `method`, `unit_cost` int, `daily_limit` int, `reset_timezone` text
(`America/Los_Angeles` for YouTube). Unique `(provider, bucket, method)`.

`quota_usage`: `provider`, `bucket`, `usage_date` date, `units_used` int ≥ 0. PK
`(provider, bucket, usage_date)`; incremented in the same transaction that approves a call.

## Discovery and channels

### `niches`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `name` | text not null unique | |
| `status` | `niche_status` not null default `recommended` | |
| `scores` | jsonb not null | `{demand, competition, opportunity, feasibility, monetization}` each 0–10 with rationale; CHECK all five present |
| `overall_score` | numeric(4,2) not null | used for ranking |
| `risk_flags` | text[] not null default `{}` | e.g. `on_camera`, `high_risk_advice` (BR-102) |
| `content_pillars` | jsonb not null | array of `{key, name, description}`, 3–7 items |
| `example_topics` | text[] not null | ≥ 3 |
| `discovery_run_key` | text not null | groups one discovery run |
| `approved_at` | timestamptz null | set from approval |

### `niche_evidence`

`id`, `niche_id` FK not null, `url` text not null, `title` text, `summary` text, `source_type`
(`web`, `youtube_video`, `youtube_channel`), `metrics` jsonb (views, subscribers, published_at),
`retrieved_at` timestamptz not null. Unique `(niche_id, url)`. AC-101 requires ≥ 3 per recommended
niche (checked by the discovery workflow before saving).

### `channels`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `slug` | text not null unique | lowercase, `^[a-z0-9-]+$`; `_global` reserved for the system row |
| `display_name` | text not null | |
| `status` | `channel_status` not null default `onboarding` | `system` only for `_global` |
| `niche_id` | FK niches null, unique | one active niche per channel; required when `status = active` (CHECK) |
| `youtube_channel_id` | text null, unique | required when `status in (active, paused, auth_failed)` |
| `adapter_workflow_id` | text null | n8n workflow ID of the channel adapter; required when active |
| `credential_ref` | text null | n8n credential name (no secret) |
| `language` | text not null default `'en'` | BCP-47 |
| `voice` | jsonb not null default `{}` | TTS voice ID and settings |
| `branding` | jsonb not null default `{}` | colors, font name, Drive file IDs of logo/font |
| `made_for_kids` | boolean not null default false | |
| `allowed_formats` | `video_format`[] not null default `{short,long}` | |
| `allocation_weight` | numeric(5,2) not null default 1, > 0 | |
| `daily_budget_usd` | numeric(10,4) null | optional channel allocation |
| `drive_root_folder_id` | text null | set by onboarding |
| `last_auth_check_at`, `last_auth_ok` | timestamptz, boolean | from `ops-auth-health` |

Trigger: sum of `daily_budget_usd` over non-system channels must not exceed `settings.daily_cap_usd`
(FR-1406). Eligible channel = `status = active` and `last_auth_ok` and `niche_id` not null.

### `drive_folders`

`id`, `channel_id` FK not null, `path` text not null unique (e.g.
`Channels/Cooking-Science/Daily-Production/2026-12-03/video-001-maillard`), `drive_folder_id` text
not null unique, `parent_id` FK drive_folders null. Global folders (`Daily-Summaries`) belong to
`_global`.

## Production

### `daily_plans`

`plan_date` date PK, `status` text (`planned`, `no_eligible_channels`), `total_slots` int,
`mix` jsonb, `allocations` jsonb (channel → formats), `notes` text. One row per date prevents
double planning (BR-303).

### `topics`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `channel_id` | FK channels not null | |
| `pillar_key` | text not null | from the niche's pillars |
| `title` | text not null | |
| `summary` | text not null | |
| `normalized_text` | text not null | lowercase title + summary for `pg_trgm` (GIN trigram index) |
| `status` | `topic_status` not null | |
| `selection_score` | numeric(4,2) | |
| `rejection_reason` | text | from review (FR-1206) |

### `videos`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `channel_id` | FK channels not null | |
| `production_date` | date not null, FK daily_plans | |
| `slot_number` | smallint not null, 1–20 | |
| `sequence_no` | smallint null | `NNN` in folder name; assigned when the topic is chosen, unique per channel and date |
| `format` | `video_format` not null | |
| `topic_id` | FK topics null, unique | |
| `status` | `video_status` not null default `planned` | |
| `current_stage` | `stage_name` null | |
| `next_attempt_at` | timestamptz null | backoff gate |
| `lease_owner` | text null | n8n execution ID |
| `lease_expires_at` | timestamptz null | |
| `drive_folder_id` | text null | |
| `work_dir` | text null | `/work/...` path |
| `title` | text null | from metadata |
| `skip_reason`, `failure_reason` | text null | |
| `estimated_cost_usd`, `spent_usd` | numeric(10,4) not null default 0 | `spent_usd` maintained by budget functions |

Unique: `(channel_id, production_date, slot_number)` (production key), `(channel_id,
production_date, sequence_no)`. Index on `(status, next_attempt_at)` for the tick.

**Video state transitions**

```mermaid
stateDiagram-v2
  [*] --> planned
  planned --> producing: claimed, budget fits
  planned --> skipped: no topic / budget / no channel
  producing --> producing: stage succeeded
  producing --> budget_blocked
  producing --> quality_failed
  producing --> failed: permanent or retries exhausted
  producing --> skipped: no suitable topic
  producing --> ready_for_review: package + review_request done
  budget_blocked --> producing: next budget day, if enabled / Operator retry
  failed --> producing: Operator retry from failed stage
  quality_failed --> producing: Operator retry
  failed --> abandoned
  quality_failed --> abandoned
  ready_for_review --> approved
  ready_for_review --> rejected
  approved --> publishing: upload started
  publishing --> published: public / scheduled / kept private
  publishing --> failed
  published --> [*]
```

A trigger rejects any transition not in this diagram.

### `scenes`

`id`, `video_id` FK not null, `scene_no` smallint not null, `narration` text not null,
`planned_duration_ms` int, `audio_duration_ms` int null, `visual_type` `visual_type` not null,
`visual_prompt` text not null, `motion` text (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`,
`none`), `onscreen_text` text null, `shot` jsonb (framing, transition). Unique
`(video_id, scene_no)`. CHECK on the video: count of `clip` scenes ≤ `settings.clip_limit` for the
format (enforced by the storyboard stage and re-checked at validation).

### `stage_runs`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `video_id` | FK videos not null | |
| `stage` | `stage_name` not null | |
| `attempt` | smallint not null ≥ 1 | |
| `status` | `stage_status` not null | |
| `n8n_execution_id` | text | |
| `external_job_id` | text null | renderer job or fal request ID while `waiting` |
| `poll_after` | timestamptz null | |
| `started_at`, `finished_at` | timestamptz | |
| `error_code`, `error_message` | text null | |
| `retryable` | boolean null | |
| `outputs` | jsonb not null default `{}` | small structured results (no binaries) |
| `feedback` | jsonb null | e.g. script-check issues passed back to `script_write` |

Unique `(video_id, stage, attempt)`. Partial unique index: at most one row per `(video_id, stage)`
with status `running` or `waiting` (prevents concurrent runs, FR-1604).

### `assets`

The video-to-file relationship. One row per stored file version slot.

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `video_id` | FK videos not null | |
| `channel_id` | FK channels not null | trigger: must equal the video's channel |
| `scene_id` | FK scenes null | for per-scene images, clips, audio |
| `asset_type` | text not null | `script`, `research_sources`, `storyboard`, `metadata`, `voiceover`, `scene_audio`, `alignment`, `captions_srt`, `captions_vtt`, `captions_json`, `captions_ass`, `thumbnail`, `image`, `clip`, `final_video`, `quality_report`, `cost_report`, `intermediate` |
| `relative_path` | text not null | path inside the video folder, e.g. `images/scene-04.png` |
| `drive_file_id` | text null, unique | set once stored |
| `sha256` | text null | |
| `bytes` | bigint null | |
| `mime_type` | text null | |
| `duration_ms`, `width`, `height` | int null | media facts from probe |
| `provider`, `model`, `prompt_version` | text null | provenance |
| `version` | int not null default 1 | incremented on in-place replacement |
| `stored_at` | timestamptz null | Drive upload time; stage completion requires it |

Unique `(video_id, asset_type, relative_path)`.

## Control

### `approvals`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `subject_type` | `approval_subject` not null | |
| `niche_id`, `video_id` | FK null | exactly one set, matching `subject_type` (CHECK); `channel_link` sets both `niche_id` and `channel_id` |
| `channel_id` | FK channels not null | `_global` for niche approvals |
| `decision` | `approval_decision` not null | CHECK allowed values per subject |
| `publish_at` | timestamptz null | required for `approve_publish_at` |
| `contains_synthetic_media` | boolean null | required for video approvals |
| `reviewer` | text not null | Operator name from settings |
| `reason` | text null | required for `reject` |
| `video_sha256`, `metadata_sha256` | text null | required for video approvals |
| `is_void` | boolean not null default false | set when reviewed artifacts change |
| `decided_at` | timestamptz not null | |

Partial unique index: one non-void approval per video.

### `publications`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `video_id` | PK, FK videos | |
| `channel_id` | FK channels not null | trigger: equals the video's channel |
| `status` | `publication_status` not null | |
| `upload_intent_at` | timestamptz null | written before `videos.insert` |
| `youtube_video_id` | text null, unique | written immediately when returned |
| `youtube_url` | text null | |
| `privacy` | text null | `private`, `public` |
| `publish_at` | timestamptz null | |
| `processed_at`, `published_at` | timestamptz null | |
| `captions_uploaded`, `thumbnail_applied` | boolean not null default false | |
| `last_error` | text null | |
| `attempts` | smallint not null default 0 | |

### `budget_days`

`budget_date` date PK, `daily_cap_usd` numeric (snapshot of the setting when the row is created),
`reserved_usd`, `spent_usd` numeric not null default 0. The row is the lock target for budget
functions.

### `cost_entries`

| Column | Type | Rules |
| ------ | ---- | ----- |
| `id` | PK | |
| `budget_date` | date not null, FK budget_days | |
| `channel_id` | FK channels not null | `_global` for discovery |
| `video_id` | FK videos null | null only for non-video costs |
| `stage_run_id` | FK stage_runs null | |
| `capability`, `provider`, `model` | text not null | |
| `attempt` | smallint not null default 1 | retries counted separately (FR-1405) |
| `units_estimated`, `units_actual` | jsonb | e.g. `{"input_mtok":0.012,"output_mtok":0.003,"web_search_1k":0.004}` |
| `estimated_usd` | numeric(10,4) not null ≥ 0 | |
| `actual_usd` | numeric(10,4) null ≥ 0 | |
| `is_estimated_actual` | boolean not null default false | provider gave no price; actual = estimate |
| `status` | `cost_status` not null | |
| `settled_at` | timestamptz null | |

Charged amount = `actual_usd` when settled, else `estimated_usd` when reserved, else 0.

**Budget functions** (signatures; bodies written in migrations):

| Function | Behavior |
| -------- | -------- |
| `budget_reserve(channel_id, video_id, stage_run_id, capability, provider, model, units jsonb) → cost_entry_id` | Prices units (raises `pricing_missing` if any unit has no price); locks the day row; raises `budget_exceeded_video` or `budget_exceeded_day` (or `budget_exceeded_channel`) when the estimate does not fit; inserts a `reserved` entry; updates `reserved_usd` |
| `budget_settle(cost_entry_id, units_actual jsonb, actual_usd numeric null) → void` | Moves amount from reserved to spent; updates `videos.spent_usd` |
| `budget_release(cost_entry_id) → void` | Marks a never-sent reservation `released` with zero cost |
| `budget_status(channel_id, video_id) → jsonb` | Remaining per-video, per-channel, and daily amounts |

### `events`

`id`, `occurred_at` timestamptz, `level` `event_level`, `type` text (`stage_failed`,
`budget_blocked`, `notification_sent`, `auth_failed`, `operator_retry`, …), `channel_id` FK not
null (`_global` when none), `video_id` FK null, `stage` `stage_name` null, `n8n_execution_id`
text, `message` text, `data` jsonb, `notified_at` timestamptz null. Index on `(video_id,
occurred_at)`.

## Validation rules from the spec (where enforced)

| Rule | Enforced by |
| ---- | ----------- |
| One plan per date; one video per production key | `daily_plans` PK; `videos` unique key |
| Channel ownership of every record | `NOT NULL channel_id`; consistency triggers on `assets`, `publications`, `approvals`, `cost_entries` |
| No public video without a valid approval | `stage-publish` check + partial unique non-void approval; trigger voids approvals when a `final_video` or `metadata` asset changes |
| Caps and allocations | `budget_reserve()`; channel allocation trigger |
| One upload per video | `publications` PK on `video_id`; unique `youtube_video_id` |
| No concurrent stage runs | partial unique index on `stage_runs` |
| Valid status changes | enum types + transition trigger on `videos` |
| Topic duplicates | trigram similarity query in `stage-topic-select` against the channel's last 365 days |

## Data volume

About 90 videos a month: ~2,000 scenes, ~10,000 assets, ~20,000 cost entries, ~30,000 stage runs a
year. All comfortably small for one PostgreSQL instance; no partitioning needed.
