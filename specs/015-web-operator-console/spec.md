# Feature Specification: Web operator console

**Feature ID**: 015 · **Original IDs**: F17, US8 · **Status**: 17 of 24 tasks checked, 7 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Clarifications

### Operator decision 2026-12-06 (setup guide in the web application)

- Approved decision (not a clarification question): the web application gets a Setup page that
  shows the nine runbooks of `docs/runbooks` as tabs in the order an installation needs them
  (installation, web application, Google and channels, provider keys, prices and quotas, start and
  stop, backups, failure recovery, credential rotation). The runbook files stay the source and are
  shown unchanged. Each tab adds the checks the stack can see for itself, each linking to the page
  where that step is done. Steps outside the stack (Google Cloud, n8n credentials, Docker) are still
  done by following the runbook (FR-1717).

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

## User Scenarios & Testing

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

## Requirements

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
