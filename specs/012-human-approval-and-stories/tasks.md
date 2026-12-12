# Tasks: Human approval and stories

**Feature ID**: 012 · **Original IDs**: F12, US3, FR-1722–1727 · **Status**: 8 of 10 tasks checked, 2 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Task format, phase checkpoints and execution order are in the [foundation tasks](../000-platform-foundation/tasks.md).

## Phase 5: Milestone 5 — Rendering and archival

- [X] T086 [US3] Build the review request notification with Drive links and the local review address in workflows/stage/stage-review-request.json
  - Depends: T084, T025, T114
  - Files: `workflows/stage/stage-review-request.json`
  - Do: email with channel, title, format, cost, quality summary, Drive links, and the review address `<settings.web_base_url>/review/videos/<video_id>` (T114) (FR-1202); stage succeeds once recorded even if email fails (event + retry by housekeeping); on success it sets the video to `ready_for_review`.
  - Verify: covered by T087 and T093.
  - Done: Operator is told when a video is ready.
  - Milestone 5 state (since completed): `stage-review-request` sends the notification, records a failed email as an event and sets `ready_for_review` (tested in `tests/e2e/test_production_m5.py`). Since then: housekeeping resends undelivered notifications (T100) and the Milestone 6 tests are written.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.

## Phase 6: Milestone 6 — Approval and publishing

- [X] T088 [US3] Build the video review page with preview, captions, thumbnail, reports, hashes, and synthetic-content toggle in web/src/app/review/videos/[id]/page.tsx
  - Depends: T046, T084, T122, T127
  - Files: as named, `web/src/server/queries/review.ts`
  - Do: per [contracts/web-app.md](../015-web-operator-console/contracts/web-app.md) `/review/videos/[id]` (replaces section 1 of the former n8n review page): preview player with captions track (T122), thumbnail, title, description, tags, duration, Drive links, cost vs cap, quality summary, synthetic-content toggle (default on); decision form posting the displayed `video_sha256` and `metadata_sha256` to `POST /api/decisions`; a `409 hash_mismatch` reloads the current version (FR-1708).
  - Verify: covered by T093 and T124.
  - Done: review package complete on one page (SC-007).
  - Implemented (Milestone 6): `web/src/app/review/videos/[id]/page.tsx`, `web/src/server/queries/review.ts`, `web/src/components/video-decision.tsx`; tests in `tests/web/test_review_flow.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T089 [US3] Add video decisions (publish now, at a time, keep private, reject with reason) with hash re-check to workflows/ui/ui-review-decision.json
  - Depends: T088, T047
  - Files: `workflows/ui/ui-review-decision.json`
  - Do: per [contracts/review-webhooks.md](contracts/review-webhooks.md) `POST /webhook/ui/decision` (Header Auth, JSON): recompute hashes and refuse on mismatch with `409 hash_mismatch`; future `publish_at` converted from local time; write `approvals` (video) and set `approved` or `rejected` in one transaction; store the rejection reason on the topic (FR-1206); no default or automatic approval path (BR-1201).
  - Verify: covered by T093.
  - Done: FR-1201, FR-1203–1204 for videos.
  - Implemented (Milestone 6): video branch in `ui-review-decision` calling `record_video_decision()` (migration `20261205000014_publishing.sql`); tests in `tests/db/test_publishing.py`, `tests/e2e/test_publishing.py`.
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending.
- [X] T093 [US3] Add approval-gate and publishing tests (mock adapter) in workflows/test/test-publishing.json and tests/e2e/test_publishing.py
  - Depends: T086, T088, T089, T090, T091, T092, T013
  - Files: as named
  - Do: approve now → mock upload called with explicit private, then public; scheduled path (the mock upload request carries no `publishAt`; `stage-publish` sets it) and keep-private path; reject → never uploaded, reason stored; changed metadata after approval → approval void, publish refused, back to review (quickstart V5); stale hash on submit → refused; adapter returning another channel ID → `channel_mismatch`, nothing uploaded (quickstart V6, AC-202); no publish without approval (SC-002).
  - Verify: passes in the test stack.
  - Done: US3 acceptance scenarios 1–4 automated (Milestone 6 checkpoint).
  - Written (Milestone 6): `tests/e2e/test_publishing.py` through `test-harness` (no separate `test-publishing.json`).
  - Evidence (2026-12-05): passed on the test stack with mock providers, run in groups by file (database and smoke 212 on a fresh stack; end-to-end 164; web 129; renderer image tests; lint and 58 static). End-to-end groups run after the change to stub rendering used flat-colour pictures; no live service was used. One single clean `scripts/run-tests.sh` run is still pending. No separate `test-publishing.json` (tests go through `test-harness`).
- [ ] T124 [US8] Add web review-flow tests in tests/web/test_review_flow.py
  - Depends: T088, T089, T093, T046
  - Files: as named
  - Do: against the test stack and the mock adapter: sign in; approve a niche and a channel link through the web; approve a video through `/api/decisions` → same `approvals` row and status as the n8n path, private upload, then the chosen visibility; stale hashes → 409 and nothing recorded; reject with reason → stored on the topic; unauthenticated and cross-origin decisions refused (US8 scenarios 1–3, AC-1702).
  - Verify: passes in `scripts/run-tests.sh`.
  - Done: US8 review path automated.
  - Written (Milestone 6): `tests/web/test_review_flow.py`.
  - `tests/web/test_review_flow.py` passed on the test stack on 2026-12-05; open until it passes within a clean `scripts/run-tests.sh` run, as its check requires.

## Story approval (2026-12-09, FR-1722–FR-1727)

- [x] S1 Migrations for `story_review`, the approval columns, `story_action()` and `daily_plan_enabled`
- [x] S2 `ui-stories` workflow; tick runs the daily plan only when enabled; script check counts rewrites since a change request
- [x] S3 Web: Stories list and story page, create / approve / request changes / reject, navigation, statuses
- [x] S4 Database and web unit tests
- [ ] S5 Run the end-to-end and web stack tests (`scripts/run-tests.sh`) and check the pages in a browser
