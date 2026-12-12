# Feature Specification: Video and Audio Generation Settings

**Feature ID**: 020 · **Status**: Specified, not clarified or planned · **Depends on**: 008, 009, 010

**Source**: section 2 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

Duration ranges are a setting (`duration_range_s`). Output size is fixed at 1080p in the renderer. A channel can supply a font for thumbnails; on-screen text uses one built-in font.

## Requirements

- **FR-2001**: Add configurable video duration settings.
- **FR-2002**: Allow users to specify the desired video length.
- **FR-2003**: Support separate duration settings for YouTube Shorts and regular videos.
- **FR-2004**: Add video resolution selection, including:
  - 1080p
  - 2K
  - 4K
  - 8K
  - Other resolutions supported by the selected AI model.
- **FR-2005**: Add support for different channel types:
  - **Faceless Channel:** Generate videos without showing a person or host.
  - **Music-Only Channel:** Generate music without video content.
- **FR-2006**: For music-only channels, allow users to configure the desired music duration.
- **FR-2007**: Allow users to select fonts for text displayed in each channel.

## To clarify before planning

- Conflict: the constitution's quality gate requires 30–60 s Shorts, 5–10 min long-form, voiceover and captions. Custom durations and music-only channels need an amendment.
- YouTube takes video only. What should a music-only upload show?
- 2K to 8K: is it needed? It raises generation cost and renderer load (the renderer is limited to 3 CPUs and 4 GB).
