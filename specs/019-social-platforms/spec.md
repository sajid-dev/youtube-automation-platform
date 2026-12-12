# Feature Specification: Social Media Platform Integration

**Feature ID**: 019 · **Status**: Specified, not clarified or planned · **Depends on**: 012, 013

**Source**: section 1 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

YouTube upload, publish and metadata update exist (013). No Instagram code exists. Re-upload does not exist.

## Requirements

- **FR-1901**: Add support for Instagram alongside existing supported platforms.
- **FR-1902**: Allow users to publish videos directly to Instagram.
- **FR-1903**: Support uploading, updating metadata, and managing content across all supported providers.
- **FR-1904**: Add an option to re-upload previously generated videos to YouTube, Instagram, or other supported platforms.
- **FR-1905**: Allow users to update titles, descriptions, tags, and other metadata before publishing or re-uploading.

## To clarify before planning

- Which platforms count as "existing supported"? Only YouTube is supported today.
- Verify Instagram's publishing API limits (account type, how the video file is supplied) before planning. The app is local-only.
- Constitution V: human approval applies to every new platform and to every re-upload.
