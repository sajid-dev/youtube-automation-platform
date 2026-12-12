# Implementation Plan: Human approval and stories

**Feature ID**: 012 · **Original IDs**: F12, US3, FR-1722–1727 · **Status**: 8 of 10 tasks checked, 2 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 10. Human approval process

```mermaid
sequenceDiagram
  participant T as tick / stages
  participant DB as PostgreSQL
  participant N as int-notify (email)
  participant O as Operator (local browser)
  participant WEB as web application
  participant UI as ui-review-decision (n8n)
  participant YT as stage-upload / publish
  T->>DB: video validated + packaged → ready_for_review
  T->>N: review notification (Drive links, local address)
  N-->>O: email
  O->>WEB: sign in; open /review (127.0.0.1)
  WEB->>DB: read pending videos, niches, links (read-only role)
  O->>WEB: POST decision + shown hashes (same origin, session)
  WEB->>UI: POST /webhook/ui/decision (header secret, server side)
  UI->>DB: recompute hashes, insert approval, set status (one transaction)
  UI-->>WEB: 200 / 409 hash_mismatch / 409 not_pending
  WEB-->>O: result, page reloads current state
  T->>YT: approved → upload private → wait processing
  YT->>DB: re-check approval + hashes
  YT->>YT: apply choice (public / publishAt / keep private)
  YT->>N: published notification
```

- Niche approval sets `niches.status=approved`; linking a niche to a channel is a separate
  approval (`subject_type=channel_link`).
- Reminders every 24 hours for pending items (`ops-housekeeping`); no expiry, no auto-approval.
- **Recorded** only by `ui-review-decision` (reviewer = `settings.operator_name`); **enforced** by
  the `approvals` CHECK constraints, the void-on-change trigger, and the `stage-publish` re-check.
  The web application can neither write `approvals` (read-only role) nor skip the re-check.
