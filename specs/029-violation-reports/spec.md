# Feature Specification: Video Strike and Violation Reporting

**Feature ID**: 029 · **Status**: Planned · **Depends on**: 003, 013, 028

**Source**: section 11 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## Clarifications

### Session 2026-12-12

- Q: Should a strike or removal be entered only by the user, or should the app also look for one on YouTube? → A: By hand only.
- Q: Should lessons from a violation change new videos only after approval, or automatically? → A: The user approves, edits or rejects each lesson; approved ones guide both generation and the content check.
- Q: Should an approved lesson apply only to the channel that got the violation, or to all channels? → A: The user chooses for each lesson when approving it: that channel or all channels.
- Q: What does the user enter when reporting a violation? → A: The video, the violation type (strike, restriction, removal or other) and the pasted notice text; a comment is optional.
- Q: Where should the platform policies quoted in the report come from? → A: A web search of the platform's official help pages at analysis time; the report links what it cites.

## What exists today

Nothing exists.

## Requirements

- **FR-2901**: Add an option to report videos that receive strikes, restrictions, removals, or other policy violations on YouTube and other supported platforms. Reports are entered by hand only; the app does not check a platform for them. The user gives the video, the violation type (strike, restriction, removal or other) and the platform's notice text, with an optional comment.
- **FR-2902**: When a user reports a violation, trigger an AI-powered analysis.
- **FR-2903**: Analyze the video, metadata, description, links, images, and other relevant information to identify possible reasons for the violation.

Generate a detailed report containing:

- **FR-2904**: The reported issue.
- **FR-2905**: Possible reasons for the strike or restriction.
- **FR-2906**: Relevant platform policies. They are found by searching the platform's official help pages at analysis time, and each one cited is linked.
- **FR-2907**: Recommended corrections.
- **FR-2908**: Preventive measures for future content.

Additional requirements:

- **FR-2909**: Attach and save the generated report to the corresponding video.
- **FR-2910**: Store violation details and analysis in our vector database.
- **FR-2911**: Use historical violation data to identify similar risks.
- **FR-2912**: Apply lessons from previous violations to prevent recurring issues in future generations. The user approves, edits or rejects each lesson first; only approved lessons guide generation and the content check (028). When approving, the user chooses whether a lesson applies to the video's channel or to all channels.
