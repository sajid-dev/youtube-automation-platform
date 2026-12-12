# Research: 028

| Decision | Why | Rejected |
| -------- | --- | -------- |
| No override; a finding is fixed by the AI and checked again (Operator, 2026-12-12) | The Operator's choice | Warnings the Operator can accept; override with a reason |
| Claude judges, at most $0.10 a video (Operator, 2026-12-12) | Credential and budget path exist; it knows the policy wording | OpenAI moderation: a new capability, no platform policy |
| Route `compliance` uses `claude-haiku-5-5`; the Operator can change it in provider settings | About $0.01 a check leaves room for 3 checks under the cap | Sonnet: about $0.08 a check, over the cap after one fix |
| A stage before `package`, so before review | Fixes happen before approval, which binds the file hashes (V) | A check inside upload: any fix would void the approval |
| Fixes use the existing `send_back` outcome | Re-runs, attempt accounting and events exist | A separate fix workflow |
| The renderer tiles sampled frames of `final_video.mp4` into 4×4 sheets | One FFmpeg command, few tokens, covers images and clips as shown | Sending every scene image and clip frame |
| A frame finding replaces that scene's `visual_prompt` | `content_updated_at` already makes `images` and `video_clips` redo only that scene | Regenerating all scenes |
| Links: a blocked-domain list in `settings`, IP-address hosts, and the judge | Deterministic where it can be; URLs are never fetched | Fetching pages (SSRF, cost); a paid reputation service |
| A blocked link is removed from the description's source list by `metadata` | The only links come from research sources | Asking the AI to rewrite URLs |
| Policy rules are a prompt per platform, `compliance/youtube` | Versioned like other prompts; YouTube is the only platform until 019 | A rules table |
| A judge refusal counts as a finding it cannot fix (`compliance_failed`); errors never pass | Fail closed | Passing on error |

Not built: editing the blocked-domain list or a video's text in the web app, and platforms other than YouTube.

## Checked in the code

- The render cache key includes the image's hash, so a new scene image re-renders only that segment.
- `ops-housekeeping` removes the whole work folder, sheets included.
- `voiceover` does **not** reuse stored audio and `thumbnail` always redraws: a frame fix would pay for both again,
  and the new thumbnail could fail where the old one passed. Decision: both stages return their last successful
  outputs, without a provider call, when that run is newer than the last `storyboard` run (`thumbnail` also needs
  empty `compliance_feedback()`). Rejected: comparing `content_updated_at`, which a picture-only fix changes.
