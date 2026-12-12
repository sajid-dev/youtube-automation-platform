# Implementation Plan: YouTube publishing

**Feature ID**: 013 · **Original IDs**: F13 · **Status**: 5 of 5 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 5. YouTube OAuth and publishing integration

- **Onboarding** (runbook `docs/runbooks/channel-onboarding.md`): Operator creates the channel by
  hand → fills `ui-channel-onboarding` → creates the channel's YouTube OAuth credential in n8n
  (choosing the right channel on Google's consent screen, accepting the "unverified app" warning)
  → duplicates `int-youtube-adapter.template.json`, selects that credential, saves the workflow ID
  on the form → presses "verify", which runs `ops-auth-health`: `channels.list?mine=true` must
  return the stored channel ID before the channel becomes `active`.
- **Upload** (`stage-upload`): check quota → adapter channel check → set `publications.status =
  uploading` and `upload_intent_at` → if an earlier intent exists without a video ID, look for a
  private upload on this channel created after that intent, with the same title and a duration
  within 1 second of the final video, and adopt it → otherwise `upload_video` with title,
  description, tags, category, language, `privacyStatus=private` (always explicit; never with
  `publishAt`),
  `selfDeclaredMadeForKids`, `containsSyntheticMedia` → store `youtube_video_id` and URL at once →
  `captions.insert` (SRT, channel language) → `thumbnails.set` (Shorts: failure ignored).
- **Publish** (`stage-publish`, polled each tick): `videos.list` until processing succeeds or
  fails → re-validate approval (decision, not void, hashes match) → `now`: update privacy to
  public; `scheduled`: set `publishAt` (privacy stays private; if the chosen time has already
  passed, publish now); `keep_private`: stop → set status, record `published_at`, notify. Upload
  never sets `publishAt`, so nothing can become public without this re-check. If the re-check
  fails, no privacy change is made: the video stays private on YouTube, the publication becomes
  `failed` with `approval_invalid`, and the Operator is notified.
- Quota costs and daily limits per bucket are rows in `provider_quotas`; `int-youtube` increments
  `quota_usage` and defers calls that would exceed the limit until the Pacific-midnight reset.
- Status (Milestone 6): implemented and tested against the mock adapter; no live YouTube call has
  been made. A used-up quota puts the stage into `waiting` until the reset.
