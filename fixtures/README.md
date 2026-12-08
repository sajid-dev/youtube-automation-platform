# Mock fixtures

Deterministic outputs for the mock providers (provider name `mock*` in `provider_configs`; active in the
test stack and whenever a call passes `dry_run`). The folder is mounted read-only into n8n at
`/data/fixtures`. Fixtures contain no secrets, real channel IDs or personal data; URLs use
`example.*` domains.

| Folder | Read by | Picked by |
| ------ | ------- | --------- |
| `llm/<area>/<name>[--<variant>].json` | `cap-llm` | prompt name; variant from the call's `mock_variant`, else `settings.mock_llm["<area>/<name>"]`, else the stage's `mock_fallback_variant` (the video format for `script/write` and `storyboard/plan`) |
| `web_research/<area>/<name>[--<variant>].json` | `cap-web-research` | prompt name; variant from `settings.mock_web_research` |
| `youtube_research/search[--<variant>].json` | `int-youtube-research` (when `integration_modes.youtube` is `mock`) | the call's `mock_variant` (`empty`) |
| `image/<9x16\|16x9>[--blank].png` | `cap-image` | the aspect ratio; `blank` (one flat colour, fails the renderer's image check) from `settings.mock_media.image`; `refuse` is refused without a file |
| `image/provider-<9x16\|16x9>.jpg` | `test-elevenlabs-mock` (test stack) | the mock ElevenLabs API's finished images: an aspect-ratio provider's own size (768x1376, 1376x768) and JPEG, so `cap-image` must fit them to the scene size |
| `video_clip/<9x16\|16x9>.mp4` | `cap-video-clip` | the aspect ratio; `settings.mock_media.video_clip`: `refuse` (submit refused), `fail` (every job fails), `pending` (jobs never finish), `fail_scene_NN` (only the job for `scene-NN.mp4` fails) |
| `tts/tone-NNs.mp3` + `tts/index.json` | `cap-tts` | the tone nearest to the text length at 14 characters per second times the speed; `settings.mock_media.tts`: `slow` (0.72 x that rate), `very_slow` (0.5 x) |

LLM fixture files hold `{stop_reason, usage, json | text}` shaped like a Messages API response;
`tests/lint/test_fixtures.py` checks every one against the prompt's latest output schema. The Milestone 4
script and storyboard fixtures are consistent with each other: each storyboard's narration, joined, equals
its script's spoken text word for word, the short script has 115 words and the long one 846 (inside the
format's word range), and every source ID they cite exists in `web_research/research/notes.json`.

## Media fixtures

Generated, not hand-made, by `scripts/make-media-fixtures.py` (needs FFmpeg and Pillow, so it runs in the
renderer image):

```bash
docker build --target base -t ytauto-renderer:fixtures renderer/
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo" -w /repo ytauto-renderer:fixtures \
    python scripts/make-media-fixtures.py
```

- Images: 1080x1920 and 1920x1080 PNG (gradient with shapes) and a flat `--blank` version of each.
- Clips: 5 s H.264 test pattern without audio, 1080x1920 and 1920x1080.
- Voice: 220 Hz tones with a slow tremolo (about -26 LUFS, no silences), 1-20 s in 1 s steps and 22-60 s in
  2 s steps, 16 kbps mono MP3. `tts/index.json` records each file's exact decoded length, which the mock
  uses to choose a file and to spread its alignment.

Every file is under 2 MB (the generator checks it); the whole folder is about 3 MB. Output is
deterministic apart from encoder metadata, so regenerating changes file hashes but not content.
