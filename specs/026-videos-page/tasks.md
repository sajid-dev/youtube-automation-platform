# Tasks: Video Management Page

**Feature ID**: 026 · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Progress bar (the bug; can ship alone)

- [x] T163 Add `web/src/components/progress-bar.tsx` (SVG width attribute) and use it in `web/src/components/video-table.tsx` and `web/src/components/pipeline-progress.tsx`; test in `web/tests/progress-bar.test.tsx` that the markup has the right width and no `style=`
- [ ] T164 In `tests/web/test_history.py`, assert that `/videos` and `/videos/{id}` contain no inline `style` attribute (AC-2601)

## Status chips

- [ ] T165 Replace the status dropdown with `Segmented` chips and a hidden field in `web/src/app/videos/page.tsx`
- [ ] T166 In `tests/web/test_history.py`, assert that a chip link keeps the other filters (AC-2602)

## Stories pages

- [ ] T167 Filter by state and page in SQL in `web/src/server/queries/stories.ts`; test in `tests/web/test_history.py` that each state filter returns the rows `storyState()` assigns to it (AC-2603)
- [ ] T168 Add `Pager` and the grouping rule to `web/src/app/stories/page.tsx`, remove its `shortcut:` comment

## Check

- [ ] T169 Run `npm test`, typecheck and lint in `web/`, then the web stack tests; load `/videos` on the built app and reload

## Requirements Coverage

| Spec feature | Tasks |
| ------------ | ----- |
| F26 Videos page (FR-2601–2605) | T163, T164, T165, T166, T167, T168, T169 |
