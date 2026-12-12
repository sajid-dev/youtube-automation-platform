# Feature Specification: Google Drive assets

**Feature ID**: 011 · **Original IDs**: F11 · **Status**: 5 of 5 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Requirements

#### F11. Google Drive asset organization

**Purpose**: keep every generated file in a predictable place per channel, date, and video.

**Inputs**: channel, production date, video number and topic, artifacts.
**Outputs**: folder tree and files in Drive; recorded folder and file IDs; daily manifest per
channel and a global daily summary.

**Functional requirements**

- **FR-1101**: System MUST use this layout:

  ```text
  YouTube-Automation/
    Channels/<Channel-Name>/
      Brand/
      Content-Calendar/
      Daily-Production/YYYY-MM-DD/
        manifest.json
        video-NNN-<topic-slug>/
          script.md, research_sources.json, storyboard.json, metadata.json,
          voiceover.mp3, captions.srt, captions.vtt, captions.json,
          thumbnail.png, final_video.mp4, quality_report.json, cost_report.json
          images/  video_clips/  audio/  intermediate/
    Daily-Summaries/YYYY-MM-DD.json
  ```

- **FR-1102**: Every video MUST have its own folder containing all of its artifacts.
- **FR-1103**: System MUST record the Drive folder and file ID of every stored artifact.
- **FR-1104**: System MUST maintain a daily production manifest per channel per date (videos,
  status, links) and a global daily summary (produced, skipped, failed, published, cost against
  caps).
- **FR-1105**: A stage is complete only when its outputs are stored in Drive and recorded.
- **FR-1106**: Re-running a stage MUST replace its files in place, not create duplicates.

**Business rules**

- **BR-1101**: Drive holds files; the structured record (status, IDs, costs) is the source of
  truth for what exists.
- **BR-1102**: Video numbers (`NNN`) are sequential per channel per date starting at 001.

**Failure scenarios**: Drive unavailable or rate-limited (retry, then pause and notify); storage
full (stop production, notify); file deleted by hand (detected at validation; stage re-run).

**Acceptance criteria**

- **AC-1101**: For every review-ready video, every required file in FR-1101 exists in its folder and
  its ID is recorded.
- **AC-1102**: A manifest exists for every channel and date with production, and a summary exists
  for every date.
