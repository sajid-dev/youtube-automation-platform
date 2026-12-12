# Feature Specification: Human approval and stories

**Feature ID**: 012 · **Original IDs**: F12, US3, FR-1722–1727 · **Status**: 8 of 10 tasks checked, 2 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Clarifications

### Operator decision 2026-12-09 (stories are approved before a video is made)

- Reason: scripts that failed their check, or that the Operator would not publish, were only seen after money
  had gone into images, voice and video.
- Approved decision: a **story** is a video's topic, research, script, script check and storyboard. It is shown
  on its own web page, per channel, and images, voice, clips and video are made **only from an approved story**.
- Approved decision: the Operator enters how many stories (Shorts and long-form) to write for a channel. The
  daily plan no longer creates videos by itself unless `daily_plan_enabled` is turned on.
- Approved decision: a waiting story can be approved, sent back with notes (a new script and storyboard are
  written) or rejected (no video is made).

## User Scenarios & Testing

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

## Requirements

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
