# Feature Specification: Video Management Page

**Feature ID**: 026 · **Status**: Clarified and planned, not implemented · **Depends on**: 015

**Source**: section 8 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), requirements reworded by the clarifications below; the original bullets are in that file. Section 14 of that file applies to every enhancement.

## Clarifications

### Session 2026-12-12

- Q: What goes wrong with the progress bar after a refresh? → A: it shows 100% for a video that is still being made.
- Q: What should filtering "similar to the Stories page" add? → A: one-click status chips; the other fields stay.
- Q: Should the Videos list get sortable columns? → A: no, keep newest production date first, then slot.

## What exists today

The Videos page has search, channel, date, status, format and "stopped only" filters and numbered pages. Progress is
computed from the database on each load.

**Cause of the bar bug**: the pages set the bar width with an inline `style` attribute. The content security policy
(`style-src 'self'`) blocks that attribute in server-rendered HTML, so after a full load the bar fills 100%. After
in-app navigation the width is applied by script and looks right.

## Requirements

- **FR-2601**: A progress bar, on the Videos list and on a video's page, MUST show the number of finished production
  steps after a full page load as well as after in-app navigation, without weakening the content security policy.
- **FR-2602**: Progress MUST be worked out from stored production state only, so a reload shows the same result.
- **FR-2603**: The Videos page MUST offer one-click status filters in the manner of the Stories page, in place of the
  status dropdown. The other filters stay.
- **FR-2604**: The Stories page MUST show all stories in numbered pages instead of stopping at the first 100.
- **FR-2605**: Filters and page numbers MUST work together: changing a filter returns to page 1, moving between pages
  keeps the filters, and the order stays fixed.

## Acceptance criteria

- **AC-2601**: No page's HTML contains an inline `style` attribute.
- **AC-2602**: Choosing a status chip keeps the channel, date, format, search and "stopped only" filters.
- **AC-2603**: With more stories than one page holds, every story is reachable and each state filter shows its own total.

## Out of scope

- The bar reads 100% for an approved or publishing video: it counts production steps only, by design.
- Sortable columns. The review queue's limit of 100 and the 500-event limit on a video's page.
- The list shows the next stage name ("Images") for a story waiting for approval. Noticed, not requested.
