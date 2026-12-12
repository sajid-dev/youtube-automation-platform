# Implementation Plan: Video Management Page

**Feature ID**: 026 · **Spec**: [spec.md](spec.md) · Shared architecture: [foundation plan](../000-platform-foundation/plan.md)

## Summary

Three changes in `web/` only. No migration, workflow, API or dependency change.

## Constitution Check

XII: read-only queries, no new write path, content security policy unchanged. XI: each change has a test.
No other principle is touched.

## Design

1. **Progress bar** (FR-2601, FR-2602). Draw the fill as an SVG `<rect width="…%">`, as `BudgetMeter` in
   `web/src/components/overview.tsx` already does; an attribute is not subject to `style-src`. One small component,
   `web/src/components/progress-bar.tsx`, used by `video-table.tsx` and `pipeline-progress.tsx`. The
   `role="progressbar"` attributes stay. Allowing inline styles in the policy is rejected.
2. **Status chips** (FR-2603, FR-2605). Use `Segmented` in a horizontally scrolling box, as the Stories page does.
   Links are built with `withQuery`, keep the other filters and drop `page`. The status dropdown becomes a hidden
   field so that submitting the form keeps the chosen chip.
3. **Stories pages** (FR-2604, FR-2605). Move the state filter into SQL in `web/src/server/queries/stories.ts`
   (a `CASE` that follows `storyState()` in `web/src/lib/story.ts`), return rows and total, 50 per page, use `Pager`.
   Order: channel name, state, newest update, so a channel's stories stay together. A channel with no row on the page
   is hidden when there is more than one page. Auto-refresh still starts when any matching story is being written.

## Risks

- The `CASE` and `storyState()` can drift apart; the test in T167 compares them.
- The bug does not appear under `next dev`, which allows inline styles. Check it on the built application.
