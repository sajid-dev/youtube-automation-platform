# Feature Specification: End-to-End AI YouTube Production and Publishing Automation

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

### Operator decision 2026-12-06 (channel names per niche)

- Approved decision (not a clarification question): niche discovery suggests 3 to 5 channel names
  for every recommended niche. The Operator picks one of them, or types another, when approving the
  niche, and may change it until a channel is registered for the niche. Channel onboarding uses the
  chosen name as the channel's display name and derives the slug from it unless the Operator types
  other values in the onboarding form (FR-209). Later the same day: the Operator can ask the AI for
  more names for a recommended niche, or an approved one without a channel, with a button on the
  niche's page; new names are added to the earlier ones (at most 10 kept). 2026-12-07: the approved
  niche's page opens the n8n onboarding form with that niche and its chosen name and slug filled in,
  so the form skips the niche choice (FR-209).

### Operator decision 2026-12-07 (channel workflow from the niche page)

- Approved decision (not a clarification question): an approved niche's page creates the channel's
  YouTube adapter workflow in n8n with one button (Create workflow), together with the channel's empty
  YouTube sign-in credential; the button is disabled once the workflow exists, and the page shows its
  ID with a link to it in n8n. From then on the channel name is locked: it no longer changes with
  Change the name, and the Register form takes the niche's workflow by itself (registration is offered
  only once the workflow exists). "Force change name" still renames: the niche, and a registered
  channel's display name and slug, get the new name; a new adapter workflow is created and published
  for the new slug and the channel uses it; the old workflow is archived. The YouTube sign-in
  credential is kept, so no new sign-in is needed; Drive folders keep their names. A forced rename is
  refused while a video of the channel is in production or waiting to publish (FR-209, FR-210). The
  workflow is made through n8n's own API, switched on inside the stack for this only, with a key
  limited to creating, publishing and archiving credentials and workflows.

### Operator decision 2026-12-06 (one time zone)

- Approved decision (not a clarification question): the `timezone` setting on the web Settings page
  (General) is the one place the time zone is set. Planning, the budget day, the daily start time,
  scheduled jobs (authorization check 05:00, daily summary 23:55), the daily backup time and the times
  shown on the web pages all follow it, and changing it needs no restart. `.env` no longer has `TZ` or
  `GENERIC_TIMEZONE`; the containers, n8n, the database and the logs run in UTC, and a time written
  in a notification (such as when a video is scheduled to go public) is shown in the setting (FR-1718).

### Operator decision 2026-12-06 (setup guide in the web application)

- Approved decision (not a clarification question): the web application gets a Setup page that
  shows the nine runbooks of `docs/runbooks` as tabs in the order an installation needs them
  (installation, web application, Google and channels, provider keys, prices and quotas, start and
  stop, backups, failure recovery, credential rotation). The runbook files stay the source and are
  shown unchanged. Each tab adds the checks the stack can see for itself, each linking to the page
  where that step is done. Steps outside the stack (Google Cloud, n8n credentials, Docker) are still
  done by following the runbook (FR-1717).

### Operator decision 2026-12-07 (lower AI cost)

- Approved decision (not a clarification question): one niche discovery run cost $0.78, $0.62 of it
  one web research call whose search results are read back as input tokens. To lower the cost
  without changing the outcome: web research runs on Claude Sonnet 5.5 and extraction (research
  notes to structured data) on Claude Haiku 5.5 at low effort, each through its own model route;
  evaluation, scripts and checks stay on Claude Opus 5.5. Discovery makes at most 3 searches and
  drops candidates that mean the same as a known niche before evaluating them (FR-111). A video's
  research reuses the channel's earlier research on a topic of similar meaning and then searches
  less (FR-112). Calls with short answers reserve a smaller output budget (FR-1410). The meaning
  checks use the vector database and need an active embedding provider; without one, discovery and
  research work as before.

### Operator decision 2026-12-07 (channel budgets per day, month or year)

- Approved decision (not a clarification question): a channel's own budget is set for a day, a month
  or a year, chosen per channel (default: day). The period is the calendar day, month or year in the
  configured time zone; charges since its first day count, retries included. The global daily cap
  and the per-video caps are unchanged and still apply to every channel. To keep the daily cap
  meaningful, each channel budget counts as its average per day (a month as 30 days, a year as 365)
  and together they may not exceed the daily cap (FR-1406, FR-1411).

### Operator decision 2026-12-07 (model usage per run)

- Approved decision (not a clarification question): the web application gets a Model usage page that
  lists every run that used a paid model (a niche discovery, a channel-name request, or one video's
  production) with its calls, and for each call the step, model, attempt, input and output tokens,
  other units (web searches, embedding tokens, voice characters, images, video seconds), and the
  estimated and actual cost. Every paid call records the run it belongs to, its configuration route
  and its step, so the page reads stored records only; calls made before this change are linked to a
  run by its recorded start and end (FR-1412).

### Operator decision 2026-12-07 (periods up to three years)

- Approved decision (not a clarification question): the Overview, Trends, Model usage and Events
  pages can be filtered over the last 7, 30 or 90 days, 1 year or 3 years (the Overview also today).
  Past 90 days the trend charts add up weeks (Monday first), past a year calendar months, so a chart
  stays readable; totals always count every day of the period (FR-1702, FR-1714, FR-1716, FR-1412).
- Approved decision, same day: besides the preset ranges, the Operator can choose Custom and enter a
  date and time range (From and To, shown only for Custom, to the minute, in the production timezone, at most three years: a date to the same
  date three years on). A range of up to 3 days charts per hour, up to 92 days per day, up to 367
  days per week, beyond that per month. A preset of N days covers the whole budget days, today
  included. A range that cannot be used (start after end, one end missing, longer than three years)
  is refused with the reason and the page shows its default period.
- Approved decision, same day: the Overview keeps one per-channel table, the one that follows the
  chosen period; it also shows each channel's own budget (per day, month or year) and what is left of
  it now. The separate today-only "Spend by channel" table is removed.
- Approved decision, same day: the Overview has no action buttons; "Run niche discovery" is only on
  the Niches page. The Overview is laid out as four headline cards (awaiting review, needing
  attention, pending decisions, active channels), today's production (one bar of today's videos by
  status and the first videos) beside the daily budget meter, the period totals, and recent
  publications beside recent events (FR-1702).

### Operator decision 2026-12-07 (numbered pages)

- Approved decision (not a clarification question): long lists are paged 50 rows at a time with
  numbered pages (first, previous, the pages around the current one, next, last) and say which rows
  of how many are shown, keeping every filter: the event log, videos, topics, niches and the runs
  of Model usage. The Review page says how many niches and videos wait in all and links to the full
  lists when it shows only the first ones (FR-1716). Clear on a filter form empties every field,
  dropdowns and the custom range included, and shows the unfiltered list.

### Operator decision 2026-12-07 (accounts with permissions)

- Approved decision (not a clarification question), superseding the single-sign-in rule (BR-1702, the
  Assumption "one Operator ... no other users" and the Out of Scope entry on accounts and roles for the
  web application only): anyone who can reach the web application may sign up. A new account is a
  **viewer**: it reads every page and can do nothing that changes data, starts an AI run or costs money
  (FR-1719). No approval is needed to sign up.
- Approved decision, same day: the Operator's sign-in from `.env` stays the **admin**, with full access.
  Only the admin has a Users page, where it grants each account permissions task by task (discover
  niches, decide niches, channel names, manage channels, produce videos, review videos, edit settings,
  run operations) and can disable or enable an account. Managing accounts is never grantable.
- Approved decision, same day: every account sees the same data, all of it; accounts differ only in
  what they may do. There is no per-channel or per-account data scope.
- Approved decision, same day: the sidebar shows the signed-in account's name and role (Admin, Viewer,
  Contributor with n of 8 tasks, or Operator with all 8) instead of a fixed "Operator".

### Operator decision 2026-12-09 (stories are approved before a video is made)

- Reason: scripts that failed their check, or that the Operator would not publish, were only seen after money
  had gone into images, voice and video.
- Approved decision: a **story** is a video's topic, research, script, script check and storyboard. It is shown
  on its own web page, per channel, and images, voice, clips and video are made **only from an approved story**.
- Approved decision: the Operator enters how many stories (Shorts and long-form) to write for a channel. The
  daily plan no longer creates videos by itself unless `daily_plan_enabled` is turned on.
- Approved decision: a waiting story can be approved, sent back with notes (a new script and storyboard are
  written) or rejected (no video is made).

## User Scenarios & Testing *(mandatory)*

**Actor**: the **Operator** — the single person who installs and runs the system, approves niches
and channels, reviews videos, and decides what becomes public. There are no other user roles.

### User Story 1 - Install and run the system locally (Priority: P1)

The Operator installs the system on their own computer by following the documentation, provides
provider accounts and credentials once, and gets all services running and healthy. If the
computer restarts, the system comes back on its own with no lost data.

**Why this priority**: nothing else works without a running, recoverable installation.

**Independent Test**: on a clean machine, follow the installation guide, start the system, confirm
every service reports healthy, restart the machine, and confirm it returns to healthy with the
same data.

**Acceptance Scenarios**:

1. **Given** a clean computer with the prerequisites from the guide, **When** the Operator follows
   the installation steps, **Then** all services start and report healthy without undocumented
   steps.
2. **Given** a running system with production data, **When** the computer restarts, **Then** all
   services return to healthy automatically and all prior data is intact.
3. **Given** a database backup, **When** the Operator follows the restore procedure on an empty
   installation, **Then** the system state matches the backup.

---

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

### User Story 3 - Review, approve, and publish (Priority: P1)

The Operator is notified when a video is ready, opens a review package (preview, title,
description, tags, thumbnail, quality report, cost report), and approves or rejects it. Approved
videos are uploaded privately to the correct channel and then made public (immediately or at a
time the Operator picks). Nothing becomes public without the Operator's recorded approval.

**Why this priority**: publishing is the end goal, and the approval gate is a non-negotiable
safety control.

**Independent Test**: take a review-ready video, approve it, and confirm it appears on the correct
channel as public with the approved metadata; take another, reject it, and confirm it is never
uploaded publicly.

**Acceptance Scenarios**:

1. **Given** a review-ready video, **When** the Operator approves it for publishing, **Then** it is
   uploaded to its own channel, made public as chosen, and its YouTube ID and URL are recorded.
2. **Given** a review-ready video, **When** the Operator rejects it with a reason, **Then** it is
   not made public and the reason is recorded against the topic.
3. **Given** a video awaiting review, **When** no decision is made, **Then** it stays private or
   unpublished indefinitely and the Operator receives reminders; nothing is published.
4. **Given** an approved video whose files or metadata change before publishing, **When** the
   publish step runs, **Then** publishing is refused and the video returns to review.

---

### User Story 4 - Stay within budget and see what everything costs (Priority: P2)

The Operator sets a per-video cost cap and a global daily cap. The system checks remaining budget
before every paid step, stops or uses a pre-approved cheaper alternative when a limit would be
exceeded, and reports costs per provider, model, channel, and video.

**Why this priority**: uncontrolled AI spend is the main financial risk.

**Independent Test**: set a low daily cap, trigger production, and confirm no paid step starts once
the cap would be exceeded, the affected video is marked budget-blocked, and the Operator is
notified; confirm the cost report matches the recorded costs.

**Acceptance Scenarios**:

1. **Given** remaining daily budget is lower than the next step's estimated cost, **When** that
   step is due, **Then** it does not run, the video is marked budget-blocked, and the Operator is
   notified.
2. **Given** a step that is retried, **When** each attempt is paid, **Then** every attempt is
   recorded and counted toward the caps.
3. **Given** a completed day, **When** the daily summary is produced, **Then** it shows spend by
   provider, model, channel, and video, compared with the caps.
4. **Given** a channel with a monthly budget whose charges since the first of the month leave less
   than the next step's estimated cost, **When** that step is due, **Then** it does not run, the video
   is marked budget-blocked, and the Operator is notified; charges of earlier months do not count.

---

### User Story 5 - Recover from failures without losing work or paying twice (Priority: P2)

When a provider fails, the internet drops, or the computer restarts mid-production, the system
retries what can be retried, notifies the Operator of what cannot, and resumes each video from
its last completed step. It never creates a duplicate video for the same slot or uploads the same
video twice.

**Why this priority**: daily unattended production is only useful if interruptions do not need
manual cleanup.

**Independent Test**: interrupt production mid-way (stop the system during image generation),
restart, and confirm the video resumes from the interrupted step and completed steps are not
repeated or re-billed.

**Acceptance Scenarios**:

1. **Given** a provider returns a temporary error, **When** the step runs, **Then** it is retried
   with increasing delays up to the configured limit and succeeds or fails with a notification.
2. **Given** the system stopped during production, **When** it restarts and recovery runs,
   **Then** each unfinished video continues from its last completed step.
3. **Given** the daily schedule is triggered twice, **When** both triggers run, **Then** only one
   set of videos is produced.
4. **Given** an upload was interrupted, **When** it is retried, **Then** the channel ends up with
   exactly one copy of the video.

---

### User Story 6 - Daily production across multiple channels (Priority: P2)

Each day the system plans three videos in total (initially two Shorts and one long-form) across
all eligible channels, following each channel's configured allocation, and keeps every channel's
content, branding, voice, files, and uploads separate.

**Why this priority**: multi-channel operation is required, but one channel already delivers value.

**Independent Test**: with two active channels, run one day's schedule and confirm three videos
total are planned, allocated per configuration, produced with each channel's own settings, filed
under each channel's own folders, and (after approval) uploaded only to their own channel.

**Acceptance Scenarios**:

1. **Given** two eligible channels and default settings, **When** the daily schedule runs, **Then**
   exactly three slots are planned in total (two Shorts, one long-form), not three per channel.
2. **Given** a channel is paused or its authorization has expired, **When** the schedule runs,
   **Then** that channel receives no slots and the Operator is told why.
3. **Given** a video for channel A, **When** it is uploaded, **Then** it can only go to channel A;
   if the connected account is not channel A, the upload is refused.

---

### User Story 7 - Discover niches and set up channels (Priority: P3)

The Operator asks the system (or lets it run on a schedule) to research possible niches without a
fixed list. The system returns ranked recommendations with evidence. The Operator approves a niche
and either links it to an existing authorized channel or creates a new YouTube channel by hand and
onboards it with the documented procedure.

**Why this priority**: needed to start and expand, but happens far less often than daily
production.

**Independent Test**: run niche discovery, confirm a ranked list with scores, evidence, and sources
is produced; approve one, link it to a channel, and confirm the channel becomes eligible for
production.

**Acceptance Scenarios**:

1. **Given** discovery is run, **When** it completes, **Then** the Operator receives ranked niche
   recommendations, each with scores on all evaluation criteria, content pillars, example topics,
   and source references.
2. **Given** a recommended niche, **When** the Operator has not approved it, **Then** no channel
   produces content for it.
3. **Given** an approved niche needs a new channel, **When** the Operator follows the onboarding
   procedure, **Then** the channel is registered with its YouTube channel ID, its own credential
   reference, and its own Drive folder tree, and becomes eligible after authorization is verified.
4. **Given** a recommended niche with suggested channel names, **When** the Operator approves it
   with one of the names or a typed one, **Then** the niche keeps that channel name, the name can
   change until a channel is registered for the niche, and onboarding without a typed display name
   registers the channel under that name and its slug.

---

### User Story 8 - Operate the system from a local web application (Priority: P2)

The Operator opens one local web application, signs in, and from there sees today's production,
reviews niches, channel links and videos (with the rendered video, captions, thumbnail, script,
storyboard, quality and cost reports), approves or rejects them, manages channels, starts niche
discovery, retries or abandons failed videos, follows every video's stage history, and changes
budget, schedule, and provider settings. All work still happens in the automation engine; the web
application only shows state and sends the Operator's requests.

**Why this priority**: approval and recovery work without it (they are specified in F12 and F16),
but daily operation is much faster and safer from one place than from email links, forms, and
the automation editor.

**Independent Test**: on the test stack, sign in, approve a mock video from its review page, and
confirm the approval row, the status change, and the publication follow exactly as when the
decision is made through the automation engine directly; confirm that without a login every page
and API is refused.

**Acceptance Scenarios**:

1. **Given** the Operator is not signed in, **When** any page or application API is requested,
   **Then** it is refused (pages redirect to sign-in, APIs answer 401) and nothing is changed.
2. **Given** a video awaiting review, **When** the Operator opens it in the web application,
   **Then** the full review package (FR-1203) is shown, including a playable preview, and the
   decision records an approval with the reviewed version (FR-1204).
3. **Given** a video changed after the Operator opened its review page, **When** the Operator
   submits a decision, **Then** the decision is refused as outdated and nothing is recorded.
4. **Given** any video, **When** the Operator opens its history, **Then** every stage attempt,
   status change, error, cost, and publication event is listed with time and a link to the
   automation engine's execution record.
5. **Given** the Operator changes a cap above the approved maximum in the settings page, **When**
   they save, **Then** the change is refused with the reason and the old value stays.
6. **Given** production is running, **When** the Operator pauses it on the operations page, **Then**
   no new video is claimed until they resume it, and both actions appear in the event log.
7. **Given** several failed videos, **When** the Operator retries them together, **Then** each one
   continues from its failed stage and the answer lists the outcome per video.
8. **Given** the last 30 days of production, **When** the Operator opens the trends page, **Then**
   spend, output, failures and approval rates are charted per day and per channel and match the
   stored records.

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

#### F1. AI niche discovery and topic research

**Purpose**: find niches worth a channel, and pick and research a good topic for each video.

**Inputs**: discovery request (on demand or scheduled); available research sources; existing
niches, channels, and content history; approved budget.
**Outputs**: ranked niche recommendations with scores, rationale, content pillars, example topics,
suggested channel names, and evidence; per-video selected topic with collected research sources (`research_sources.json`).

**Functional requirements**

- **FR-101**: System MUST discover candidate niches dynamically, without restricting candidates
  to a predefined niche list, using two research sources: public YouTube data (search results,
  view counts, upload frequency, channel subscriber counts) and an AI model with built-in web
  search that returns cited sources.
- **FR-102**: System MUST score each candidate niche on audience demand, competition, content
  opportunity, production feasibility (can be made with AI visuals and voiceover alone), and
  monetization potential, and MUST record the rationale for each score.
- **FR-103**: System MUST identify recurring topics and 3–7 content pillars for each recommended
  niche.
- **FR-104**: System MUST keep the evidence and source references (with retrieval date) behind
  each recommendation.
- **FR-105**: System MUST produce a ranked list of niche recommendations and notify the Operator.
- **FR-106**: Discovery MUST run on demand and MAY run on a configurable schedule.
- **FR-107**: For each slot, System MUST generate candidate topics from the channel's approved
  niche and content pillars and select the best candidate by audience interest, content
  opportunity, and fit with the format (Short or long-form).
- **FR-108**: System MUST collect sources for the selected topic and store them with the video.
- **FR-109**: System MUST reject candidate topics that duplicate or closely repeat the channel's
  published, in-progress, or rejected topics (similarity above a configured threshold).
- **FR-110**: Research MUST stay within YouTube's daily query quota; when the quota is reached,
  research pauses until it resets and reports partial results as partial.
- **FR-111**: Discovery MUST make at most 3 web searches per run and MUST NOT evaluate a candidate
  that means the same as a niche already known (cosine similarity of the name embeddings at or
  above `semantic_similarity_threshold`), except a recommended niche of the same name, which a run
  refreshes; the run lists each dropped candidate with the niche it matched.
- **FR-112**: A video's research MUST offer the channel's earlier research (last 365 days) on topics
  of similar meaning (topic embeddings, cosine similarity at least 0.75, at most 3 videos) to the
  model with the pages behind each fact, and then make at most 2 web searches; a reused page counts
  as a source only when the new research cites it, and niches flagged `fast_changing` always
  research afresh.

**Business rules**

- **BR-101**: A niche cannot produce content until the Operator approves it (see F12).
- **BR-102**: Niches that require on-camera people, or whose content is high-risk advice (medical,
  legal, financial), MUST be flagged and scored low on feasibility; they are not silently excluded.
- **BR-103**: Discovery and topic research costs are recorded and count toward the global daily
  budget (see F14).
- **BR-104**: Each factual topic MUST have at least 2 independent sources; otherwise it is not
  selected.

**Failure scenarios**: research sources unavailable (retry, then report partial results clearly
marked); no candidate passes scoring (report "no recommendation" rather than lowering standards);
no topic passes selection (skip slot with reason).

**Acceptance criteria**

- **AC-101**: Every recommendation shows all five scores, rationale, pillars, at least 3 example
  topics, and at least 3 source references.
- **AC-102**: Over 90 days, no channel has two videos whose topics exceed the similarity
  threshold.
- **AC-103**: Every produced video has a stored list of at least 2 sources.

#### F2. Multiple independent YouTube channels

**Purpose**: run several channels, one per approved niche, without mixing their data, branding,
files, or uploads.

**Inputs**: Operator-created YouTube channel; channel authorization; channel settings.
**Outputs**: registered channel record with YouTube channel ID, credential reference, Drive folder
tree, and settings; eligibility status.

**Functional requirements**

- **FR-201**: System MUST support any number of independent channels.
- **FR-202**: System MUST link each approved niche to exactly one channel, and each channel to
  exactly one active niche.
- **FR-203**: System MUST store per-channel settings: name, YouTube channel ID, credential
  reference, branding (logo, colors, fonts, intro/outro if any), voice settings, language, content
  preferences, audience setting (made for kids or not), allowed formats, allocation weight, and an
  optional channel budget for a day, month or year (FR-1411).
- **FR-204**: System MUST create and record the channel's Drive folder tree on onboarding (see F11).
- **FR-205**: System MUST verify, before marking a channel eligible and before every upload, that
  the authorized account is the channel's stored YouTube channel ID.
- **FR-206**: The repository MUST include a documented procedure for creating a channel by hand,
  authorizing it, and registering it. The procedure MUST cover setting up the Operator's own Google
  sign-in app in "In production" status without Google verification, accepting the
  "unverified app" warning, and choosing the correct channel during authorization.
- **FR-207**: System MUST check every channel's authorization and the Drive authorization before
  each daily plan; an expired or revoked authorization makes the channel ineligible and notifies
  the Operator with the re-authorization steps.
- **FR-208**: The Operator MUST be able to pause and resume a channel.
- **FR-209**: System MUST suggest 3 to 5 channel names for each recommended niche, let the Operator
  choose one of them or type another when approving the niche and change it until the channel's
  workflow is created or a channel is registered for the niche (after that only with FR-210's forced
  rename), refuse a name whose slug or Drive folder name is already used by a
  channel or by another niche's chosen name, and use the chosen name as the display name (and the
  source of the slug) of the channel onboarded for the niche unless the Operator types other values.
  On the Operator's request the system MUST suggest up to 5 more names for a recommended niche or an
  approved niche without a channel, avoiding the niche's earlier suggestions and names in use, run at
  most one such request per niche at a time, count its cost against the niche discovery budget, and
  keep at most 10 suggestions per niche, newest first.
- **FR-210**: For an approved niche with a chosen channel name, System MUST let the Operator create
  the channel's YouTube adapter workflow in n8n from the niche's page, once: an empty YouTube sign-in
  credential for the channel (unless the niche already has one) and the adapter workflow bound to it
  and published, both named for the channel's slug. Registering the niche's channel MUST use that
  workflow unless the Operator types another. The Operator MUST be able to force a new channel name
  after that: the niche, and its registered channel's display name and slug, take the new name; a new
  adapter workflow for the new slug is created and published and the channel uses it; the old one is
  archived; the YouTube credential is kept. A forced rename MUST be refused while a video of the
  channel is in production or waiting to publish, or when the name is unchanged or taken. When n8n
  fails part way, what was made for the request MUST be removed again and nothing recorded.

**Business rules**

- **BR-201**: The system never creates YouTube channels; the Operator creates them by hand.
- **BR-202**: Each channel uses its own authorization; one channel's credential is never used for
  another.
- **BR-203**: Every video, asset, cost record, approval, and upload belongs to exactly one channel.
- **BR-204**: Channel settings are never filled from another channel's settings.

**Failure scenarios**: authorization expired or revoked (channel becomes ineligible, Operator
notified); authorized account does not match stored channel ID (registration or upload refused);
Drive folder creation fails (onboarding incomplete, channel stays ineligible).

**Acceptance criteria**

- **AC-201**: With two channels, every video, file, cost, and upload is attributable to exactly one
  channel, and no file of one channel exists in another channel's folders.
- **AC-202**: An attempted upload using a mismatched authorization is refused and reported 100% of
  the time.

#### F3. Daily scheduling of three total videos

**Purpose**: plan each day's production across all eligible channels.

**Inputs**: date; eligible channels; daily mix (default 2 Shorts + 1 long-form); per-channel
allocation; remaining budget.
**Outputs**: a daily plan of slots (format, channel, slot number); a content calendar entry per
channel; recorded skips with reasons.

**Functional requirements**

- **FR-301**: System MUST plan, once per day at a configured time, the configured total number of
  videos (default 3) across all eligible channels combined.
- **FR-302**: System MUST apply the configured format mix (default 2 Shorts, 1 long-form).
- **FR-303**: System MUST distribute slots by each channel's allocation weight and allowed
  formats; with equal weights it rotates which channel gets the long-form slot day to day.
- **FR-304**: The Operator MUST be able to change the total, the mix, the run time, and the
  allocations without changing the production process.
- **FR-305**: System MUST record each planned slot in the channel's content calendar.
- **FR-306**: System MUST skip a slot, with a recorded reason, when no suitable topic exists or the
  budget cannot cover the video's estimated total cost.
- **FR-307**: The Operator MUST be able to trigger a production run for a channel and format on
  demand, subject to the same budget and approval rules. An on-demand video uses one of that date's
  slots: it is refused when the date already has the configured number of videos of that format
  (skipped slots excluded), and the daily plan allocates only the slots that remain.

**Business rules**

- **BR-301**: The daily total is a ceiling, not a quota; quality and budget take precedence.
- **BR-302**: A video starts only if its estimated total cost fits both the per-video cap and the
  remaining daily budget.
- **BR-303**: Planning the same date twice MUST NOT create additional slots.
- **BR-304**: A failed or skipped slot is not automatically refilled the same day (see Open
  Questions).

**Failure scenarios**: no eligible channels (skip day, notify); scheduler runs twice (second run
finds the existing plan); system was off at the scheduled time (plan runs on next start if still
within the same day).

**Acceptance criteria**

- **AC-301**: Over 30 days with sufficient budget and topics, every day has exactly 3 planned slots
  in total with the configured mix.
- **AC-302**: Triggering the daily plan twice for one date yields one plan.

#### F4. Shorts and long-form production

**Purpose**: produce both formats with format-specific rules from one pipeline.

**Inputs**: slot (format, channel); format settings.
**Outputs**: a video record progressing through the stages in F5–F10 to "ready for review".

**Functional requirements**

- **FR-401**: System MUST produce Shorts of 30–60 seconds in vertical 9:16 format.
- **FR-402**: System MUST produce long-form videos of 5–10 minutes in horizontal 16:9 format.
- **FR-403**: Duration ranges, scene counts, clip limits, and similar format settings MUST be
  configurable per format.
- **FR-404**: Each video MUST move through these stages in order, with status recorded for each:
  topic selection, research, script, script check, storyboard, scene and shot plan, images, video
  clips, voiceover, captions, thumbnail, metadata, render, quality validation, review, upload,
  publish tracking.

**Business rules**

- **BR-401**: A Short targets about 75–150 spoken words; a long-form video about 750–1,500 words
  (about 150 words per minute), adjusted by measured voiceover length.
- **BR-402**: A Short opens with a hook in its first 3 seconds.

**Failure scenarios**: final length outside the range (fix via script or voiceover adjustment, or
fail validation).

**Acceptance criteria**

- **AC-401**: 100% of Shorts sent for review are 30–60 seconds and vertical; 100% of long-form
  videos sent for review are 5–10 minutes and horizontal.

#### F5. Script and storyboard generation

**Purpose**: turn the researched topic into a checked script and a scene-by-scene plan.

**Inputs**: topic, research sources, channel settings (tone, language, audience), format.
**Outputs**: `script.md`; script check result; `storyboard.json` with scenes and shots.

**Functional requirements**

- **FR-501**: System MUST generate a script that fits the format's length and the channel's tone
  and language.
- **FR-502**: System MUST check each script for quality (hook, structure, clarity, length) and
  facts: every factual claim is supported by a collected source or removed.
- **FR-503**: System MUST regenerate a script that fails the check, up to a configured limit
  (default 2 attempts), then fail the video with reasons.
- **FR-504**: System MUST create a storyboard that splits the script into scenes, each with its
  narration segment, approximate timing, visual description, visual type (image or video clip),
  and any on-screen text.
- **FR-505**: System MUST create a shot plan for each scene (framing, motion, transitions) and keep
  a consistent visual style for the channel.
- **FR-506**: System MUST record which prompt version produced each script and storyboard.

**Business rules**

- **BR-501**: Scripts must not give individualized medical, legal, or financial advice and must
  not present unsupported claims as fact.
- **BR-502**: Only scenes the storyboard marks as high-value (for example the opening hook or key
  moments) are eligible for video clips, up to the format's clip limit.

**Failure scenarios**: script repeatedly fails checks (video fails, Operator notified); sources
contradict each other (claim removed or presented as disputed).

**Acceptance criteria**

- **AC-501**: Every script sent onward has a passing check result linking each factual claim to a
  source.
- **AC-502**: Every storyboard covers the full script with no gaps in narration.

#### F6. AI image and selected video clip generation

**Purpose**: create the visuals for every scene.

**Inputs**: storyboard, shot plan, channel visual style, format dimensions.
**Outputs**: images in `images/`; clips in `video_clips/`; generation records with cost.

**Functional requirements**

- **FR-601**: System MUST generate at least one image for every scene at the format's aspect ratio.
- **FR-602**: System MUST generate video clips only for scenes marked eligible, up to the
  configured per-format limit (default: 2 per Short, 4 per long-form).
- **FR-603**: System MUST fall back to an image with a motion effect for any clip that fails or
  would exceed the budget.
- **FR-604**: System MUST check each visual for basic usability (file opens, correct size, no
  obvious generation failure such as a blank frame) and regenerate failures up to a configured
  limit.
- **FR-605**: Image and clip providers MUST be replaceable through configuration.

**Business rules**

- **BR-601**: Visuals must not depict real identifiable people or trademarked logos unless the
  topic requires it and it is allowed by policy; they follow the channel style.

**Failure scenarios**: provider outage (retry, then fail stage); content refused by provider
(rewrite prompt once, then fall back or fail); cost limit (fall back for clips; fail for images).

**Acceptance criteria**

- **AC-601**: Every scene in a rendered video has a visual; no video exceeds its clip limit.

#### F7. Voiceover and caption generation

**Purpose**: narrate the script and produce synchronized captions.

**Inputs**: final script, channel voice settings, language.
**Outputs**: `voiceover.mp3` (and parts in `audio/`); `captions.srt`, `captions.vtt`,
`captions.json` (word-level timings).

**Functional requirements**

- **FR-701**: System MUST generate the voiceover with the channel's configured voice, initially
  through ElevenLabs.
- **FR-702**: Changing the voiceover provider MUST require only a configuration change.
- **FR-703**: System MUST measure voiceover length and, if outside the format's range, adjust the
  script and regenerate within the retry and budget limits.
- **FR-704**: System MUST produce captions in SRT, VTT, and JSON, aligned to the actual voiceover
  audio.
- **FR-705**: Caption timing MUST be within the configured tolerance of the spoken audio (default
  300 ms).

**Business rules**

- **BR-701**: Caption text matches the spoken words; it is not a separate paraphrase.

**Failure scenarios**: TTS outage or quota (retry, then fail stage); alignment fails (re-run once,
then fail validation).

**Acceptance criteria**

- **AC-701**: Every review-ready video has all three caption files and passes the timing check.

#### F8. Thumbnail and metadata generation

**Purpose**: produce what YouTube needs to present the video.

**Inputs**: script, topic, channel branding, format.
**Outputs**: `thumbnail.png`; `metadata.json` (title, description, tags, category, language,
audience setting, synthetic-content disclosure, hashtags).

**Functional requirements**

- **FR-801**: System MUST generate a thumbnail for every video using the channel's branding; for
  long-form at 1280×720.
- **FR-802**: System MUST generate a title (≤100 characters), description (≤5,000 characters, with
  source credits where appropriate), and tags (≤500 characters total).
- **FR-803**: System MUST set the audience ("made for kids") value from the channel setting.
- **FR-804**: System MUST set the altered or synthetic content disclosure according to YouTube's
  policy for realistic AI-generated content, and show it to the Operator in the review package.
- **FR-805**: Shorts metadata MUST include the hashtag `#Shorts`.

**Business rules**

- **BR-801**: Titles and thumbnails must not misrepresent the video's content.
- **BR-802**: For Shorts, the thumbnail is stored and applied only where YouTube allows it; failure
  to apply a Shorts thumbnail does not fail the video.

**Failure scenarios**: metadata exceeds limits (regenerate or trim); thumbnail generation fails
(retry, then fail stage).

**Acceptance criteria**

- **AC-801**: 100% of uploaded videos have metadata within YouTube's limits and an explicit
  audience setting and disclosure value.

#### F9. FFmpeg rendering

**Purpose**: assemble the final video from its parts in a dedicated rendering service.

**Inputs**: storyboard timeline, images, clips, voiceover, captions, branding assets, format.
**Outputs**: `final_video.mp4`; render log.

**Functional requirements**

- **FR-901**: Rendering MUST run in the dedicated rendering service, not inside the orchestration
  tool.
- **FR-902**: System MUST render Shorts at 1080×1920 and long-form at 1920×1080 in a standard MP4
  format accepted by YouTube.
- **FR-903**: System MUST apply the storyboard's timing, motion effects, transitions, on-screen
  text, and channel branding.
- **FR-904**: Shorts MUST have burned-in captions; long-form videos MUST rely on uploaded caption
  files (see Open Questions).
- **FR-905**: Render jobs MUST be repeatable: re-rendering the same inputs gives an equivalent
  result.
- **FR-906**: System MUST remove local temporary render files after the outputs are stored in Drive.

**Failure scenarios**: missing input file (fail with the missing item named); renderer out of
resources or crashed (retry once, then fail stage); renderer unavailable (wait and retry, notify).

**Acceptance criteria**

- **AC-901**: A rendered video's length equals its voiceover length within 0.5 seconds.

#### F10. Video quality validation

**Purpose**: make sure only technically sound, policy-safe, complete videos reach review.

**Inputs**: final video, captions, metadata, script check, Drive folder contents.
**Outputs**: `quality_report.json` with pass/fail per check and reasons.

**Functional requirements**

- **FR-1001**: System MUST check dimensions and orientation, duration within the format range,
  audio present and not silent, audio and video lengths matching, caption timing, and that the
  file plays from start to end.
- **FR-1002**: System MUST check that every required artifact exists in the video's Drive folder.
- **FR-1003**: System MUST check content: script check passed, sources stored, metadata within
  limits, no duplicate of prior channel topics, and no policy concerns flagged.
- **FR-1004**: System MUST write `quality_report.json` and include it in the review package.
- **FR-1005**: For a technical failure, System MUST attempt one automatic fix (for example a
  re-render) before failing the video.
- **FR-1006**: Check thresholds MUST be configurable.

**Business rules**

- **BR-1001**: Only videos that pass every check are sent for review.

**Failure scenarios**: check fails (video marked "quality failed" with reasons, Operator
notified); validation itself cannot run (video held, not sent for review).

**Acceptance criteria**

- **AC-1001**: 100% of videos sent for review have a passing quality report.

#### F11. Google Drive asset organization

**Purpose**: keep every generated file in a predictable place per channel, date, and video.

**Inputs**: channel, production date, video number and topic, artifacts.
**Outputs**: folder tree and files in Drive; recorded folder and file IDs; daily manifest per
channel and a global daily summary.

**Functional requirements**

- **FR-1101**: System MUST use this layout:

  ```text
  YouTube-Automation/
    Channels/<Channel-Name>/
      Brand/
      Content-Calendar/
      Daily-Production/YYYY-MM-DD/
        manifest.json
        video-NNN-<topic-slug>/
          script.md, research_sources.json, storyboard.json, metadata.json,
          voiceover.mp3, captions.srt, captions.vtt, captions.json,
          thumbnail.png, final_video.mp4, quality_report.json, cost_report.json
          images/  video_clips/  audio/  intermediate/
    Daily-Summaries/YYYY-MM-DD.json
  ```

- **FR-1102**: Every video MUST have its own folder containing all of its artifacts.
- **FR-1103**: System MUST record the Drive folder and file ID of every stored artifact.
- **FR-1104**: System MUST maintain a daily production manifest per channel per date (videos,
  status, links) and a global daily summary (produced, skipped, failed, published, cost against
  caps).
- **FR-1105**: A stage is complete only when its outputs are stored in Drive and recorded.
- **FR-1106**: Re-running a stage MUST replace its files in place, not create duplicates.

**Business rules**

- **BR-1101**: Drive holds files; the structured record (status, IDs, costs) is the source of
  truth for what exists.
- **BR-1102**: Video numbers (`NNN`) are sequential per channel per date starting at 001.

**Failure scenarios**: Drive unavailable or rate-limited (retry, then pause and notify); storage
full (stop production, notify); file deleted by hand (detected at validation; stage re-run).

**Acceptance criteria**

- **AC-1101**: For every review-ready video, every required file in FR-1101 exists in its folder and
  its ID is recorded.
- **AC-1102**: A manifest exists for every channel and date with production, and a summary exists
  for every date.

#### F12. Human approval

**Purpose**: keep a person in control of what becomes public and which niches and channels run.

**Inputs**: review package; niche recommendation; channel association request.
**Outputs**: approval records (what, decision, who, when, reason, version reviewed).

**Functional requirements**

- **FR-1201**: System MUST require recorded Operator approval to activate a niche, to link a niche
  to a channel, and to make any video public or schedule it to become public.
- **FR-1202**: System MUST send an outbound notification when a review package is ready,
  containing the video's channel, title, Drive links to the review package, and the address of
  the local review form.
- **FR-1203**: The Operator MUST record decisions on a review form available only on the local
  computer (the web application, F17), choosing: approve and publish now, approve and publish at a chosen time, approve but
  keep private, or reject with a reason. The same form MUST list all items awaiting review
  (videos, niches, channel links).
- **FR-1204**: Each approval MUST record the reviewed version of the final video and metadata; any
  later change voids the approval.
- **FR-1205**: System MUST send a reminder for videos awaiting review longer than a configured time
  (default 24 hours).
- **FR-1206**: Rejection reasons MUST be stored and used to avoid similar topics later.
- **FR-1207**: Review MUST NOT require opening the system to inbound internet connections.

**Business rules**

- **BR-1201**: There is no automatic approval of any kind — no timeout, default, or fallback.
- **BR-1202**: Only videos passing validation (F10) can be reviewed.

**Failure scenarios**: notification fails (retry; the review list remains available); approval
given for an outdated version (refused, re-review requested).

**Acceptance criteria**

- **AC-1201**: Every public video has a matching approval for the exact version published.
- **AC-1202**: Every active niche and channel link has an approval record.

#### F13. YouTube upload and publishing

**Purpose**: deliver approved videos to the right channel safely and track the outcome.

**Inputs**: approved video, metadata, captions, thumbnail, channel authorization, approval choice.
**Outputs**: YouTube video ID and URL; upload and publishing status history.

**Functional requirements**

- **FR-1301**: After approval, System MUST upload the video to its own channel with privacy
  explicitly set to private on every upload request (YouTube makes uploads public when no privacy
  is given), with its metadata, caption files, and thumbnail (where allowed).
- **FR-1302**: System MUST confirm the authorized account matches the channel before uploading.
- **FR-1303**: System MUST wait for YouTube processing to finish, then apply the approved choice:
  make public now, schedule for the chosen time, or keep private.
- **FR-1304**: System MUST record the YouTube video ID and URL as soon as YouTube returns them.
- **FR-1305**: System MUST track status: queued, uploading, processing, private, scheduled,
  public, failed — with timestamps.
- **FR-1306**: System MUST check YouTube's daily upload quota before uploading and defer uploads
  that would exceed it.
- **FR-1307**: System MUST notify the Operator when a video is public or when an upload fails.

**Business rules**

- **BR-1301**: A video that already has a YouTube video ID is never uploaded again.
- **BR-1302**: Privacy changes to public happen only with a valid approval (F12).

**Failure scenarios**: upload interrupted (resume or retry without duplicating); processing fails
or YouTube rejects the file (status failed, Operator notified); quota exhausted (deferred to reset);
authorization expired (stop, notify to re-authorize).

**Acceptance criteria**

- **AC-1301**: Zero duplicate uploads and zero wrong-channel uploads over the system's lifetime.
- **AC-1302**: Every uploaded video has its ID, URL, and status recorded.

#### F14. Budget and cost tracking

**Purpose**: keep spending predictable and visible.

**Inputs**: configured pricing per provider and model; per-video cap; global daily cap; channel
budgets (each for a day, month or year); usage reported by providers.
**Outputs**: cost records; `cost_report.json` per video; budget status in the daily summary;
budget-blocked statuses and notifications.

**Functional requirements**

- **FR-1401**: System MUST keep provider pricing in configuration, editable by the Operator.
- **FR-1402**: System MUST enforce a configurable per-video cap set separately for each format
  and a configurable global daily cap, both set in the web application. No cap has a maximum, and one
  that is not set is $100 (operator decision 2026-12-08). A new installation starts with $5 per Short,
  $10 per long-form video and $30 per day.
- **FR-1403**: Before every paid step, System MUST check that the step's estimated cost fits within
  both the video's remaining cap and the day's remaining budget (including amounts reserved by
  steps in progress).
- **FR-1404**: System MUST record estimated and actual cost for every paid call by provider, model,
  channel, video, stage, and attempt.
- **FR-1405**: Retries MUST be recorded and counted toward caps.
- **FR-1406**: System MUST reject channel budgets whose total exceeds the global daily cap, each
  counted as its average per day (a month as 30 days, a year as 365).
- **FR-1407**: When a limit would be exceeded, System MUST stop the step (marking the video
  budget-blocked) or use a pre-approved cheaper alternative, and notify the Operator.
- **FR-1408**: System MUST produce a per-video `cost_report.json` that matches its recorded costs,
  and include costs in the daily summary.
- **FR-1409**: System MUST warn the Operator when the average cost per video over 7 days is above
  the target range.
- **FR-1410**: Each AI step MUST use the model route set for it (web research on Claude Sonnet 5.5,
  extraction on Claude Haiku 5.5 at low effort, everything else unchanged), and steps whose answers
  are short MUST reserve a correspondingly small output budget (extraction 8,000 tokens, channel
  names 4,000, duplicate judging 2,000), retrying once with twice the budget if an answer is cut off.
- **FR-1411**: The Operator MAY give each channel its own budget for a day, a month or a year (calendar
  periods in the configured time zone). Before every paid step of that channel, System MUST check
  that the step's estimated cost fits within what remains of the channel's budget for the current
  period (charges since the period's first day, including amounts reserved by steps in progress), in
  addition to the checks of FR-1403. The channel pages show the budget, its period, and what was spent
  and remains in the current period.
- **FR-1412**: System MUST record with every paid call the run it belongs to (a video's production, a
  niche discovery, a channel-name request), its configuration route and its step (for text, the
  prompt), and the web application MUST show, for a chosen period, each such run with its calls and
  per call: time, step, provider and model, attempt, status, input and output tokens, other units, and
  estimated and actual cost, with totals per run and per model. Tokens are the provider's reported
  usage; a call still in progress shows its reservation estimate, marked as such.

**Business rules**

- **BR-1401**: Costs not tied to a video (niche discovery, topic research before selection) are
  recorded under the channel or "global" and count toward the daily cap.
- **BR-1402**: Pricing is never hardcoded.
- **BR-1403**: A cheaper alternative is used only if the Operator listed it as approved.

**Failure scenarios**: provider does not report actual cost (estimate is recorded and marked
estimated); actual cost exceeds estimate (recorded; next checks use actual spend).

**Acceptance criteria**

- **AC-1401**: No paid step starts when its estimate would exceed a cap.
- **AC-1402**: Each video's cost report equals the sum of its cost records to the cent.

#### F15. Local Docker deployment

**Purpose**: run everything reliably on one local computer.

**Inputs**: installation guide; environment configuration; credentials.
**Outputs**: running services (orchestrator, database, renderer, web application, and Redis only
if queue mode is adopted); backups; logs.

**Functional requirements**

- **FR-1501**: The system MUST run with Docker Compose on one computer.
- **FR-1502**: Every service MUST have persistent storage for its state, a health check, and an
  automatic restart policy.
- **FR-1503**: Configuration MUST come from environment settings; an example file MUST list every
  setting with placeholder values.
- **FR-1504**: Credentials MUST be stored securely and never appear in files committed to the
  repository, logs, or Drive.
- **FR-1505**: The database and renderer MUST be reachable only from inside the system; the
  orchestration interface and the web application MUST be reachable only from the local computer
  and require login.
- **FR-1506**: System MUST take a daily database backup, keep at least 7, and document how to
  restore.
- **FR-1507**: Logs MUST be size-limited and rotated; resource limits MUST be set (at least for the
  renderer).
- **FR-1508**: The repository MUST contain installation, startup, shutdown, backup, restore, channel
  onboarding, credential rotation, and failure recovery guides.

**Business rules**

- **BR-1501**: Use the simplest setup that meets the requirements; no extra services without a
  documented reason.

**Failure scenarios**: service unhealthy (restart automatically, notify if it keeps failing);
disk full (stop production, notify); backup fails (notify).

**Acceptance criteria**

- **AC-1501**: Following the guide on a clean machine reaches a healthy system without undocumented
  steps.
- **AC-1502**: A restore test from backup succeeds before first production use.

#### F16. Workflow failure handling and recovery

**Purpose**: keep daily production running through errors and interruptions.

**Inputs**: stage errors; system restarts; duplicate triggers.
**Outputs**: retries; failure records; notifications; resumed videos.

**Functional requirements**

- **FR-1601**: System MUST classify failures as temporary (retry) or permanent (no retry; for
  example invalid credentials, invalid input, budget limit).
- **FR-1602**: System MUST retry temporary failures with increasing delays up to a configured limit
  (default 3 attempts).
- **FR-1603**: System MUST record every failure with channel, video, stage, time, and reason, and
  notify the Operator of permanent failures.
- **FR-1604**: System MUST prevent the same video from running in two executions at once.
- **FR-1605**: System MUST resume unfinished videos from their last completed stage after a restart,
  and MUST NOT repeat or re-bill completed stages.
- **FR-1606**: The Operator MUST be able to retry a failed video from its failed stage, or abandon
  it.
- **FR-1607**: System MUST keep a record of each execution and each video's status history.

**Business rules**

- **BR-1601**: A stage is either fully complete (outputs stored and recorded) or not complete; no
  partially recorded stage is treated as done.

**Failure scenarios**: notification channel down (failure still recorded and shown in the daily
summary); database unavailable (production pauses; nothing marked complete).

**Acceptance criteria**

- **AC-1601**: After an interruption at any stage, the video resumes and completes without repeating
  completed stages.
- **AC-1602**: Permanent failures are reported to the Operator within 5 minutes.

#### F17. Local web application

**Purpose**: give the Operator one signed-in place to watch, review, decide, and configure, without
moving any automation out of the orchestrator (architecture update 2026-12-02).

**Inputs**: Operator sign-in; stored production state; Operator decisions, actions, and settings.
**Outputs**: pages and application APIs on the local computer; decision, action, and settings
requests passed to the orchestrator.

**Functional requirements**

- **FR-1701**: The web application MUST require the Operator to sign in before showing any page or
  answering any application API; requests without a valid session MUST be refused without side
  effects.
- **FR-1702**: The web application MUST provide: a production overview (today's plan, videos by
  status, spend against caps, items awaiting review, items needing attention); channel management
  (status, authorization check, allocation, pause, resume, produce now, verify, and a link to
  channel registration); niche and channel-link review; topic and content views (topics, scripts,
  research sources, storyboards); video review (playable preview, captions, thumbnail, metadata,
  quality and cost reports); decisions per FR-1203; recovery actions per FR-1606; workflow
  monitoring and production history per FR-1607; and settings for schedule, budget, thresholds,
  provider and model choice, prices, and quotas.
- **FR-1703**: Every change requested in the web application (decisions, actions, settings,
  provider configuration) MUST be carried out by the orchestrator, which applies the same
  validation, approval rules, and event recording as for any other trigger. The web application
  MUST NOT write production state itself.
- **FR-1704**: The web application MUST read state from the existing database and MUST NOT keep a
  second copy of production, approval, cost, or workflow state.
- **FR-1705**: Long-running work (research, generation, rendering, upload) MUST NOT run in the web
  application; it only starts such work through the orchestrator and shows its progress.
- **FR-1706**: Orchestrator credentials, provider keys, OAuth tokens, and the shared secret used to
  call the orchestrator MUST stay on the server side; none may reach browser code, page source,
  URLs, or logs.
- **FR-1707**: The web application MUST NOT accept or store provider API keys or OAuth tokens;
  provider configuration covers only provider, model, parameters, prices, and quotas.
- **FR-1708**: A video decision MUST carry the hashes of the version shown to the Operator; the
  orchestrator refuses it when the video or metadata changed since (FR-1204).
- **FR-1709**: The production history MUST show, per video, every stage attempt with status,
  times, error, cost, and a link to the orchestrator's execution record, plus status changes and
  publication events (FR-1607, FR-1305).
- **FR-1710**: State-changing requests MUST be accepted only from the web application's own pages
  (same origin) and never through a plain link (GET).
- **FR-1711**: Previews MUST be served only to a signed-in Operator and only for files recorded as
  assets of a video; when the working copy is gone the page MUST link to the Drive copy instead.

*Operator admin dashboard (approved 2026-12-06, constitution v1.2.0)*

- **FR-1712**: An operations page MUST let the Operator pause and resume all scheduled production,
  run today's plan now, run housekeeping, check every channel's authorization, and request a
  database backup; each control MUST be carried out by the orchestrator (FR-1703) and recorded as
  an event.
- **FR-1713**: The operations page MUST show the health of the database, the orchestrator, the
  renderer and the backups (newest backup and whether the last one failed), whether production is
  paused or stopped for low disk space, and held leases.
- **FR-1714**: A trends page MUST chart, for the last 7, 30 or 90 days, 1 year or 3 years, or a date
  and time range the Operator enters (to the minute, production timezone, at most three years):
  spend by provider and by channel, videos that reached review and videos that failed, and per
  channel the spend, videos produced and approval rate. The charts MUST add up hours for a range of
  up to 3 days, days up to 92 days, weeks (Monday first) up to 367 days and calendar months beyond.
  Figures MUST be computed from the existing tables at request time (FR-1704); costs count by when
  they were reserved. The production overview MUST show the same totals and per-channel figures for a
  period the Operator picks the same way, or today, in one table per channel that also shows the
  channel's own budget (per day, month or year) and what is left of it now. A range that cannot be
  used MUST be refused with the reason.
- **FR-1715**: The Operator MUST be able to retry or abandon up to 50 stopped videos (failed,
  quality-failed or budget-blocked) in one request; each video MUST get exactly the result of the
  single action, and the answer MUST list the outcome per video. Approvals and rejections stay one
  video per request (BR-1201).
- **FR-1716**: The web application MUST provide sidebar navigation, a light and a dark theme,
  automatic refresh of live pages that the Operator can pause, and search and numbered paging (50
  rows a page, with the total) on the video, topic, niche, event and model-usage run lists, including
  an event log filtered by type, level, channel and period (the last 7, 30 or 90 days, 1 year or 3
  years, or a date and time range).
- **FR-1717**: A Setup page MUST show the runbooks of `docs/runbooks`, unchanged and read only, one
  tab per runbook in installation order, and per tab the live checks the stack can see (services
  answering, general settings, YouTube quotas confirmed, approved niches with a channel name,
  channels registered and verified, an active provider per capability, a price for every active
  paid model, production, disk space, backups, stopped videos, recent errors, undelivered
  notifications and channel authorizations), each linking to the page where the step is done.
  Links between runbooks open their tab; the page changes nothing.
- **FR-1718**: The time zone MUST be set in one place only, the `timezone` setting (web Settings,
  General). Planning, the budget day, the daily start time, jobs that run at a local time of day
  (each at most once per local day), the daily backup time and every time shown in the web
  application MUST use it, as MUST a local time written in a notification (the time a video is
  scheduled to go public); a change MUST take effect without a restart, and no service may depend
  on the time zone of its container or of the database session (both UTC). The YouTube quota day
  keeps Google's own reset time zone (`provider_quotas.reset_timezone`).
- **FR-1719**: The web application MUST let anyone who can reach it sign up with a username, a name
  and a password of at least 12 characters, stored only as an scrypt hash. A new account MUST be a
  viewer: it sees every page and all data, and every request that changes data, starts an AI run or
  costs money MUST be refused for it by the server (not only hidden in the pages). The Operator's
  sign-in (the admin) MUST keep full access and MUST alone be able to grant an account permissions
  task by task and to disable or enable it; a change MUST apply to the account's next request, and a
  disabled account MUST be signed out. Every account sees the same data; permissions decide only what
  it may do. The signed-in account's name and role MUST be shown in the sidebar. Accounts are stored
  through the orchestrator like every other change; no password reaches the orchestrator.
- **FR-1720**: Every change made in the web application MUST record the account that made it
  (username and display name) on its events and approval records, and the pages that list events or
  decisions MUST show it. The account MUST come from the server-side session, never from anything the
  browser sends. The orchestrator's own work carries no account.
- **FR-1721**: Every signed-in account, viewers and the Operator included, MUST be able to view and
  change its own first name, last name, date of birth, phone, postal address and display name, and
  MUST NOT be able to change its username there or to see or change another account's details. The
  values MUST be validated by the server and the database and MUST stay out of the event log.
- **FR-1722**: Production of a video MUST stop after its storyboard until the Operator approves the story. No
  image, clip, voiceover, render or upload may be made from a story that is not approved. Every new
  storyboard, including one written after a later stage sent the script back, MUST be approved again.
- **FR-1723**: The web application MUST have a Stories page that lists each channel's stories (waiting for
  approval, being written, stopped, approved, rejected) and shows, for one story, its topic, research,
  script, script check and storyboard.
- **FR-1724**: The Operator MUST be able to ask for 1 to 10 new stories for an active channel at a time,
  choosing how many are Shorts and how many long-form. These requests are not limited by the daily mix.
- **FR-1725**: For a waiting story the Operator MUST be able to approve it, send it back with notes, or reject
  it with a reason. Notes go to the script writer; the script check and storyboard run again. Each decision
  records the signed-in account (FR-1720).
- **FR-1726**: Creating stories needs the permission to produce videos; deciding on a story needs the
  permission to review videos.
- **FR-1727**: The daily plan MUST create videos by itself only while `daily_plan_enabled` is true (default
  false). The Operations page's "run today's plan" still runs it on request, and its videos wait for story
  approval like any other.

**Business rules**

- **BR-1701**: The web application adds no approval path of its own: there is still no automatic
  approval (BR-1201), and publishing still re-checks the approval immediately before any privacy
  change (FR-1303).
- **BR-1702**: One Operator (the admin, signing in with the credentials in `.env`); other accounts
  sign up as viewers and get only the permissions the Operator grants (FR-1719). No tenants.
- **BR-1703**: Dashboard controls add no new rule of their own: a bulk retry, a paused scheduler or a
  requested backup behaves exactly like the same change made one item at a time or by the
  orchestrator's schedule.

**Failure scenarios**: orchestrator unavailable (pages still show stored state; requested changes
are refused with a clear message and nothing is recorded); database unavailable (pages show an
error; nothing is changed); outdated review page (decision refused, page reloads the current
version); repeated failed sign-ins (slowed down and logged).

**Acceptance criteria**

- **AC-1701**: Every page and application API refuses unauthenticated and cross-origin requests.
- **AC-1702**: A decision made in the web application produces the same approval and status
  records as the orchestrator's own decision path, and a changed video is refused.
- **AC-1703**: No secret value appears in browser-delivered code or responses (automated check).
- **AC-1704**: Production history for any video matches its stage-run, event, cost, and publication
  records.
- **AC-1705**: Pausing production from the operations page stops the scheduled tick from claiming
  videos until it is resumed, and both are recorded as events.
- **AC-1706**: A bulk retry of stopped videos gives each video the same status and attempts as
  retrying it alone; a video that cannot be retried is reported and the others proceed.
- **AC-1707**: For any range, the trends page's spend total equals the sum of the cost entries in that
  range, and its counts equal the matching events.
- **AC-1708**: A newly signed-up account can open every page and is refused (403) on every request
  that changes data or starts a run; after the Operator grants one task, exactly that task's requests
  are accepted; the Operator keeps full access.
- **AC-1709**: A decision made by a signed-up account shows that account's name on the niche or video
  page and in the event log; a request naming another person is refused; a profile saved by an
  account changes only that account's details and never its username.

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
