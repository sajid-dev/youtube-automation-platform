# Feature Specification: End-to-End AI YouTube Production and Publishing Automation

**Feature ID**: 000 · **Original IDs**: Shared; US2; SC-001–012 · **Status**: 14 of 15 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

**Feature Branch**: `001-youtube-automation-pipeline` (spec directory; no feature branch created,
work is on `main`)

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "Review and update the existing product specification for the
AI-powered YouTube automation platform. Treat PROJECT_REQUIREMENTS.md as the authoritative source.
Specify the complete end-to-end automation system: niche discovery and topic research, multiple
channels, daily scheduling of three videos, Shorts and long-form production, script and
storyboard, images and selected video clips, voiceover and captions, thumbnail and metadata,
FFmpeg rendering, quality validation, Google Drive organization, human approval, YouTube upload
and publishing, budget and cost tracking, local Docker deployment, and failure handling and
recovery. For each major feature define purpose, user stories, functional requirements, inputs and
outputs, business rules, failure scenarios, and acceptance criteria."

**Authoritative source**: `PROJECT_REQUIREMENTS.md` (repository root). Where this spec and that
file disagree, that file wins; contradictions found while writing this spec are resolved in the
"Resolved Contradictions" section and remaining decisions are listed under "Open Questions".

**Governing constitution**: `.specify/memory/constitution.md` v1.0.0.

## Clarifications

### Session 2026-12-02

- Q: How should the Operator approve or reject videos? → A: The system sends an outbound
  notification with Drive links; the Operator approves or rejects on a form page served only on
  the local computer. No inbound internet access to the system is opened.
- Q: Which sources should niche discovery and topic research use? → A: Public YouTube data
  (search results, view counts, channel sizes) plus an AI model with built-in web search for
  sources. No Google Trends and no paid keyword or SEO tools.
- Q: Which providers should be first for text, images, and video clips? → A: Anthropic Claude for
  text (research, scripts, checks, metadata); fal.ai for images and video clips; ElevenLabs for
  voiceover (already approved). Specific models are chosen in configuration.
- Q: Should the per-video cost cap differ for Shorts and long-form videos? → A: Yes. Default caps
  are $5 per Short and $10 per long-form video, with a $30 global daily cap; the default mix
  therefore spends at most $20 on videos, leaving $10 for research and retries.
- Q: How should the Google sign-in app used to authorize channels and Drive be set up? → A: The
  Operator's own Google sign-in app is set to "In production" without Google verification; the
  Operator accepts the "unverified app" warning once per authorization, and authorizations do not
  expire weekly.

### Architecture update 2026-12-02 (PROJECT_REQUIREMENTS.md "Next.js Web Application")

- Approved decision (not a clarification question): a Next.js + TypeScript web application becomes
  the Operator's interface and authenticated application API. n8n stays the only automation
  engine, PostgreSQL the only source of truth, the renderer the only place FFmpeg runs, and Drive
  the asset store. The web application runs as one more service in the same Docker Compose
  deployment.
- Effect on Q1 above: the "form page served only on the local computer" is now the web
  application on `127.0.0.1`. Everything else in Q1 stands: outbound notifications only, no inbound
  internet access, decisions recorded only after a login.
- Script and storyboard review (responsibility 5) is a read-only view of the generated files in
  this version. It is not a new approval gate; the only approval gates remain those in F12.
- Provider configuration (responsibility 11) covers provider and model choice, parameters, prices,
  and quotas. Provider API keys and OAuth tokens are still entered only in n8n credentials, never
  in the web application.

### Operator decision 2026-12-06 (one time zone)

- Approved decision (not a clarification question): the `timezone` setting on the web Settings page
  (General) is the one place the time zone is set. Planning, the budget day, the daily start time,
  scheduled jobs (authorization check 05:00, daily summary 23:55), the daily backup time and the times
  shown on the web pages all follow it, and changing it needs no restart. `.env` no longer has `TZ` or
  `GENERIC_TIMEZONE`; the containers, n8n, the database and the logs run in UTC, and a time written
  in a notification (such as when a video is scheduled to go public) is shown in the setting (FR-1718).

## User Scenarios & Testing *(mandatory)*

**Actor**: the **Operator** — the single person who installs and runs the system, approves niches
and channels, reviews videos, and decides what becomes public. There are no other user roles.

### User Story 2 - Produce a review-ready video for one channel (Priority: P1)

For an active channel with an approved niche, the system picks a suitable topic, researches it,
writes and checks a script, plans scenes, generates images, selected video clips, voiceover,
captions, thumbnail, and metadata, renders the final video, validates it, and files every artifact
in that video's own Google Drive folder — without the Operator doing anything.

**Why this priority**: this is the core value of the product.

**Independent Test**: with one active channel (using a test niche and mock or real providers),
trigger production of one Short and one long-form video and confirm each reaches "ready for
review" with a complete Drive folder and a passing quality report.

**Acceptance Scenarios**:

1. **Given** an active channel and enough remaining budget, **When** production of a Short is
   triggered, **Then** a 30–60 second vertical video with voiceover and captions reaches "ready for
   review" and its Drive folder contains every required artifact.
2. **Given** the same, **When** production of a long-form video is triggered, **Then** a 5–10
   minute horizontal video reaches "ready for review" with a complete Drive folder.
3. **Given** no topic for the channel passes selection rules, **When** production is due, **Then**
   no video is produced for that slot and the skip and its reason are recorded.
4. **Given** a rendered video fails quality validation, **When** validation completes, **Then** the
   video is not sent for review and the failure reasons are recorded and reported.

---

### Edge Cases

- No eligible channel exists (none active, none authorized): the day's production is skipped and
  the Operator is notified.
- Fewer suitable topics than slots: unfilled slots are skipped, never padded with weak topics.
- Daily budget runs out part-way: videos already in progress stop at the next paid step and are
  marked budget-blocked; they may resume the next budget day if the Operator allows it.
- Voiceover length falls outside the format's duration range: the script is adjusted and the
  voiceover regenerated, within the retry and budget limits; otherwise the video fails.
- A selected video clip cannot be generated (failure or cost): the scene falls back to an image
  with a motion effect.
- A video is waiting for review when its topic becomes outdated: the Operator rejects it; the
  system never publishes it automatically.
- YouTube upload quota is exhausted: uploads wait until the quota resets and the Operator is told.
- A channel's authorization is revoked or expires: uploads for that channel stop, its new slots
  are withheld, and the Operator is told to re-authorize.
- Google Drive is unavailable or full: production pauses before saving, retries, and notifies;
  no stage is marked complete until its files are stored.
- Two copies of the same video folder or upload would be created by a retry: prevented by the
  video's unique production key and recorded upload state.
- The Operator changes caps or the daily mix mid-day: the change applies to steps not yet started.
- A provider's price changes: the Operator updates configured pricing; estimates use the new value
  from then on; past cost records are not rewritten.

## Requirements *(mandatory)*

### Approved Configuration (binding constraints from PROJECT_REQUIREMENTS.md)

| Setting | Approved value | Configurable |
| ------- | -------------- | ------------ |
| Niche discovery | AI-driven, no fixed niche list | — |
| Channel structure | Separate YouTube channel per approved niche | — |
| Daily production | 3 videos total across all channels | Yes |
| Initial daily mix | 2 Shorts + 1 long-form | Yes |
| Shorts duration | 30–60 seconds | Yes |
| Long-form duration | 5–10 minutes | Yes |
| Visuals | AI-generated images plus selected AI-generated video clips | — |
| Voiceover | AI text-to-speech, ElevenLabs initially, replaceable | Yes (provider) |
| Captions | SRT, VTT, JSON | — |
| Orchestration | Self-hosted n8n | — |
| Hosting | Local computer using Docker | — |
| Structured state | PostgreSQL | — |
| Asset storage | Google Drive | — |
| Rendering | FFmpeg in a dedicated rendering service | — |
| Publishing | Manual human approval required | — |
| Default upload privacy | Private until explicitly approved for public | — |
| Target cost per video | $5–$10 | Yes |
| Global daily AI budget | $30 at installation; no maximum; $100 if not set | Yes |

**Initial AI providers (clarified 2026-12-02)**: Anthropic Claude for text generation and
checking; fal.ai for images and video clips; ElevenLabs for voiceover. Each stays replaceable
through configuration (FR-605, FR-702); model choices and prices are configuration values, not
part of this spec.

The named technologies above are approved product constraints, not open design choices. The rest
of this specification describes behavior and avoids prescribing how it is built.

**Shared definitions**

- **Eligible channel**: active, linked to an approved niche, authorization verified, not paused.
- **Slot**: one planned video for a given date, format, and channel.
- **Production key**: channel + production date + slot number; unique per video.
- **Paid step**: any step that calls a provider that charges for usage.
- **Budget day**: the 24-hour period in the configured budget timezone.
- **Review package**: preview link, title, description, tags, thumbnail, quality report, cost
  report, and research sources for one video.

### Functional Requirements

Requirements are grouped by feature. Numbers use the feature number as a prefix (FR-1xx is
feature 1, and so on). Business rules are BR-xxx and acceptance criteria AC-xxx.

### Key Entities *(include if feature involves data)*

- **Niche**: a content area; status (recommended, approved, rejected, retired), scores, rationale,
  content pillars, evidence, suggested channel names and the chosen channel name.
- **Niche Evidence**: a source reference supporting a niche recommendation (link, summary,
  retrieval date).
- **Channel**: a YouTube channel; YouTube channel ID, credential reference, linked niche, settings,
  branding, Drive folder IDs, eligibility status.
- **Content Pillar**: a recurring theme within a niche used to generate topics.
- **Topic**: a proposed or used video subject for a channel; similarity fingerprint; status
  (candidate, selected, used, rejected) and rejection reason.
- **Daily Plan / Slot**: the day's planned videos; date, format, channel, slot number, status, skip
  reason.
- **Video**: one production, identified by its production key; format, topic, current stage,
  status history, Drive folder ID.
- **Stage Run**: one attempt at one stage for one video; status, start and end time, error, outputs.
- **Asset**: a stored file for a video; type, Drive file ID, version, prompt version where relevant.
- **Approval**: a recorded decision on a niche, channel link, or video version; decision, reviewer,
  time, reason, reviewed version.
- **Upload**: the YouTube delivery of a video; YouTube video ID, URL, privacy, schedule, status
  history.
- **Cost Entry**: one paid call; provider, model, channel, video, stage, attempt, run, route, step,
  units used (tokens and others), estimated and actual cost.
- **Budget Settings and Provider Pricing**: per-format video caps, global daily cap, channel
  budgets (amount and period: day, month or year), approved alternatives, prices per provider and
  model.
- **Provider Settings**: which provider and model is active for each capability, optionally per
  channel.
- **Daily Manifest / Daily Summary**: per-channel and global records of each day's production,
  outcomes, and costs.
- **Failure Event**: a recorded failure with context and notification status.
- **Web Account**: a person who signed up to the web application; username, name, scrypt password
  hash, status (active or disabled) and the tasks the Operator granted (none for a viewer) (FR-1719).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On at least 90% of days over a 30-day period with an eligible channel and sufficient
  budget, all 3 planned videos reach "ready for review" within 6 hours of the daily start time.
- **SC-002**: Zero videos become public without a recorded approval for the exact version
  published.
- **SC-003**: Over 30 days, no video costs more than its format's cap, the average cost per video
  is $10 or less, and no paid step ever starts once a cap would be exceeded.
- **SC-004**: 100% of videos sent for review meet the format's duration and orientation, have
  audible narration, and have captions within the timing tolerance.
- **SC-005**: Zero duplicate uploads and zero uploads to the wrong channel.
- **SC-006**: After an unexpected restart, at least 95% of in-progress videos finish without manual
  cleanup and without paying again for completed steps; services are healthy within 10 minutes.
- **SC-007**: The Operator can review and decide on a video in 5 minutes or less on average, using
  only the review package.
- **SC-008**: 100% of review-ready videos have a complete folder of required files, and every cost
  report matches recorded costs to the cent.
- **SC-009**: The Operator can switch the voiceover provider through configuration alone and get a
  review-ready video the same day.
- **SC-010**: A new installation, following only the guide, produces its first review-ready video
  within 2 hours of starting (excluding time waiting on YouTube or provider account approvals).
- **SC-011**: Permanent failures reach the Operator within 5 minutes.
- **SC-012**: At least 70% of review-ready videos are approved after the first 2 weeks of operation.

## Assumptions

- One Operator runs and reviews everything. Other people may sign up to the web application; they see
  everything read only and do only the tasks the Operator grants them (FR-1719). No tenants.
- The computer is on and connected to the internet during the production window; missed runs
  catch up on the next start within the same day.
- The Operator already has, or will create, the YouTube channels, a Google account with enough
  Drive storage, and accounts with the AI providers (including ElevenLabs).
- Channels used for custom thumbnails are verified by the Operator as YouTube requires.
- The Operator creates their own Google Cloud project and sign-in app; this spec does not define
  any account, credential, or channel ID values.
- Default content language is English; each channel can set its own.
- Videos use narration and visuals only; no background music in the first version.
- Research uses only public YouTube data and AI web search; demand is judged from YouTube view
  and upload statistics, not from search-volume tools.
- Default caps are $5 per Short, $10 per long-form video, and $30 per day until the Operator
  changes them.
- Budget day and daily start time use the Operator's local timezone, set explicitly in
  configuration: the `timezone` setting on the web Settings page, the only place it is set (FR-1718).
- Intermediate files are kept in Drive until the Operator decides a cleanup policy.
- Reviews require the Operator to be at the local computer; approving from a phone is not
  supported in the first version.

### Out of Scope

- Commercial SaaS features and multiple tenants. Web application accounts are limited to viewers and
  per-task permissions granted by the Operator (FR-1719); no per-account data scope, no external
  identity provider, no password reset by e-mail.
- Business intelligence beyond the admin dashboard's charts (F17, FR-1714), data export, and external
  analytics services.
- Automatic YouTube channel creation.
- Comment moderation, community posts, and audience engagement.
- Additional services or cloud infrastructure beyond the local Docker setup.

### Resolved Contradictions

1. **Upload order vs. private default**: requirements list human review (step 15) before upload
   (step 16) but also say uploads are private until approved. Resolved: review happens on the
   Drive review package; after approval the video is uploaded as private, then made public or
   scheduled per the approval. A private upload never happens without approval.
2. **Daily target vs. quality**: "3 videos per day" vs. "never generate low-quality content to meet
   the target". Resolved: 3 is a ceiling; slots are skipped instead of lowering standards.
3. **Shorts thumbnails**: requirements ask for a thumbnail per video, but YouTube may not accept
   custom Shorts thumbnails. Resolved: always generate and store; apply where allowed.
4. **Research costs vs. per-video budget**: niche and topic research is not always tied to a video.
   Resolved: recorded separately and counted toward the global daily cap.
5. **On-demand runs vs. the daily total**: an on-demand video could have pushed a day past 3 videos.
   Resolved: on-demand videos take one of the date's slots within the configured total and mix
   (FR-307); they never add to it.

### Open Questions

These have working defaults in this spec; confirm or change them with `/speckit-clarify`.

1. **Notification channel**: which outbound channel carries review and failure notifications
   (email by default, or an outbound-only message to Telegram or similar)? Approval itself is
   settled (local form).
2. **Captions style**: burned-in captions on Shorts only (default), on both formats, or neither?
3. **Background music**: none in the first version (default), or licensed or AI-generated music?
4. **Niche discovery**: how often to run automatically (default: on demand only) and how much of
   the daily budget it may use per run?
5. **Channel allocation**: weighted with long-form rotation (default), or fixed per channel?
6. **Failed slots**: leave unfilled (default) or refill the same day when budget and time allow?
7. **Intermediate file retention**: keep indefinitely (default) or delete after publishing plus a
   set number of days?
8. **Content languages**: English only at first, or other languages from day one?
9. **Publishing a private video later**: should the Operator be able to approve public visibility
   for a video already uploaded as "approved, keep private" (default: no; it stays private unless
   changed in YouTube Studio, outside the system)?

## Requirements Traceability

| PROJECT_REQUIREMENTS.md section | Covered by |
| ------------------------------- | ---------- |
| 1. Objective (end-to-end, local Docker, maintainable, cost control) | F1–F16, US1–US7 |
| 2. Approved configuration | Approved Configuration table; FR-301–302, FR-401–402, FR-701, FR-1402 |
| 3A. Niche discovery and research | F1 (FR-101–112), FR-1201 |
| 3B. Multiple channels | F2 (FR-201–209), BR-201 |
| 3C. Daily production | F3 (FR-301–307), FR-109 |
| 3D. Pipeline stages 1–17 | FR-404; F1, F5–F10, F12, F13 |
| 3D. Replaceable providers, ElevenLabs first | FR-605, FR-701–702 |
| 3E. Google Drive organization, manifest, summary | F11 (FR-1101–1106) |
| 3F. Budget and cost controls | F14 (FR-1401–1410), BR-302 |
| 3G. Local Docker infrastructure | F15 (FR-1501–1508) |
| 3H. Reliability, security, quality | F10, F15, F16, FR-205, FR-207, FR-1204, BR-1301 |
| 4. Workflow principles | Approved Configuration; FR-901, FR-1105, BR-1101, F12 |
| 5. Scope boundaries | Out of Scope; Assumptions |
| Next.js Web Application — Approved Architecture Update | Architecture update 2026-12-02; US8; F17 (FR-1701–1711, FR-1717); FR-1203; FR-1505 |
