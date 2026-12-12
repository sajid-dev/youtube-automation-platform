# Feature Specification: YouTube publishing

**Feature ID**: 013 · **Original IDs**: F13 · **Status**: 5 of 5 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Requirements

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
