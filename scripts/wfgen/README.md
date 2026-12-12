# Workflow generators

Python scripts that write some of the n8n workflow JSON files under `workflows/`. The JSON files stay the
source of truth: they are what `scripts/import-workflows.sh` imports, what `scripts/check_workflows.py`
lints, and what an edit in the n8n editor exports back to. The generators exist because the stage
workflows share a lot of code (contract validation, error mapping, storing files in Drive) that is easier
to keep consistent in one place.

| Generator | Writes |
| --------- | ------ |
| `stages_m4a.py` | `stage-script-write`, `stage-script-check`, `stage-storyboard` |
| `stages_m4b.py` | `stage-images`, `stage-images-scene`, `stage-video-clips` |
| `stages_m4c.py` | `stage-voiceover`, `stage-captions`, `stage-thumbnail`, `stage-metadata` |
| `stages_m5.py` | `stage-render`, `stage-validate`, `stage-package`, `stage-review-request`, `int-manifest`, `ops-daily-summary` |
| `stages_m6.py` | `stage-upload`, `stage-publish`, `int-local-asset`, `int-youtube-find-upload`, `int-youtube-extras` |
| `stages_m7.py` | `ui-settings`, `ops-housekeeping`, `int-brand-file`, `ui-operations` |
| `stages_m8.py` | `cap-embed` |
| `niche_names.py` | `main-niche-names` |
| `niche_image.py` | `main-niche-image` |
| `users.py` | `ui-users` |
| `stories.py` | `ui-stories` |
| `compliance.py` | `stage-compliance` |
| `violations.py` | `ui-violations`, `main-violation-analysis` |
| `elevenlabs_flows.py` | `int-elevenlabs-flows`, `test-elevenlabs-mock` |

`wfgen.py` is the builder (stable node IDs: uuid5 of the workflow ID and node name, so a rerun changes
nothing unless the generator changed); `stage_common.py` holds the shared stage pieces.

```bash
.venv/bin/python scripts/wfgen/stages_m4a.py
.venv/bin/python scripts/check_workflows.py workflows
```

Rules:

- Regenerating overwrites the JSON file. If a generated workflow was changed in the n8n editor and
  exported, port the change into the generator first (or stop generating that file).
- Workflows from Milestones 1-3, `int-renderer`, `int-drive-file` and the `cap-image`, `cap-video-clip` and `cap-tts`
  capabilities have no generator here; edit their JSON directly.
- A Code node is limited to 100 lines and a workflow to 40 nodes (docs/workflow-conventions.md); the
  builder refuses to write a file that breaks either.
