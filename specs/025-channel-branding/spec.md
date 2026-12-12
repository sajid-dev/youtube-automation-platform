# Feature Specification: Channel Creation and Branding

**Feature ID**: 025 · **Status**: Specified, not clarified or planned · **Depends on**: 006, 009, 010

**Source**: section 7 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

Onboarding takes brand assets; thumbnails use the logo and font. No AI brand image, intro frame or subscribe end screen.

## Requirements

- **FR-2501**: When creating a channel, provide an option to automatically generate a channel brand image using an available AI image-generation model.
- **FR-2502**: Add separate settings to configure the AI model and image-generation preferences for channel branding.
- **FR-2503**: Allow users to choose whether they want to generate a channel image during channel creation.
- **FR-2504**: If a channel does not have a brand image, provide an option to generate one later.
- **FR-2505**: Allow users to upload or generate channel-specific branding assets.
- **FR-2506**: Add the channel's brand image as the first frame of every generated video.
- **FR-2507**: Add a subscribe image or subscribe screen as the final frame of every generated video.

## To clarify before planning

- How long are the first and last frames, and do they count toward the duration limits?
