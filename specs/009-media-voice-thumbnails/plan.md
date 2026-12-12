# Implementation Plan: Media, voice and thumbnails

**Feature ID**: 009 · **Original IDs**: F6, F7, F8 · **Status**: 15 of 15 tasks checked

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 7. Voiceover and caption processing

1. `stage-voiceover` sends each scene's narration to `cap-tts` (ElevenLabs with timestamps,
   channel voice, continuity hints), saving `audio/scene-NN.mp3` and `audio/scene-NN.alignment.json`.
2. The renderer `audio/concat` endpoint measures each scene, joins them, normalizes loudness to
   about −14 LUFS, and returns `voiceover.mp3` plus scene offsets.
3. If total length is outside the format range: ≤ 15 % off → regenerate the affected scenes at an
   adjusted speed; otherwise → back to `script_write` with a corrected word target.
4. `stage-captions` calls renderer `captions` with alignments and offsets → `captions.srt`,
   `captions.vtt`, `captions.json` (word timings), and for Shorts `captions.ass` (1–3 words per
   cue, channel font and colors).
5. Validation re-checks offsets against measured durations (≤ 300 ms) and that no cue passes the
   audio end.
