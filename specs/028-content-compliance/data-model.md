# Data model: 028

## Migrations

Two files, because PostgreSQL cannot use a new enum value in the transaction that adds it.

1. `ALTER TYPE stage_name ADD VALUE 'compliance' BEFORE 'package'`.
2. Everything below.

## `compliance_checks` (new, one row per check run)

| Column | Type | Rule |
| ------ | ---- | ---- |
| `id` | bigint identity | primary key |
| `video_id`, `channel_id` | bigint | not null, foreign keys |
| `stage_run_id` | bigint | not null, unique |
| `platform` | text | not null, `'youtube'` |
| `verdict` | text | `pass` or `fail` |
| `findings` | jsonb | array; empty exactly when `pass` |
| `video_sha256`, `metadata_sha256` | text | not null |
| `thumbnail_sha256s` | text[] | not null, sorted |
| `prompt_version`, `model` | text | not null |
| `created_at` | timestamptz | default `now()` |

A finding: `{category, target, detail, scene_no?, replacement_prompt?, url?, fix}`.
`category`: `sexual`, `prohibited`, `link`, `platform_policy`. `target`: `script`, `frame`, `thumbnail`, `title`,
`description`, `tags`, `link`. The web role gets `SELECT`.

## Functions

- `compliance_record(p jsonb)`: in one transaction inserts the row, replaces the `visual_prompt` of flagged scenes,
  and returns the stage outcome:
  - no findings → `succeeded`;
  - fix rounds left → `send_back` to the earliest stage among the targets (`script` → `script_write`, `frame` →
    `images`, `thumbnail` → `thumbnail`, the others → `metadata`);
  - else → `failed`, code `compliance_failed`, not retryable, message = the findings.
  Rounds are the failed rows since the video's last operator retry.
- `compliance_feedback(video, target)`: the findings for one stage from the latest row, empty when it passed.
- `compliance_ok(video)`: the latest row is `pass` and its three hash fields equal the stored assets'.
- `publication_check()`: also refuses (`compliance_missing`) while the video has no `youtube_video_id` and
  `compliance_ok` is false. It covers upload and, through `publication_begin_upload`, the upload intent.
- `record_video_decision()`: an approval of any kind without `compliance_ok` answers `422 compliance_missing`;
  reject stays possible.

## Settings and configuration

| Key | Default | Rule |
| --- | ------- | ---- |
| `compliance_fix_limit` | 2 | 0–3 |
| `compliance_cap_usd` | 0.10 | above 0; all checks of one video together |
| `compliance_blocked_domains` | adult sites and link shorteners | array of host names; subdomains match |

`stage_workflows` gains `compliance`; `provider_configs` gains `llm` route `compliance`.

## Existing videos

`video_transition_allowed` gains `ready_for_review → producing` and `approved → producing`. The migration moves
every video in those two states without a `youtube_video_id` to `producing`, `current_stage = 'compliance'`, and
voids its approvals. Videos already uploaded are left alone.
