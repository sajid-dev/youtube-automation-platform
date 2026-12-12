# Feature Specification: Script and storyboard

**Feature ID**: 008 · **Original IDs**: F4, F5 · **Status**: 4 of 4 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Requirements

#### F4. Shorts and long-form production

**Purpose**: produce both formats with format-specific rules from one pipeline.

**Inputs**: slot (format, channel); format settings.
**Outputs**: a video record progressing through the stages in F5–F10 to "ready for review".

**Functional requirements**

- **FR-401**: System MUST produce Shorts of 30–60 seconds in vertical 9:16 format.
- **FR-402**: System MUST produce long-form videos of 5–10 minutes in horizontal 16:9 format.
- **FR-403**: Duration ranges, scene counts, clip limits, and similar format settings MUST be
  configurable per format.
- **FR-404**: Each video MUST move through these stages in order, with status recorded for each:
  topic selection, research, script, script check, storyboard, scene and shot plan, images, video
  clips, voiceover, captions, thumbnail, metadata, render, quality validation, review, upload,
  publish tracking.

**Business rules**

- **BR-401**: A Short targets about 75–150 spoken words; a long-form video about 750–1,500 words
  (about 150 words per minute), adjusted by measured voiceover length.
- **BR-402**: A Short opens with a hook in its first 3 seconds.

**Failure scenarios**: final length outside the range (fix via script or voiceover adjustment, or
fail validation).

**Acceptance criteria**

- **AC-401**: 100% of Shorts sent for review are 30–60 seconds and vertical; 100% of long-form
  videos sent for review are 5–10 minutes and horizontal.

#### F5. Script and storyboard generation

**Purpose**: turn the researched topic into a checked script and a scene-by-scene plan.

**Inputs**: topic, research sources, channel settings (tone, language, audience), format.
**Outputs**: `script.md`; script check result; `storyboard.json` with scenes and shots.

**Functional requirements**

- **FR-501**: System MUST generate a script that fits the format's length and the channel's tone
  and language.
- **FR-502**: System MUST check each script for quality (hook, structure, clarity, length) and
  facts: every factual claim is supported by a collected source or removed.
- **FR-503**: System MUST regenerate a script that fails the check, up to a configured limit
  (default 2 attempts), then fail the video with reasons.
- **FR-504**: System MUST create a storyboard that splits the script into scenes, each with its
  narration segment, approximate timing, visual description, visual type (image or video clip),
  and any on-screen text.
- **FR-505**: System MUST create a shot plan for each scene (framing, motion, transitions) and keep
  a consistent visual style for the channel.
- **FR-506**: System MUST record which prompt version produced each script and storyboard.

**Business rules**

- **BR-501**: Scripts must not give individualized medical, legal, or financial advice and must
  not present unsupported claims as fact.
- **BR-502**: Only scenes the storyboard marks as high-value (for example the opening hook or key
  moments) are eligible for video clips, up to the format's clip limit.

**Failure scenarios**: script repeatedly fails checks (video fails, Operator notified); sources
contradict each other (claim removed or presented as disputed).

**Acceptance criteria**

- **AC-501**: Every script sent onward has a passing check result linking each factual claim to a
  source.
- **AC-502**: Every storyboard covers the full script with no gaps in narration.
