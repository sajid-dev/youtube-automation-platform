# Feature Specification: Media, voice and thumbnails

**Feature ID**: 009 · **Original IDs**: F6, F7, F8 · **Status**: 15 of 15 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Requirements

#### F6. AI image and selected video clip generation

**Purpose**: create the visuals for every scene.

**Inputs**: storyboard, shot plan, channel visual style, format dimensions.
**Outputs**: images in `images/`; clips in `video_clips/`; generation records with cost.

**Functional requirements**

- **FR-601**: System MUST generate at least one image for every scene at the format's aspect ratio.
- **FR-602**: System MUST generate video clips only for scenes marked eligible, up to the
  configured per-format limit (default: 2 per Short, 4 per long-form).
- **FR-603**: System MUST fall back to an image with a motion effect for any clip that fails or
  would exceed the budget.
- **FR-604**: System MUST check each visual for basic usability (file opens, correct size, no
  obvious generation failure such as a blank frame) and regenerate failures up to a configured
  limit.
- **FR-605**: Image and clip providers MUST be replaceable through configuration.

**Business rules**

- **BR-601**: Visuals must not depict real identifiable people or trademarked logos unless the
  topic requires it and it is allowed by policy; they follow the channel style.

**Failure scenarios**: provider outage (retry, then fail stage); content refused by provider
(rewrite prompt once, then fall back or fail); cost limit (fall back for clips; fail for images).

**Acceptance criteria**

- **AC-601**: Every scene in a rendered video has a visual; no video exceeds its clip limit.

#### F7. Voiceover and caption generation

**Purpose**: narrate the script and produce synchronized captions.

**Inputs**: final script, channel voice settings, language.
**Outputs**: `voiceover.mp3` (and parts in `audio/`); `captions.srt`, `captions.vtt`,
`captions.json` (word-level timings).

**Functional requirements**

- **FR-701**: System MUST generate the voiceover with the channel's configured voice, initially
  through ElevenLabs.
- **FR-702**: Changing the voiceover provider MUST require only a configuration change.
- **FR-703**: System MUST measure voiceover length and, if outside the format's range, adjust the
  script and regenerate within the retry and budget limits.
- **FR-704**: System MUST produce captions in SRT, VTT, and JSON, aligned to the actual voiceover
  audio.
- **FR-705**: Caption timing MUST be within the configured tolerance of the spoken audio (default
  300 ms).

**Business rules**

- **BR-701**: Caption text matches the spoken words; it is not a separate paraphrase.

**Failure scenarios**: TTS outage or quota (retry, then fail stage); alignment fails (re-run once,
then fail validation).

**Acceptance criteria**

- **AC-701**: Every review-ready video has all three caption files and passes the timing check.

#### F8. Thumbnail and metadata generation

**Purpose**: produce what YouTube needs to present the video.

**Inputs**: script, topic, channel branding, format.
**Outputs**: `thumbnail.png`; `metadata.json` (title, description, tags, category, language,
audience setting, synthetic-content disclosure, hashtags).

**Functional requirements**

- **FR-801**: System MUST generate a thumbnail for every video using the channel's branding; for
  long-form at 1280×720.
- **FR-802**: System MUST generate a title (≤100 characters), description (≤5,000 characters, with
  source credits where appropriate), and tags (≤500 characters total).
- **FR-803**: System MUST set the audience ("made for kids") value from the channel setting.
- **FR-804**: System MUST set the altered or synthetic content disclosure according to YouTube's
  policy for realistic AI-generated content, and show it to the Operator in the review package.
- **FR-805**: Shorts metadata MUST include the hashtag `#Shorts`.

**Business rules**

- **BR-801**: Titles and thumbnails must not misrepresent the video's content.
- **BR-802**: For Shorts, the thumbnail is stored and applied only where YouTube allows it; failure
  to apply a Shorts thumbnail does not fail the video.

**Failure scenarios**: metadata exceeds limits (regenerate or trim); thumbnail generation fails
(retry, then fail stage).

**Acceptance criteria**

- **AC-801**: 100% of uploaded videos have metadata within YouTube's limits and an explicit
  audience setting and disclosure value.
