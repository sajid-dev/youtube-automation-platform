#!/usr/bin/env python3
"""Normalize n8n workflow exports for the repository.

Removes instance-specific and volatile fields so that export -> import -> export produces no diff,
and writes each workflow to workflows/<layer>/<name>.json based on its name prefix.
Usage: normalize_workflow.py <export_dir> <workflows_dir>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

VOLATILE_TOP = {
    "createdAt", "updatedAt", "versionId", "activeVersionId", "versionCounter", "triggerCount",
    "shared", "parentFolderId", "parentFolder", "homeProject", "scopes", "usedCredentials",
    "activeVersion", "isArchived", "active", "staticData", "pinData", "tags", "checksum",
    "versionMetadata",
}
VOLATILE_META = {"instanceId"}
LAYERS = {"main-": "main", "stage-": "stage", "cap-": "cap", "int-": "int", "ui-": "ui",
          "ops-": "ops", "test-": "test"}


def normalize(wf: dict) -> dict:
    wf = {k: v for k, v in wf.items() if k not in VOLATILE_TOP}
    meta = {k: v for k, v in (wf.get("meta") or {}).items() if k not in VOLATILE_META}
    if meta:
        wf["meta"] = meta
    else:
        wf.pop("meta", None)
    return wf


def layer_for(name: str) -> str:
    for prefix, layer in LAYERS.items():
        if name.startswith(prefix):
            return layer
    return "unsorted"


def main(src: str, dest: str) -> int:
    written = 0
    for path in sorted(Path(src).glob("*.json")):
        wf = normalize(json.loads(path.read_text(encoding="utf-8")))
        name = wf.get("name") or wf.get("id")
        target = Path(dest) / layer_for(name) / f"{name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(wf, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        written += 1
        print(f"exported {target}")
    print(f"normalize_workflow: {written} workflow(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
