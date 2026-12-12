#!/usr/bin/env python3
"""Copy workflows/ui/form-theme.css into every n8n form page of the workflows.

n8n styles each form page from its own node (options.customCss on Form Trigger and Form nodes), so the
theme is kept in one CSS file and written into each node by this script. Run it after editing the CSS;
--check only reports nodes whose CSS differs (exit 1), for the lint tests.
Usage: scripts/apply-form-theme.py [--check]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "workflows" / "ui" / "form-theme.css"
FORM_TYPES = {"n8n-nodes-base.formTrigger", "n8n-nodes-base.form"}


def styled(node: dict) -> bool:
    """Form nodes that draw a page: triggers, form pages and text completion pages (not redirects)."""
    if node.get("type") not in FORM_TYPES:
        return False
    p = node.get("parameters") or {}
    if node["type"] == "n8n-nodes-base.form" and p.get("operation") == "completion":
        return p.get("respondWith", "text") == "text"
    return True


def workflow_files() -> list[Path]:
    return sorted(p for p in (ROOT / "workflows").rglob("*.json") if "templates" not in p.parts)


def main(argv: list[str]) -> int:
    check = "--check" in argv
    css = CSS.read_text(encoding="utf-8").strip()
    stale = []
    for path in workflow_files():
        text = path.read_text(encoding="utf-8")
        wf = json.loads(text)
        changed = False
        for node in wf.get("nodes", []):
            if not styled(node):
                continue
            options = node.setdefault("parameters", {}).setdefault("options", {})
            if options.get("customCss") != css:
                stale.append(f"{path.relative_to(ROOT)}: {node['name']}")
                options["customCss"] = css
                changed = True
        if changed and not check:
            # Same layout as the files in the repository (key order kept, non-ASCII text as is).
            path.write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for line in stale:
        print(("form theme differs: " if check else "form theme written: ") + line)
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
