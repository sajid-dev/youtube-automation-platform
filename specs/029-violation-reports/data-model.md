# Data model: 029

One migration, with `migrate:up` and `migrate:down`. The web role gets `SELECT` on both tables.

## `violation_reports` (new)

| Column | Type | Rule |
| ------ | ---- | ---- |
| `id` | bigint identity | primary key |
| `video_id`, `channel_id` | bigint | not null, foreign keys |
| `platform` | text | not null, `'youtube'` |
| `violation_type` | text | `strike`, `restriction`, `removal` or `other` |
| `notice` | text | 10–5,000 characters |
| `comment` | text | null, at most 1,000 characters |
| `status` | text | `analyzing`, `ready` or `failed` |
| `report` | jsonb | not null exactly when `ready` ([contract](contracts/violations.md) Report) |
| `error` | jsonb | `{code, message}` when `failed` |
| `embedding`, `embedding_model` | `vector(1024)`, text | null without an embedding provider |
| `prompt_version`, `model` | text | set when `ready` |
| `reported_by` | text | the signed-in account |
| `created_at`, `started_at`, `analyzed_at` | timestamptz | `started_at` is the latest attempt |

One `analyzing` report per video (partial unique index). A video may have several reports over time.

## `violation_lessons` (new)

| Column | Type | Rule |
| ------ | ---- | ---- |
| `id` | bigint identity | primary key |
| `report_id` | bigint | not null, foreign key |
| `channel_id` | bigint | null = all channels; else the report's channel |
| `text` | text | 10–300 characters |
| `status` | text | `proposed`, `approved` or `rejected` |
| `decided_by`, `decided_at`, `created_at` | text, timestamptz | |

A decision can be changed later, which is how a lesson is edited, rescoped or turned off.

## Functions

- `violation_report_create(p jsonb)`: validates, refuses a video without `youtube_video_id` or with a report being
  analyzed, inserts it as `analyzing` and logs `violation_reported`.
- `violation_report_retry(id)`: `failed`, or `analyzing` for over 15 minutes (the execution died) → `analyzing`.
- Create and retry clear `videos.work_cleaned_at`: the analysis may fetch the files again from Drive, and
  housekeeping only removes work folders it has not cleaned.
- `violation_similar(id, embedding, model)`: up to 3 earlier `ready` reports of the same channel, cosine
  similarity ≥ 0.75, same embedding model.
- `violation_record(p jsonb)`: stores the report and inserts its lessons as `proposed`, in one transaction.
  A rerun replaces only lessons still `proposed`.
- `violation_fail(id, error)`.
- `violation_lesson_decide(p jsonb)`: `approve` (with optional new text, and scope `channel` or `all`) or `reject`;
  logs `violation_lesson_decided`.
- `violation_lessons_text(channel_id)`: the newest 20 approved lessons for that channel or all channels, one per
  line; `none` if there are none.

## Settings and configuration

| Key | Default | Rule |
| --- | ------- | ---- |
| `violation_cap_usd` | 2.00 | above 0; all calls of one analysis together |

`prompt_versions` gains `violation/policies` and `violation/analyze`, and moves the prompts that take `{{lessons}}`
to a new version.
