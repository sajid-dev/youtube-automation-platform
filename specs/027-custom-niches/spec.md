# Feature Specification: Custom Niches and Niche Research

**Feature ID**: 027 · **Status**: Implemented; end-to-end and web tests not run · **Depends on**: 005, 006

**Source**: section 9 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## Clarifications

### Session 2026-12-12

- Q: Does a typed niche still need approval? → A: yes, the same flow as a discovered one.
- Q: When does its research run? → A: on submit.
- Q: How does a niche get an image? → A: AI makes one when it is approved.
- Q: The font requirement overlaps 020. Where does it live? → A: in 020 (FR-2007).

## What exists today

Niche discovery and channel name suggestions exist. A niche cannot be typed in by the Operator.

## Requirements

- **FR-2701**: Allow users to enter their own custom niche on the Niches page.
- **FR-2702**: Use AI to suggest suitable and relevant channel names based on the submitted niche.
- **FR-2703**: Perform AI-powered research on the submitted niche.
- **FR-2704**: Provide insights and recommendations based on the research.
- **FR-2705**: Generate or assign an image to each selected niche.
- **FR-2706**: Moved to 020 (FR-2007).
