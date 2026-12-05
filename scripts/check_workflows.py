#!/usr/bin/env python3
"""Workflow lint: enforces constitution principles I and III on exported n8n workflow JSON.

Usage: python3 scripts/check_workflows.py [PATH ...]   (default: workflows/)
Exits 1 when any rule is violated, printing one line per violation.

Rules
  W001 name must start with an allowed role prefix
  W002 workflow must have a non-empty description
  W003 at most 40 nodes (sticky notes excluded)
  W004 forbidden node types (Execute Command, SSH, local file trigger)
  W005 Code node longer than 100 lines
  W006 Code node makes network calls, spawns processes, or reads environment variables
  W007 main-/stage-/ops-/ui- workflows must set an Error Workflow
  W008 secret-like value present
  W009 file is not a valid n8n workflow export
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ALLOWED_PREFIXES = ("main-", "stage-", "cap-", "int-", "ui-", "ops-", "test-")
ERROR_WORKFLOW_REQUIRED = ("main-", "stage-", "ops-", "ui-")
MAX_NODES = 40
MAX_CODE_LINES = 100
STICKY_TYPE = "n8n-nodes-base.stickyNote"
CODE_TYPES = {"n8n-nodes-base.code", "n8n-nodes-base.function", "n8n-nodes-base.functionItem"}
FORBIDDEN_TYPES = {
    "n8n-nodes-base.executeCommand": "Execute Command node (FFmpeg/shell belongs in the renderer)",
    "n8n-nodes-base.ssh": "SSH node",
    "n8n-nodes-base.localFileTrigger": "Local File Trigger node",
}
CODE_FORBIDDEN = [
    (re.compile(r"\bfetch\s*\("), "fetch()"),
    (re.compile(r"\$http\b"), "$http"),
    (re.compile(r"\bXMLHttpRequest\b"), "XMLHttpRequest"),
    (re.compile(r"helpers\.(httpRequest|request)\w*\s*\("), "this.helpers.httpRequest"),
    (re.compile(r"require\(\s*['\"](node:)?(https?|net|tls|dgram|child_process|axios|undici|node-fetch)['\"]\s*\)"), "network/process module"),
    (re.compile(r"\bimport\s+(requests|urllib|http\.client|subprocess|socket)\b"), "network/process module (Python)"),
    (re.compile(r"\bchild_process\b|\bexecSync\b|\bspawn\s*\("), "process spawning"),
    (re.compile(r"\bffmpeg\b", re.IGNORECASE), "FFmpeg (rendering belongs in the renderer)"),
    (re.compile(r"\$env\b|process\.env\b|os\.environ\b"), "environment variable access"),
]
SECRET_PATTERNS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"), "Anthropic API key"),
    (re.compile(r"\bsk-[A-Za-z0-9]{32,}"), "API key (sk-...)"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{35}"), "Google API key"),
    (re.compile(r"ya29\.[0-9A-Za-z_\-]{20,}"), "Google OAuth access token"),
    (re.compile(r"1//0[0-9A-Za-z_\-]{30,}"), "Google OAuth refresh token"),
    (re.compile(r"GOCSPX-[0-9A-Za-z_\-]{20,}"), "Google OAuth client secret"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    (re.compile(r"\bxox[abprs]-[0-9A-Za-z\-]{10,}"), "Slack token"),
    (re.compile(r"\bgh[pousr]_[0-9A-Za-z]{30,}"), "GitHub token"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9+/=_\-\.]{24,}"), "Authorization header value"),
]
SECRET_KEY_NAME = re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token|authorization|client[_-]?secret|xi-api-key)")


@dataclass
class Violation:
    path: Path
    rule: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.rule} {self.message}"


def iter_strings(value, key=""):
    """Yield (key, string) for every string in a nested JSON value."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from iter_strings(v, str(k))
    elif isinstance(value, list):
        for v in value:
            yield from iter_strings(v, key)
    elif isinstance(value, str):
        yield key, value


def code_of(node: dict) -> str:
    params = node.get("parameters") or {}
    return "\n".join(
        str(params[k]) for k in ("jsCode", "pythonCode", "functionCode", "code") if params.get(k)
    )


def check_workflow(path: Path, wf: dict) -> list[Violation]:
    out: list[Violation] = []
    v = lambda rule, msg: out.append(Violation(path, rule, msg))  # noqa: E731

    name = wf.get("name") or ""
    if not name.startswith(ALLOWED_PREFIXES):
        v("W001", f"name {name!r} must start with one of {', '.join(ALLOWED_PREFIXES)}")

    description = wf.get("description")
    if not isinstance(description, str) or not description.strip():
        v("W002", "missing description (purpose, inputs, outputs, credentials, failure behavior)")

    nodes = [n for n in wf.get("nodes", []) if n.get("type") != STICKY_TYPE]
    if len(nodes) > MAX_NODES:
        v("W003", f"{len(nodes)} nodes (max {MAX_NODES}); split into sub-workflows")

    for node in nodes:
        ntype, nname = node.get("type", ""), node.get("name", "?")
        if ntype in FORBIDDEN_TYPES:
            v("W004", f"node {nname!r}: {FORBIDDEN_TYPES[ntype]} is not allowed")
        if ntype in CODE_TYPES:
            code = code_of(node)
            lines = len(code.splitlines())
            if lines > MAX_CODE_LINES:
                v("W005", f"Code node {nname!r} has {lines} lines (max {MAX_CODE_LINES})")
            for pattern, label in CODE_FORBIDDEN:
                if pattern.search(code):
                    v("W006", f"Code node {nname!r} uses {label}")

    if name.startswith(ERROR_WORKFLOW_REQUIRED):
        if not (wf.get("settings") or {}).get("errorWorkflow"):
            v("W007", "settings.errorWorkflow is not set (must point to ops-error-handler)")

    for key, text in iter_strings({k: val for k, val in wf.items() if k != "credentials"}):
        for pattern, label in SECRET_PATTERNS:
            if pattern.search(text):
                v("W008", f"secret-like value ({label}) in field {key!r}")
        if SECRET_KEY_NAME.search(key) and len(text) >= 12 and not text.startswith("=") \
                and "{{" not in text and not re.fullmatch(r"[A-Za-z_\-]+", text):
            v("W008", f"literal value in secret-like field {key!r}; use an n8n credential")
    return out


def check_file(path: Path) -> list[Violation]:
    try:
        wf = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [Violation(path, "W009", f"cannot parse JSON: {exc}")]
    if not isinstance(wf, dict) or not isinstance(wf.get("nodes"), list):
        return [Violation(path, "W009", "not an n8n workflow export (no 'nodes' list)")]
    return check_workflow(path, wf)


def collect(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        files.extend(sorted(p.rglob("*.json")) if p.is_dir() else [p])
    return files


def main(argv: list[str]) -> int:
    files = collect(argv or ["workflows"])
    violations = [viol for f in files for viol in check_file(f)]
    for viol in violations:
        print(viol)
    print(f"check_workflows: {len(files)} file(s), {len(violations)} violation(s)", file=sys.stderr)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
