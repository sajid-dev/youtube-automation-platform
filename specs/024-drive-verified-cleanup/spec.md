# Feature Specification: Google Drive Storage and Local File Cleanup

**Feature ID**: 024 · **Status**: Specified, not clarified or planned · **Depends on**: 011, 014

**Source**: section 6 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

Mostly built: housekeeping removes the work folder of a finished video after `work_retention_days` when all its files are in Drive. There is no manual delete button.

## Requirements

- **FR-2401**: Once a video and its associated assets have been successfully uploaded to Google Drive, remove the corresponding local files.
- **FR-2402**: Clean up associated local files, including:
  - Images.
  - Scripts.
  - Generated videos.
  - Temporary files.
  - Other generated assets.
- **FR-2403**: Maintain Google Drive links for all uploaded content so users can access their files.
- **FR-2404**: If uploaded content still exists locally, display an option to delete the local files.
- **FR-2405**: Only allow local file deletion after confirming that the corresponding content has been successfully uploaded to Google Drive.
- **FR-2406**: Never delete local files if the Google Drive upload has failed or is incomplete.
- **FR-2407**: Ensure the system verifies file integrity and upload completion before performing cleanup.

## To clarify before planning

- Should cleanup be immediate, or keep the retention period? Re-upload (019) needs the file locally or a download from Drive.
- Does the current check compare checksums with Drive? Verify before planning.
