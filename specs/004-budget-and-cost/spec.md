# Feature Specification: Budget and cost

**Feature ID**: 004 · **Original IDs**: F14, US4 · **Status**: 5 of 8 tasks checked, 3 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Clarifications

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

## User Scenarios & Testing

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

## Requirements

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
