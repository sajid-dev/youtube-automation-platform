# Feature Specification: Failure handling and recovery

**Feature ID**: 014 · **Original IDs**: F16, US5 · **Status**: 5 of 6 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## User Scenarios & Testing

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

## Requirements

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
