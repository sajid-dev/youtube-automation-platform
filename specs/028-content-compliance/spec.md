# Feature Specification: Content Compliance and Safety Checks

**Feature ID**: 028 · **Status**: Planned · **Depends on**: 012, 013

**Source**: section 10 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

A factual script check and technical video checks exist. No content, link or platform-policy screening.

## Requirements

Before uploading any content to YouTube, Instagram, or other supported providers, introduce an additional mandatory compliance-checking step.

The system should analyze all content before publishing, including:

- **FR-2801**: Video content.
- **FR-2802**: Images and thumbnails.
- **FR-2803**: Video frames.
- **FR-2804**: Titles.
- **FR-2805**: Descriptions.
- **FR-2806**: Tags and metadata.
- **FR-2807**: External links included in descriptions.
- **FR-2808**: Other associated content and assets.

The compliance system should:

- **FR-2809**: Detect and block pornography, sexually explicit content, and prohibited material.
- **FR-2810**: Detect inappropriate or prohibited external links, including adult-content URLs.
- **FR-2811**: Check content against the individual platform's policies.
- **FR-2812**: Identify potential policy violations before uploading.
- **FR-2813**: Prevent publishing when content fails compliance checks.
- **FR-2814**: Provide a clear explanation of detected issues and allow users to correct them.
- **FR-2815**: Allow users to review compliance results before proceeding with publishing.

## Clarifications

### 2026-12-12

- Can the Operator override a failed check? No. Every finding blocks; the AI fixes the content, the check runs
  again and production goes on.
- Which model judges images and frames, and at what cost? Claude, at most $0.10 a video.
