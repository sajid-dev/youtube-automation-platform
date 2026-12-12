# Contracts: 029

## Web → n8n

`POST /api/violations` (session, same origin, permission `review_videos`) → `ui-violations`
(`/webhook/ui/violations`, the usual web key and actor header).

| `action` | Fields | Success |
| -------- | ------ | ------- |
| `report` | `video_id`, `violation_type`, `notice`, `comment?` | 202 `{ok, report_id}`; analysis started |
| `retry` | `report_id` | 202 `{ok, report_id}` |
| `decide_lesson` | `lesson_id`, `decision` (`approve`, `reject`), `text?`, `scope?` (`channel`, `all`) | 200 `{ok}` |

Refusals use the normalized error object: 400 `invalid_input`, 404 `not_found`, 409 `analysis_running`,
422 `not_uploaded`.

## Workflow `main-violation-analysis`

Input `{report_id}`. Output `{ok, report_id, error}`. Error workflow assigned. Costs carry the video and channel,
`run_key` `violation:<report_id>`, and `limit_usd` = `violation_cap_usd` minus what this run has spent.

1. Load the report, video, metadata, script, scene texts and compliance checks.
2. `int-local-asset` for the final video, metadata and thumbnails; `POST /contact-sheets`.
3. `cap-web-research`, prompt `violation/policies`, `allowed_domains` = YouTube's help pages, `max_searches` 3.
4. `cap-embed` the type and notice; `violation_similar()`. A failure here is a warning, not an error.
5. `cap-llm`, route `violation`, prompt `violation/analyze`, with the sheets and thumbnails.
6. `violation_record()`.

Any other failure → `violation_fail()` with the capability's error code. Budget refusals are not retried.

## Judge output (`violation/analyze.v1.schema.json`)

```json
{"issue": "…",
 "reasons": [{"reason": "…", "where": "title", "likelihood": "high"}],
 "policies": [{"name": "…", "why": "…", "source_ids": ["s1"]}],
 "corrections": ["…"],
 "lessons": ["…"]}
```

At most 5 lessons. A policy with no known source ID is dropped.

## Report (`violation_reports.report`)

The judge output without `lessons`, with each policy's `source_ids` replaced by `links: [{url, title}]`, plus
`similar: [{report_id, video_id, issue}]`. `corrections` answer FR-2907; `lessons` are the preventive measures
(FR-2908).

## Prompts with `{{lessons}}`

`topic/candidates`, `script/write`, `storyboard/plan`, `thumbnail/text`, `metadata/write`, `compliance/youtube`.
Each caller passes `violation_lessons_text(channel_id)`. The compliance prompt reports a breach of a lesson as
`platform_policy`.

## Web

The video page of an uploaded video gets a report form and its reports: status (refreshing while `analyzing`),
the report, a Retry button when failed, and each lesson with its text, scope, Approve and Reject. All text is
rendered as text; only the policy links from the search are links.
