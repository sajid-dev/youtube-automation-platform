# Implementation Plan: Google Drive assets

**Feature ID**: 011 · **Original IDs**: F11 · **Status**: 5 of 5 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 4. Google Drive integration and folder management

- Layout exactly as spec FR-1101. Folder names: channel display name sanitized; video folder
  `video-NNN-<topic-slug>` with `NNN` from `videos.sequence_no` (per channel per date).
- `int-drive-folder` resolves a path segment by segment: `drive_folders` cache → Drive search by
  name and parent (only app-created files are visible) → create. Result cached with a unique path.
- `int-drive-file` stores by `(video_id, asset_type, path)`: existing `drive_file_id` → update
  content in place; otherwise create. Records size, SHA-256, and Drive IDs in `assets`. A stage is
  complete only after this returns (spec FR-1105).
- Working copies live under `/work/<channel-slug>/<YYYY-MM-DD>/video-NNN-<slug>/` with the same
  relative paths; any missing working file is re-downloaded from Drive. Renderer scratch (segments,
  temporary files) lives in that folder's `intermediate/render/` and is deleted by `stage-package`
  once every artifact is stored in Drive (FR-906, constitution IV); the remaining working copies are
  deleted by `ops-housekeeping` when the video reaches a final status.
- `int-drive-folder` and `int-drive-file` refuse any path outside the channel's own tree
  (`Daily-Summaries/` only for `_global`); `int-drive-file` always stores into the video's own
  folder and accepts only relative paths inside it.
- `manifest.json` (per channel per date) and `Daily-Summaries/YYYY-MM-DD.json` are rewritten at
  packaging, publishing, and end of day. Schemas: [contracts/artifacts.md](contracts/artifacts.md).
