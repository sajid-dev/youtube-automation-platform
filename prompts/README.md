# Prompts

Prompt templates for AI stages, loaded by the `int-prompt` workflow (spec FR-506). The folder is
mounted read-only into n8n at `/data/prompts`.

- File name: `<area>/<name>.v<N>.md`, for example `script/write_short.v1.md`. Areas and names use
  lowercase letters, digits and underscores.
- Placeholders: `{{variable}}` (spaces inside the braces are allowed). Every placeholder must get a
  value, otherwise `int-prompt` fails with `missing_variable` and the stage does not call the model.
- Active version: `settings.prompt_versions` maps `"<area>/<name>"` to the version number, for example
  `{"script/write_short": 1}`. A new version is a new file; old files stay so earlier videos remain
  reproducible, and every asset records the `prompt_version` it was made with.
- `test/` holds prompts used only by the test suite.
- Prompts hold no secrets, channel IDs or credentials.
- Output schemas: `<area>/<name>.v<N>.schema.json` next to the prompt. `int-prompt` returns it and
  `cap-llm` sends it as `output_config.format` (structured output). Mock fixtures for the prompt
  (`fixtures/llm/<area>/<name>[--<variant>].json`) must match it: `tests/lint/test_fixtures.py`
  checks every fixture against the latest schema.

## Prompts in use (Milestones 3 and 4)

| Prompt | Used by | Schema |
| ------ | ------- | ------ |
| `niche/candidates` | `main-niche-discovery` → `cap-web-research` (free-text research notes) | — |
| `niche/candidates_extract` | `cap-web-research` extraction (route `extract`, Claude Haiku 5.5): candidates from the notes | yes |
| `niche/evaluate` | `main-niche-discovery` → `cap-llm`: five scores with rationale, pillars, example topics, risk flags; version 2 adds 3–5 suggested channel names (FR-209) | yes |
| `niche/channel_names` | `main-niche-names` → `cap-llm`: more channel names for one niche on the Operator's request, avoiding earlier suggestions and names in use (FR-209) | yes |
| `topic/candidates` | `stage-topic-select` → `cap-llm` (route `topic_select`) | yes |
| `topic/duplicate_judge` | `stage-topic-select`: candidates between 0.30 and the similarity threshold | yes |
| `research/notes` | `stage-research` → `cap-web-research` (cited notes; no individualized medical, legal or financial advice, BR-501); version 2 adds `{{prior_research}}`, earlier research of the channel on a similar topic to reuse (FR-112) | — |
| `research/extract_sources` | `cap-web-research` extraction (route `extract`, Claude Haiku 5.5): summary, key facts, caveats; reused pages have IDs `k1`.. | yes |
| `script/write` | `stage-script-write` → `cap-llm` (route `script_write`): hook and sections, each line with its source IDs; previous feedback included | yes |
| `script/check` | `stage-script-check` → `cap-llm` (route `script_check`): claims against the research notes, hook, structure, clarity, length, advice | yes |
| `storyboard/plan` | `stage-storyboard` → `cap-llm` (route `storyboard`): scenes with the narration word for word, visual type, prompt, motion, framing | yes |
| `thumbnail/text` | `stage-thumbnail` → `cap-llm` (route `thumbnail`): headline (1-40 characters) and background prompt | yes |
| `metadata/write` | `stage-metadata` → `cap-llm` (route `metadata`): title, description, tags, hashtags, category | yes |
| `compliance/youtube` | `stage-compliance` → `cap-llm` (route `compliance`, Claude Haiku 5.5, with contact sheets and thumbnails): findings against YouTube's rules (spec 028) | yes |
| `violation/policies` | `main-violation-analysis` → `cap-web-research` (YouTube's help pages only, spec 029) | — |
| `violation/analyze` | `main-violation-analysis` → `cap-llm` (route `violation`): likely causes, policies, corrections, proposed lessons | yes |

`topic/candidates`, `script/write`, `storyboard/plan`, `thumbnail/text`, `metadata/write` and `compliance/youtube` take
`{{lessons}}`: the approved violation lessons (`violation_lessons_text()`, spec 029).

Mock fixtures for the Milestone 4 prompts: `script/write--short` and `--long` (chosen by the stage from the
video's format through `mock_fallback_variant`), `script/check` (pass) and `--fail` (an unsupported claim and
a hook issue), `storyboard/plan--short` and `--long` (narration equal to the matching script),
`thumbnail/text`, `metadata/write` and `--too_long` (over YouTube's limits), `compliance/youtube` (no findings) and `--fail`
(one frame and one title finding). Tests pick a failing variant
with `settings.mock_llm`, for example `{"script/check": "fail"}`.
