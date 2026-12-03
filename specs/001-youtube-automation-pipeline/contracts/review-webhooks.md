# Review Page and Operator Webhook Contracts

Served by n8n on `http://127.0.0.1:5678` only. Every endpoint uses the Basic Auth credential
`review-basic-auth` (n8n credential; password not stored anywhere else). No endpoint is reachable
from the internet (clarification Q1).

## `GET /webhook/review` (`ui-review-page`)

Returns an HTML page with four sections:

1. **Videos awaiting review**: for each video — channel, format, title, thumbnail (inline),
   description, tags, duration, Drive links (final video preview, script, research sources,
   quality report, cost report), total cost vs cap, quality summary, synthetic-content checkbox
   (default checked), and a decision form.
2. **Niches awaiting approval**: name, five scores with rationale, risk flags, pillars, example
   topics, evidence links; approve / reject.
3. **Channel links awaiting approval**: niche → channel; approve / reject.
4. **Needs attention**: failed, quality-failed, and budget-blocked videos with reason and
   "retry from failed stage" / "abandon" buttons; a "run niche discovery" button.

Each form embeds `video_sha256` and `metadata_sha256` as shown to the Operator.

## `POST /webhook/review/decision` (`ui-review-decision`)

Form fields (URL-encoded):

| Field | Required | Values |
| ----- | -------- | ------ |
| `subject_type` | yes | `video`, `niche`, `channel_link` |
| `subject_id` | yes | integer |
| `decision` | yes | videos: `approve_publish_now`, `approve_publish_at`, `approve_keep_private`, `reject`; others: `approve`, `reject` |
| `publish_at` | for `approve_publish_at` | local date-time, converted with the configured timezone; must be in the future |
| `contains_synthetic_media` | videos | `true` / `false` |
| `reason` | for `reject` | text, 3–500 characters |
| `video_sha256`, `metadata_sha256` | videos | must equal the current stored values |

Behavior:

- Recomputes current hashes; a mismatch returns the page with "this video changed since you
  opened it" and records nothing.
- Writes `approvals` and the subject status in one transaction; for rejected videos stores the
  reason on the topic.
- Response: redirect (303) back to `/webhook/review` with a confirmation message.
- Errors: 400 for invalid fields, 409 for a subject no longer pending.

## `POST /webhook/review/action` (`ui-review-decision`)

Operator actions: `retry_video` (from failed stage), `abandon_video`, `run_niche_discovery`,
`verify_channel`. Fields: `action`, `subject_id`. Each action is recorded as an event.

## Forms

- `ui-channel-onboarding` (n8n Form, Basic Auth): display name, slug, YouTube channel ID, niche
  (approved niches only), language, voice ID and settings, made-for-kids, allowed formats,
  allocation weight, optional daily budget, brand logo and font uploads, adapter workflow ID.
- `ui-settings` (n8n Form, Basic Auth): daily start time, daily total and mix, per-format caps,
  daily cap, clip limits, thresholds, `resume_budget_blocked`; rejects values that break the
  allocation rule or non-positive caps, and warns when caps are outside the approved ranges.
