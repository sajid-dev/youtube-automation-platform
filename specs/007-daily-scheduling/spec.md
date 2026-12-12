# Feature Specification: Daily scheduling

**Feature ID**: 007 · **Original IDs**: F3, US6 · **Status**: 4 of 4 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## User Scenarios & Testing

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

## Requirements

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
