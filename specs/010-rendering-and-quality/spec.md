# Feature Specification: Rendering and quality validation

**Feature ID**: 010 · **Original IDs**: F9, F10 · **Status**: 11 of 11 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Requirements

#### F9. FFmpeg rendering

**Purpose**: assemble the final video from its parts in a dedicated rendering service.

**Inputs**: storyboard timeline, images, clips, voiceover, captions, branding assets, format.
**Outputs**: `final_video.mp4`; render log.

**Functional requirements**

- **FR-901**: Rendering MUST run in the dedicated rendering service, not inside the orchestration
  tool.
- **FR-902**: System MUST render Shorts at 1080×1920 and long-form at 1920×1080 in a standard MP4
  format accepted by YouTube.
- **FR-903**: System MUST apply the storyboard's timing, motion effects, transitions, on-screen
  text, and channel branding.
- **FR-904**: Shorts MUST have burned-in captions; long-form videos MUST rely on uploaded caption
  files (see Open Questions).
- **FR-905**: Render jobs MUST be repeatable: re-rendering the same inputs gives an equivalent
  result.
- **FR-906**: System MUST remove local temporary render files after the outputs are stored in Drive.

**Failure scenarios**: missing input file (fail with the missing item named); renderer out of
resources or crashed (retry once, then fail stage); renderer unavailable (wait and retry, notify).

**Acceptance criteria**

- **AC-901**: A rendered video's length equals its voiceover length within 0.5 seconds.

#### F10. Video quality validation

**Purpose**: make sure only technically sound, policy-safe, complete videos reach review.

**Inputs**: final video, captions, metadata, script check, Drive folder contents.
**Outputs**: `quality_report.json` with pass/fail per check and reasons.

**Functional requirements**

- **FR-1001**: System MUST check dimensions and orientation, duration within the format range,
  audio present and not silent, audio and video lengths matching, caption timing, and that the
  file plays from start to end.
- **FR-1002**: System MUST check that every required artifact exists in the video's Drive folder.
- **FR-1003**: System MUST check content: script check passed, sources stored, metadata within
  limits, no duplicate of prior channel topics, and no policy concerns flagged.
- **FR-1004**: System MUST write `quality_report.json` and include it in the review package.
- **FR-1005**: For a technical failure, System MUST attempt one automatic fix (for example a
  re-render) before failing the video.
- **FR-1006**: Check thresholds MUST be configurable.

**Business rules**

- **BR-1001**: Only videos that pass every check are sent for review.

**Failure scenarios**: check fails (video marked "quality failed" with reasons, Operator
notified); validation itself cannot run (video held, not sent for review).

**Acceptance criteria**

- **AC-1001**: 100% of videos sent for review have a passing quality report.
