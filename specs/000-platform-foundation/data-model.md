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
| `stage_status` | `pending`, `running`, `waiting`, `succeeded`, `failed`, `skipped`, `budget_blocked` |
| `topic_status` | `candidate`, `selected`, `used`, `rejected`, `discarded` |
| `visual_type` | `image`, `clip`, `image_motion` (clip fallback) |
| `approval_subject` | `niche`, `channel_link`, `video` |
| `approval_decision` | `approve_publish_now`, `approve_publish_at`, `approve_keep_private`, `approve` (niches, links), `reject` |
| `publication_status` | `queued`, `uploading`, `processing`, `private`, `scheduled`, `public`, `failed` |
| `cost_status` | `reserved`, `settled`, `released` |
| `event_level` | `info`, `warning`, `error` |

## Configuration tables

### `settings`

Key-value configuration edited through `ui-settings` (called by the web application's settings
page) or seeds.

| Column | Type | Rules |
| ------ | ---- | ----- |
| `key` | text PK | |
| `value` | jsonb not null | validated by a CHECK per known key (e.g. caps > 0; cost caps have no maximum; a cap that is not set is `cap_default()`, 100, read through `cap_usd()`) |
| `updated_at` | timestamptz | |

Seeded keys (defaults): `timezone` (Operator's, required at install; the one time zone, set on the web
Settings page, FR-1718), `operator_name` (reviewer
name recorded on approvals, set at install), `notify_email` (notification recipient and sender, set
at install), `daily_start_time`
`"06:00"`, `daily_total` 3, `daily_mix` `{"short":2,"long":1}`, `cap_per_video_usd`
`{"short":5,"long":10}`, `daily_cap_usd` 30, `estimated_cost_usd` `{"short":4,"long":8}`,
`max_parallel_videos` 2, `max_attempts` 3, `retry_base_seconds` 60, `lease_minutes` 45,
`duration_range_s` `{"short":[30,60],"long":[300,600]}`, `clip_limit` `{"short":2,"long":4}`,
`caption_tolerance_ms` 300, `topic_similarity_threshold` 0.45, `review_reminder_hours` 24,
`resume_budget_blocked` false, `niche_discovery_cap_usd` 3, `stage_workflows` (stage → workflow
ID), `prompt_versions` (prompt name → version), `work_retention_days` 7, `integration_modes`
`{"drive":"live","youtube":"live","notify":"email"}` (`drive` also accepts `mock` and
`mock_unavailable`, a simulated outage for failure tests; the test stack seeds mock modes). Optional,
test stack only: `mock_youtube` `{"authenticated_channel_ids": {"<expected>": "<returned>"}}` makes the
mock adapter report another channel (mismatch tests).

Added in Milestone 3 (migration `20261203000011_scheduling.sql`): `scheduler_enabled` (boolean,
default `true`; `false` stops the scheduled production tick, the test stack seeds `false`);
`stage_workflows` gains `topic_select` → `StageTopicSelect` and `research` → `StageResearch001`
(keys the Operator already set are kept); `prompt_versions` gains the niche, topic and research
prompts. Optional, mock modes only: `mock_llm` and `mock_web_research` (`{"<area/name>":
"<variant>"}`) make `cap-llm` / `cap-web-research` read `fixtures/<kind>/<area>/<name>--<variant>.json`
for that prompt (failure-path tests).

Added in Milestone 4 (migration `20261203000012_media_stages.sql`, validated by
`settings_media_value_valid`): `script_rewrite_limit` 2 (0-5; failed script checks sent back before the
video fails, FR-503), `image_regenerate_limit` 2 (0-5; extra generations for an unusable image, FR-604),
`voice_speed_range` `[0.8, 1.2]` (within 0.5-2; speeds the voiceover may use to fix its length, FR-703),
`clip_duration_s` 5 (1-10), `clip_poll_seconds` 30 (10-3600). `stage_workflows` gains the nine stages from
`script_write` to `metadata`, `prompt_versions` the five Milestone 4 prompts (keys already set are kept).
Optional, mock providers only: `mock_media` `{"image": "blank"|"refuse", "video_clip": "refuse"|"fail"|
"pending"|"fail_scene_NN", "tts": "slow"|"very_slow"}` (failure-path tests; see fixtures/README.md).

Added in Milestone 5 (migration `20261205000013_render_archival.sql`, validated by
`settings_render_value_valid`): `render_quality` `{"crf":20,"preset":"medium"}` (crf 14-32; preset
`veryfast`, `faster`, `fast` or `medium`; passed to the renderer job), `render_poll_seconds` 20 (5-3600;
how often `stage-render` polls the job), `quality_thresholds` `{"av_tolerance_ms":500,
"min_loudness_lufs":-40,"max_silence_ms":4000}` (used by `stage-validate`). `stage_workflows` gains
`render` → `StageRender00001`, `validate` → `StageValidate001`, `package` → `StagePackage0001` and
`review_request` → `StageReviewReq01` (keys already set are kept).

Added in Milestone 6 (migration `20261205000014_publishing.sql`): `publish_poll_seconds` 120
(10-3600; how often `stage-publish` asks about processing). `stage_workflows` gains `upload` →
`StageUpload00001` and `publish` → `StagePublish0001`. Mock mode only: `mock_youtube_state` (the mock
adapter's uploaded videos).

Added for the web application (pending migration `20261202000010_web_settings.sql`, task T114):
`web_base_url` (string, `http://` or `https://` URL without a trailing slash, default
`"http://localhost:3000"`): the browser address of the web application, used to build review links
in notifications and reminders. It is not a secret and not used for access control.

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
| `unit` | text not null | `input_mtok`, `output_mtok`, `cache_read_mtok`, `cache_write_mtok`, `web_search_1k`, `image`, `video_second`, `tts_1k_chars` |
| `usd_per_unit` | numeric(10,4) not null, ≥ 0 | |
| `effective_from` | date not null | newest row ≤ today applies; old rows kept for history |

Unique `(provider, model, unit, effective_from)`. Seeds do **not** invent prices: rows are created
by the Operator following `docs/runbooks/provider-pricing.md` (T097; until then section 3 of
`docs/runbooks/provider-keys.md`); `mock` rows are seeded at 0.

### `provider_quotas` and `quota_usage`

`provider_quotas`: `provider`, `bucket` (e.g. `youtube_default`, `youtube_uploads`,
`youtube_search`), `method`, `unit_cost` int, `daily_limit` int, `reset_timezone` text
(`America/Los_Angeles` for YouTube), `confirmed` boolean default false (true once the Operator has
checked the number in the Google Cloud Console; channel-onboarding runbook). Unique
`(provider, bucket, method)`.

`quota_usage`: `provider`, `bucket`, `usage_date` date, `units_used` int ≥ 0. PK
`(provider, bucket, usage_date)`; incremented in the same transaction that approves a call.
`quota_charge(provider, methods text[]) → jsonb` (Milestone 3) charges one or more methods of one
bucket in one statement, all or nothing: when the total does not fit the bucket's daily limit
(day in `reset_timezone`) nothing is charged and the answer is `{ok: false, code: "quota_exhausted",
units_used, daily_limit, resets_at}`; an unknown method or methods from different buckets raise
`invalid_input`. Used by `int-youtube-research` (search first, then video and channel statistics
together).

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
| `channel_name_suggestions` | text[] not null default `{}` | 0–10 names, newest first: from discovery (`niche/evaluate.v2`) and from requests for more (`niche/channel_names.v1`, `save_niche_channel_names()`); FR-209 |
| `channel_name` | text null | 1–100 characters; set when the niche is approved (or later with `set_niche_channel_name()`); the onboarded channel's default display name (FR-209) |
| `adapter_workflow_id` | text null | n8n ID of the channel's YouTube adapter workflow, created from the niche page by `ui-channel-adapter` (FR-210); the Register form's default; set with `adapter_workflow_slug` |
| `adapter_workflow_slug` | text null | the slug the workflow was made for (`int-youtube-adapter--<slug>`) |
| `adapter_credential_id`, `adapter_credential_name` | text null | the channel's YouTube sign-in credential in n8n (ID and name, `youtube-<first slug>`), kept across forced renames; set together |
| `adapter_created_at` | timestamptz null | when the current workflow was recorded |

Channel names (migration `20261206000020`): `channel_slug(name)` gives the slug a name produces
(lowercase letters and digits, other runs one dash, at most 50 characters; the web application and
the onboarding form use the same rule). `niche_channel_name_problem(niche, name)` returns
`[http_status, code, message]` or null: the niche must be `recommended` or `approved` and have no
channel, the name 1–100 characters with a letter or digit, and neither its slug nor its Drive folder
name (`drive_name`) may belong to a channel or another niche's `channel_name` (`409 name_taken`).
`set_niche_channel_name(niche, name, execution_id)` applies it and logs an `operator_action` event.

Channel workflow (migration `20261207000026`, FR-210): `niche_channel_name_problem(niche, name, force)`;
the two-argument form is `force = false` and also refuses once the niche's workflow exists
(`409 workflow_created`) or its channel is registered (`409 channel_registered`). With `force` the niche
must be `approved` (`409 not_approved`), no video of its channel may be `planned`, `producing`,
`ready_for_review`, `approved` or `publishing` (`409 videos_in_progress`), and the niche's own channel
does not count as taking the name. `channel_workflow_plan(mode, niche, name)` (mode `create` or
`force`) changes nothing and returns `{refuse: [status, code, message]}` or `{ok, mode, niche_id,
channel_id, channel_name, slug, workflow_name, credential_id (null: make one), credential_name,
old_workflow_id}`; `create` needs an approved niche with a channel name and no workflow (`409
not_approved`, `no_channel_name`, `workflow_created`), `force` needs the workflow or a channel to exist (`409 not_locked`) and a changed name (`409 name_unchanged`).
`record_channel_workflow(mode, niche, name, workflow_id, credential_id, execution_id)` checks again
under lock, stores the workflow and credential on the niche and, for `force`, the new name on the niche
and the registered channel (`display_name`, `slug`, `adapter_workflow_id`, `credential_ref`), and logs
`channel_workflow_created` or `channel_renamed` (data: action, niche_id, channel_name_before,
channel_name, slug, workflow_id, old_workflow_id, credential_id, n8n_execution_id). A failed attempt is
logged by `ui-channel-adapter` as `channel_workflow_failed`. The migration fills the columns for
channels registered with `scripts/new-channel-adapter.sh` (credential only when the IDs are the
script's).

Niche embeddings (migration `20261207000023`, FR-111): `embedding vector(1024)` and `embedding_model`,
the vector of the niche's name. `main-niche-discovery` fills them for saved niches and for known
niches without a vector of the active embedding model, and compares candidates only with vectors of
the same model.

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
| `budget_usd` | numeric(10,4) null, > 0 | optional channel budget for its period (was `daily_budget_usd`) |
| `budget_period` | `budget_period` not null default `day` | `day`, `month` or `year`: calendar period in `settings.timezone`; `day` when `budget_usd` is null (CHECK) |
| `drive_root_folder_id` | text null | set by onboarding |
| `last_auth_check_at`, `last_auth_ok` | timestamptz, boolean | from `ops-auth-health` |

Trigger: sum over non-system channels of `channel_budget_per_day(budget_usd, budget_period)` (the budget,
a month divided by 30, a year by 365) must not exceed `settings.daily_cap_usd` (FR-1406, FR-1411). Eligible channel = `status = active` and `last_auth_ok` and `niche_id` not null.
A second trigger (created with `approvals`) allows `status = active` only when the channel's niche
has `status = approved` and a non-void `channel_link` approval with decision `approve` exists for
that niche and channel (FR-1201).

### `drive_folders`

`id`, `channel_id` FK not null, `path` text not null unique (e.g.
`Channels/Cooking-Science/Daily-Production/2026-12-03/video-001-maillard`), `drive_folder_id` text
not null unique, `parent_id` FK drive_folders null. Paths are stored without the
`YouTube-Automation/` prefix, except the root row `YouTube-Automation` itself. The shared ancestors
`YouTube-Automation` and `Channels` and the global `Daily-Summaries` tree belong to `_global`.

Path functions (migration `20261202000009_drive_paths.sql`), used by `int-drive-folder` and
`int-drive-file` so paths are computed and checked in one place:

| Function | Result |
| -------- | ------ |
| `drive_name(text)` | Folder-safe name: runs of other characters become one dash (`Cooking Science!` → `Cooking-Science`) |
| `topic_slug(text)` | Lowercase slug, at most 40 characters, `untitled` when empty |
| `channel_drive_path(channel_id)` | `Channels/<drive_name(display_name)>`, or `Daily-Summaries` for `_global` |
| `video_drive_path(video_id)` | `<channel path>/Daily-Production/<YYYY-MM-DD>/video-NNN-<topic slug>`; null before topic and sequence number are set |
| `video_work_dir(video_id)` | `videos.work_dir`, else `/work/<slug>/<YYYY-MM-DD>/video-NNN-<topic slug>` |
| `drive_path_access(channel_id, path)` | `own` inside the channel's tree, `ancestor` for `YouTube-Automation`/`Channels`, else null (refused) |

`channels` also gets a unique index on `lower(drive_name(display_name))` (two channels never share a
Drive tree) and CHECK `drive_name(display_name) <> ''`.

### `channel_files` (Milestone 5)

Drive files that belong to a channel and a date rather than to one video, such as the channel's
daily `manifest.json` and the global daily summaries (`_global`). `id`, `channel_id` FK not null,
`path` text not null unique (Drive path without the `YouTube-Automation/` prefix), `drive_file_id`
text not null unique, `sha256` text, `bytes` bigint, `stored_at` timestamptz. `int-drive-file`
writes it when called without a video and with a `Daily-Production/<date>` (or, for `_global`, no)
subfolder, and updates the same Drive file in place on the next write, so a manifest is replaced,
never duplicated.

## Production

### `daily_plans`

`plan_date` date PK, `status` text (`open`, `planned`, `no_eligible_channels`), `total_slots` int,
`mix` jsonb, `allocations` jsonb (channel → formats), `notes` text. One row per date prevents
double planning (BR-303). `open` (migration `20261203000011_scheduling.sql`): the date row exists
because an on-demand video took a slot before the daily plan ran; `plan_day()` turns it into
`planned` or `no_eligible_channels` exactly once, filling only the slots still free.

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
  budget_blocked --> abandoned
  ready_for_review --> approved
  ready_for_review --> rejected
  approved --> publishing: upload started
  approved --> ready_for_review: approval voided
  publishing --> published: public / scheduled / kept private
  publishing --> failed
  failed --> publishing: Operator retry of upload or publish
  published --> [*]
```

A trigger rejects any transition not in this diagram.

### `scenes`

`id`, `video_id` FK not null, `scene_no` smallint not null, `narration` text not null,
`planned_duration_ms` int, `audio_duration_ms` int null, `visual_type` `visual_type` not null,
`visual_prompt` text not null, `motion` text (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`,
`none`), `onscreen_text` text null, `shot` jsonb (framing, transition), `content_updated_at`
timestamptz not null (Milestone 4: when the scene's content last changed; only `storyboard_save` moves it,
so audio durations and the clip fallback, which change `updated_at`, do not make stored images stale).
Unique `(video_id, scene_no)`. Scenes are written by `storyboard_save(video_id, scenes jsonb) → jsonb`
(Milestone 4): an upsert by `scene_no` that leaves an unchanged scene untouched, clears
`audio_duration_ms` and moves `content_updated_at` on a changed one, deletes scenes beyond the new count
(their assets are kept, detached from the scene) and returns `{scene_count, changed}`. A clip scene whose
clip failed or was refused becomes `image_motion` (stage video_clips). CHECK on the video: count of `clip` scenes ≤ `settings.clip_limit` for the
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
with status `pending`, `running`, or `waiting` (prevents concurrent runs, FR-1604). Each attempt is
inserted as `pending` and set to `running` when the stage workflow is called.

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
| `run_key` | text null, indexed | the run outside a video (`nd-…` niche discovery, `cn-…` channel names), from the caller through the capability and `budget_call()` (FR-1412) |
| `route`, `step` | text null | the configuration route and the step of the call (cap-llm: the prompt name) |

Charged amount = `actual_usd` when settled, else `estimated_usd` when reserved, else 0.

**View `model_usage`** (FR-1412, the web page `/usage`): one row per cost entry with `run_id` (the run key,
else `video-<id>`, else `day-<budget date>`), `run_kind` (`niche_discovery`, `channel_names`, `video`,
`other`, `unlinked`), the stage of its stage run, `step` (else the stage), `units` (reported when settled,
the estimate while reserved, none when released) and whole counts from them: `input_tokens`,
`output_tokens`, `embed_tokens` (units in millions), `web_searches`, `tts_chars` (units in thousands),
`images`, `video_seconds`; plus the estimated, actual and charged cost. Entries recorded before
`run_key` existed were linked once to the run whose events (same `run_key`) span their creation, when
exactly one did.

**Budget functions** (signatures; bodies written in migrations):

| Function | Behavior |
| -------- | -------- |
| `budget_reserve(channel_id, video_id, stage_run_id, capability, provider, model, units jsonb) → cost_entry_id` | Prices units (raises `pricing_missing` if any unit has no price); locks the day row; raises `budget_exceeded_video` (video spent + video reserved + estimate > format cap), `budget_exceeded_day` (day spent + day reserved + estimate > daily cap), or `budget_exceeded_channel` (channel charges since `channel_budget_start(budget_period, budget day)` + estimate > `budget_usd`, FR-1411); caps read from current `settings` on every call; inserts a `reserved` entry; updates `reserved_usd` |
| `budget_settle(cost_entry_id, units_actual jsonb, actual_usd numeric null) → void` | Moves amount from reserved to spent; updates `videos.spent_usd` |
| `budget_release(cost_entry_id) → void` | Marks a never-sent reservation `released` with zero cost |
| `budget_status(channel_id, video_id) → jsonb` | Remaining per-video, per-channel, and daily amounts; channel keys `channel_allocation_usd`, `channel_budget_period`, `channel_period_start`, `channel_charged_usd` and `channel_remaining_usd` (over the period; today for a channel without a budget) and `channel_charged_today_usd` |
| `channel_budget_start(period, date) → date`, `channel_budget_per_day(amount, period) → numeric` | First day of the period containing the date; the budget as its average per day (FR-1406) |

### `events`

`id`, `occurred_at` timestamptz, `level` `event_level`, `type` text (`stage_failed`,
`budget_blocked`, `notification_sent`, `auth_failed`, `operator_retry`, …), `channel_id` FK not
null (`_global` when none), `video_id` FK null, `stage` `stage_name` null, `n8n_execution_id`
text, `message` text, `data` jsonb, `notified_at` timestamptz null. Index on `(video_id,
occurred_at)`.

## Scheduling functions (Milestone 3)

Migration `20261203000011_scheduling.sql`. Each function changes state in one transaction so the n8n
workflows stay thin and two executions never interleave halfway (constitution VII; plan.md §2, §9,
§11). Tested row by row in `tests/db/test_scheduling_functions.py`.

| Function | Behavior |
| -------- | -------- |
| `log_event(level, type, channel_id, video_id, stage, message, data) → bigint` | Inserts an event (`_global` when no channel) and returns its ID |
| `budget_call(jsonb) → jsonb` | `int-budget` entry point: `reserve`, `settle`, `release`, `status`; `limit_usd` adds a run's own cap (`budget_exceeded_run`, e.g. `niche_discovery_cap_usd`) |
| `open_production_date(date) → daily_plans` | Creates the date row as `open` if missing and locks it |
| `plan_day(date) → jsonb` | Allocates the slots still free for the date (`daily_total` and `daily_mix` minus non-skipped videos) to channels that are `active` with `last_auth_ok` and allow the format: fewest videos that day per `allocation_weight` first, long-form to the channel whose last long-form video is oldest; creates `planned` videos with the format's estimated cost; sets the plan `planned` or `no_eligible_channels`; logs `daily_plan_created` / `no_eligible_channels` and returns `{plan_date, status, already_planned, created, unfilled, notes, notify, event_id}`. A second call for a planned date changes nothing (`already_planned`) |
| `produce_now(channel_id, format, date) → jsonb` | On-demand video (FR-307): `400 invalid_input` for an unknown or system channel, `422 channel_not_eligible` unless the channel is active and allows the format, `409 slot_unavailable` once the date has the mix's number of videos of that format or the daily total (skipped excluded); otherwise creates the video (next slot number) and logs `operator_action` |
| `claim_videos(owner) → jsonb` | Leases up to `max_parallel_videos` (minus live leases) videos in `planned`/`producing`/`approved`/`publishing` dated today or earlier, with a free lease and a due `next_attempt_at`, `FOR UPDATE SKIP LOCKED`; a `planned` video of a non-active channel is not claimed; a `planned` video whose estimated cost does not fit the video cap, the day or the channel allocation is `skipped` with the reason (BR-302). Returns `{claimed, skipped}` |
| `video_work_path(video_id) → text` | `videos.work_dir`, else `/work/<slug>/<date>` |
| `stage_begin(video_id, owner, execution_id) → jsonb` | Checks the lease; re-enters a `waiting` run once `poll_after` passed (same run, `external_job_id` passed on); fails an open run left by a dead execution (`interrupted`, retryable); otherwise opens a `pending` run for `current_stage` (first stage `topic_select`) with the stage workflow from `settings.stage_workflows`, the next attempt number and feedback sent back by a later stage. Refuses with a reason: `lease_lost`, `not_runnable`, `waiting`, `awaiting_review` (upload/publish before approval), `stage_not_available` (no workflow yet; retried in an hour), `attempts_exhausted` (video `failed`) |
| `stage_finish(run_id, owner, outcome jsonb) → jsonb` | Applies the stage contract outcome: `succeeded` (next stage), `waiting` (needs `external_job_id`), `send_back` (an earlier stage only, with feedback), `skipped`, `budget_blocked`, `failed` (retryable → `next_attempt_at = now + retry_base_seconds × 2^(attempt−1)` until `max_attempts`, else video `failed`); anything else is `failed` with `invalid_output`. Renews the lease and returns `{continue, notify, message, video_status}` |
| `video_release(video_id, owner) → boolean` | Frees the lease if `owner` holds it |

Milestone 5 (migration `20261205000013_render_archival.sql`) replaces `stage_finish` with two
additions: a successful `review_request` sets the video `ready_for_review` and stops the pipeline
(`continue` false, event `video_ready_for_review`) until a decision arrives; a final failure with code
`quality_failed` sets the video `quality_failed` instead of `failed` (event `video_quality_failed`).
It also adds these read functions, tested in `tests/db/test_render_archival.py` and used by the
Milestone 5 stages:

| Function | Result |
| -------- | ------ |
| `video_required_files(video_id) → text[]` | Work-folder paths a finished video must have (spec FR-1101): deliverables, per-scene images, audio and alignment, clips, `intermediate/render_spec.json`, plus `captions.ass` and `thumbnail-9x16.png` for Shorts |
| `video_missing_files(video_id, except text[]) → text[]` | Required files with no stored asset (Drive ID), minus `except` (files the calling stage is about to store) |
| `video_cost_report(video_id) → jsonb` | The `cost_report.json` content from settled cost entries, plus `ledger_usd` (`videos.spent_usd`) for the reconciliation check |
| `channel_manifest(channel_id, date) → jsonb` | The channel's `manifest.json` for the date |
| `daily_summary(date) → jsonb` | The global daily summary, including a warning per format whose 7-day average cost is above `estimated_cost_usd` |
| `quota_charge(provider, methods) → jsonb` | See `provider_quotas` above |

## Publishing functions (Milestone 6)

Migration `20261205000014_publishing.sql`; tests in `tests/db/test_publishing.py`.

| Function | Behavior |
| -------- | -------- |
| `video_review_hashes(video_id)` | Stored SHA-256 of `final_video.mp4` and `metadata.json` |
| `record_video_decision(jsonb) → jsonb` | Records a video decision in one transaction: reviewer required, video `ready_for_review`, shown hashes equal the stored ones, `publish_at` local and in the future, reject reason 3–500 characters (also stored on the topic); sets the video `approved` or `rejected` and logs `operator_action` |
| `publication_check(video_id) → jsonb` | The approval re-check: a non-void approval whose hashes still match, video `approved` or `publishing` |
| `publication_begin_upload(video_id) → jsonb` | Re-checks, records the upload intent (keeping the earliest, returned as `prior_intent_at`), counts the attempt, sets the video `publishing` |
| `publication_uploaded(video_id, youtube_id, adopted)` | Stores ID and URL, status `processing`; a different second ID raises `duplicate_upload` |
| `publication_complete(video_id, status, publish_at)` | `public`, `scheduled` or `private`; video `published` |

Triggers: every publication status change logs a `publication_status` event (FR-1305); a video that
becomes `failed` marks an unfinished publication `failed` with the reason. The video state machine
additionally allows `approved` → `failed`.

## Reliability (Milestone 7)

Migration `20261205000015_reliability.sql`; tests in `tests/db/test_reliability.py`.

`videos` gains `attempt_floor` (per stage, attempts before the last reset; `stage_begin` and
`stage_finish` count from it), `use_fallback` and `work_cleaned_at`. New settings: `min_free_disk_gb`
10, `disk_space_low` false.
A send-back (a later stage returns the video to an earlier one) also raises the floor of the stages in between,
for at most `script_rewrite_limit` rounds per sending stage, so rewrites do not count as failed attempts.

| Function | Behavior |
| -------- | -------- |
| `provider_config_for(capability, input)` | The configuration a capability uses, or its fallback for a switched video |
| `operator_recover(jsonb)` | Retry (fresh attempts for the stopped stage; `publishing` for upload and publish with the approved files) or abandon |
| `resume_budget_blocked_videos()` / `production_claim(owner)` | Resume on a new budget day when enabled; claim nothing while the disk is low |
| `notification_gate(jsonb)` | Reason a failure notice must not be sent (same kind and video within an hour; budget block already notified) |
| `housekeeping(free_bytes)` | Frees expired leases, records the disk state, returns reminders, undelivered mail and old work folders |
| `apply_settings(jsonb)` | All changes of one `ui-settings` request or none; caps, allocations and secret-free fields enforced |

## Admin dashboard (2026-12-06)

Migration `20261206000016_admin_dashboard.sql`; tests in `tests/db/test_admin_dashboard.py`.
Setting `backup_requested_at` (timestamp string or null). Function
`operator_operation(jsonb) → jsonb`: the `ui-operations` controls above (pause and resume set
`scheduler_enabled`; bulk retry and abandon call `operator_recover()` per video) and the event for
each. The backup service logs `backup_done` and `backup_failed` events.

## One time zone (2026-12-06)

`settings.timezone` is the only time zone (FR-1718); the containers and the database sessions run in UTC
(Postgres starts with `timezone=UTC`), so a timestamp written as text without `AT TIME ZONE` is in UTC.
The YouTube quota day keeps Google's reset zone (`provider_quotas.reset_timezone`, America/Los_Angeles).

- `local_now()` → timestamp: the current time in `settings.timezone` (`timezone_missing` while unset).
- `schedule_runs` (`job` text matching `^[a-z0-9_]+$`, `local_day` date, `claimed_at` timestamptz;
  primary key `(job, local_day)`): the local days on which a daily job ran.
- `claim_daily_run(job, at time)` → boolean: true once per local day, the first time it is asked at
  or after `at` local time; false before, after the claim, and while the time zone is unset. Used by
  `ops-auth-health` (`auth_health`, 05:00) and `ops-daily-summary` (`daily_summary`, 23:55).

## Topic embeddings (2026-12-06)

Migration `20261206000017_topic_embeddings.sql`; tests in `tests/db/test_embeddings.py`. Extension
`vector` (pgvector 0.8.7, created by the database superuser: `db/init` on a new volume,
`scripts/setup-extensions.sh` on an existing one; the migration stops with `pgvector_missing`
otherwise). `topics` gains `embedding vector(1024)` and `embedding_model`, with an HNSW cosine index.
`provider_configs.capability` gains `embedding` (mock, `voyage` and — migration `20261206000018` — `openai` rows, inactive);
`provider_pricing.unit` gains `embed_mtok` (USD per million tokens). Setting
`semantic_similarity_threshold` 0.88 (0.5–0.99).

## Lower AI cost (2026-12-07)

Migration `20261207000023_cost_routes_research_memory.sql` (Operator decision 2026-12-07; FR-111,
FR-112, FR-1410); tests in `tests/db/test_research_memory.py`.

- Prices for `claude-sonnet-5-5` ($2 / $10 per million tokens, cache read $0.10, cache write $2.50,
  web search $10 per 1,000) and `claude-haiku-5-5` ($0.10 / $0.50; no cache price, as these calls set
  no cache breakpoint).
- `provider_configs`: the default `web_research` route uses `claude-sonnet-5-5`; a new `llm` route
  `extract` uses `claude-haiku-5-5` with `{"effort": "low", "max_tokens": 8000}` (routes without
  their own row fall back to `default`, so the test seed's mock rows still answer).
- `niches.embedding`, `niches.embedding_model` (see `niches`).
- `research_memory(video)` → jsonb array of at most 3 `{video_id, title, similarity, summary,
  key_facts, sources}`: succeeded `research` stage runs of the same channel in the last 365 days
  whose topic embedding (same model) has cosine similarity ≥ 0.75 with the video's topic, most
  similar first; empty when the topic has no embedding or the niche is flagged `fast_changing`.
- `settings.prompt_versions` `research/notes` → 2 (adds `{{prior_research}}`).

## Web application accounts (2026-12-07)

Migration `20261207000027_web_users.sql` (Operator decision 2026-12-07; FR-1719; plan D13). Written
only by n8n `ui-users`; read by the web application through `ytauto_web` (sign-in check, Users page).

### `web_users`

| Column | Type | Notes |
| ------ | ---- | ----- |
| `id` | bigint identity PK | the session names it as `user:<id>` |
| `username` | text, unique | `^[a-z0-9][a-z0-9._-]{2,31}$`, stored lowercase; the Operator's `.env` username is refused by the web application |
| `display_name` | text | 1-64 characters, trimmed |
| `password_hash` | text | `scrypt:<log2N>:<r>:<p>:<salt>:<hash>` made by the web application; never a password |
| `permissions` | text[] | subset of `discover_niches`, `decide_niches`, `channel_names`, `manage_channels`, `produce_videos`, `review_videos`, `edit_settings`, `run_operations`; empty = viewer (the default) |
| `status` | text | `active` (default) or `disabled` |
| `created_at`, `updated_at` | timestamptz | |

- `web_user_sign_up(p jsonb)` → `{http_status, body}`: creates a viewer (201) or refuses
  `invalid_input` (400), `username_taken` (409), `too_many_users` (409, at 500 accounts); logs
  `web_user_signed_up`.
- `web_user_update(p jsonb)` → `{http_status, body}`: sets `permissions`, `status` and/or
  `display_name` of one account (404 `not_found`, 400 `invalid_input` for an unknown permission or
  status); logs `web_user_changed` with old and new values. Neither function logs the hash.
- Every account reads the same data; there is no per-account data scope.

## Actor and profiles (2026-12-07)

Migration `20261207000029_web_actor_profiles.sql` (FR-1720, FR-1721).

- `web_actor_set(text)` / `web_actor()`: the signed-in web account for the current transaction.
- Triggers `events_web_actor` (`data.actor = {kind, username, display_name, user_id}`; `web_user_signed_up`
  gets the account it creates) and
  `approvals_web_actor` (new columns `approvals.decided_by`, `decided_by_name`; `reviewer` is unchanged).
- `web_profiles`: one row per account, keyed `operator` or `user:<id>` (cascades with `web_users`):
  `display_name` (Operator only), `first_name`, `last_name`, `date_of_birth`, `phone`, `address_line1`,
  `address_line2`, `city`, `region`, `postal_code`, `country` (ISO 3166-1 alpha-2). Written only by
  `web_profile_update(p jsonb)` through n8n `ui-users`; CHECK constraints validate each field.

## Story approval (2026-12-09)

Migrations `20261209000034_story_status.sql` and `20261209000035_story_approval.sql`; tests in
`tests/db/test_stories.py`.

- `video_status` gains `story_review`: `stage_finish` sets it when `storyboard` succeeds. `claim_videos` does not
  claim it, so nothing runs until a decision. Transitions: `producing` → `story_review` → `producing` | `abandoned`.
- `videos.story_approved_at` (null while waiting) and `videos.story_changes_at` (the last request for changes; the
  script check counts its rewrites from then).
- `story_action(jsonb)`: all changes of the Stories page (`ui-stories`).
- `settings.daily_plan_enabled` (boolean, default false): whether `main-production-tick` runs the daily plan.

## Validation rules from the spec (where enforced)

| Rule | Enforced by |
| ---- | ----------- |
| One plan per date; one video per production key | `daily_plans` PK; `videos` unique key |
| Channel ownership of every record | `NOT NULL channel_id`; consistency triggers on `assets`, `publications`, `approvals`, `cost_entries` |
| No public video without a valid approval | `stage-publish` check + partial unique non-void approval; trigger voids approvals when a `final_video` or `metadata` asset changes |
| Caps and allocations | `budget_reserve()`; channel allocation trigger |
| Channel activation needs an approved niche and channel-link approval | activation trigger on `channels` |
| One upload per video | `publications` PK on `video_id`; unique `youtube_video_id` |
| No concurrent stage runs | partial unique index on `stage_runs` |
| Valid status changes | enum types + transition trigger on `videos` |
| Topic duplicates | trigram similarity query in `stage-topic-select` against the channel's last 365 days |

## Database roles and access (architecture update 2026-12-02)

No table is duplicated for the web application. It reads the tables above directly and changes data
only through n8n (plan section 14); its one own table, `web_users` (2026-12-07), is written by n8n
`ui-users` too.

| Role | Database | Rights | Used by |
| ---- | -------- | ------ | ------- |
| `ytauto` (`YTAUTO_DB_USER`) | `ytauto` | owner: all DDL and DML | `migrate`, n8n credential `ytauto-db`, backups |
| `ytauto_web` (`WEB_DB_USER`, new) | `ytauto` only | `CONNECT`; `USAGE` on schema `public`; `SELECT` on all tables; `EXECUTE` on functions (PostgreSQL's default; no application function is `SECURITY DEFINER`, so a writing function such as `budget_reserve()` fails for this role on the table grants; the T113 database test asserts both); default privileges `FOR ROLE ytauto` grant `SELECT` on future tables. No `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, or DDL; no `CONNECT` on `n8n` | `web` service |
| `n8n` (`N8N_DB_USER`) | `n8n` only | owner | n8n internals |

- The role is global (not part of `pg_dump`), so it is created by `db/init/02-create-web-role.sh`
  on a new volume and by `scripts/setup-web-role.sh` on an existing volume or after a restore; both
  are idempotent and set the password from `WEB_DB_PASSWORD`.
- Session state lives in a sealed cookie naming the account (the Operator or a `web_users` row); there
  is no sessions table. Accounts and their permissions are in `web_users` (FR-1719).
- Web-originated changes are recorded by n8n in the existing `events` table with
  `data.source = "web"`, and in `approvals` exactly as before.

## Data volume

About 90 videos a month: ~2,000 scenes, ~10,000 assets, ~20,000 cost entries, ~30,000 stage runs a
year. All comfortably small for one PostgreSQL instance; no partitioning needed.
