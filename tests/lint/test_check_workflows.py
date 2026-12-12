"""Tests for scripts/check_workflows.py: one passing fixture and one failing case per rule."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
import check_workflows as cw  # noqa: E402

VALID = json.loads((FIXTURES / "valid_stage.json").read_text())
# Built at runtime so no key-shaped literal sits in the repository (gitleaks would flag it).
FAKE_GOOGLE_KEY = "AI" + "za" + "SyA1234567890abcdefghijklmnopqrstuv"


def rules(wf: dict) -> set[str]:
    return {v.rule for v in cw.check_workflow(Path("x.json"), wf)}


def variant(mutate) -> dict:
    wf = copy.deepcopy(VALID)
    mutate(wf)
    return wf


def code_node(code: str) -> dict:
    return {"id": "c", "name": "Code", "type": "n8n-nodes-base.code", "position": [0, 0],
            "parameters": {"jsCode": code}}


def test_valid_fixture_passes():
    assert rules(VALID) == set()


def test_cli_exit_codes(tmp_path):
    ok = subprocess.run([sys.executable, str(ROOT / "scripts/check_workflows.py"), str(FIXTURES / "valid_stage.json")])
    bad = subprocess.run([sys.executable, str(ROOT / "scripts/check_workflows.py"), str(FIXTURES / "leaky_secret.json")],
                         capture_output=True, text=True)
    assert ok.returncode == 0
    assert bad.returncode == 1 and "W008" in bad.stdout


@pytest.mark.parametrize(
    "rule, mutate",
    [
        ("W001", lambda wf: wf.update(name="my-workflow")),
        ("W002", lambda wf: wf.update(description="  ")),
        ("W002", lambda wf: wf.pop("description")),
        ("W003", lambda wf: wf["nodes"].extend(
            {"id": f"n{i}", "name": f"Set {i}", "type": "n8n-nodes-base.set", "position": [0, 0], "parameters": {}}
            for i in range(40))),
        ("W004", lambda wf: wf["nodes"].append(
            {"id": "x", "name": "Run ffmpeg", "type": "n8n-nodes-base.executeCommand", "position": [0, 0],
             "parameters": {"command": "ffmpeg -i in.mp4 out.mp4"}})),
        ("W004", lambda wf: wf["nodes"].append(
            {"id": "x", "name": "SSH", "type": "n8n-nodes-base.ssh", "position": [0, 0], "parameters": {}})),
        ("W005", lambda wf: wf["nodes"].append(code_node("\n".join(f"const a{i} = {i};" for i in range(101))))),
        ("W006", lambda wf: wf["nodes"].append(code_node("const r = await fetch('https://x');"))),
        ("W006", lambda wf: wf["nodes"].append(code_node("const r = await this.helpers.httpRequest({url: 'x'});"))),
        ("W006", lambda wf: wf["nodes"].append(code_node("const cp = require('child_process');"))),
        ("W006", lambda wf: wf["nodes"].append(code_node("const k = $env.ANTHROPIC_KEY;"))),
        ("W006", lambda wf: wf["nodes"].append(code_node("// run ffmpeg here"))),
        ("W007", lambda wf: wf["settings"].pop("errorWorkflow")),
        ("W008", lambda wf: wf["nodes"].append(
            {"id": "h", "name": "HTTP", "type": "n8n-nodes-base.httpRequest", "position": [0, 0],
             "parameters": {"url": "https://x?key=" + FAKE_GOOGLE_KEY}})),
        ("W008", lambda wf: wf["nodes"].append(
            {"id": "h", "name": "HTTP", "type": "n8n-nodes-base.httpRequest", "position": [0, 0],
             "parameters": {"password": "hunter2hunter2hunter2"}})),
    ],
)
def test_rule_violations_are_reported(rule, mutate):
    assert rule in rules(variant(mutate))


def test_expression_in_secret_named_field_is_allowed():
    wf = variant(lambda wf: wf["nodes"].append(
        {"id": "h", "name": "HTTP", "type": "n8n-nodes-base.httpRequest", "position": [0, 0],
         "parameters": {"token": "={{ $json.page_token }}"}}))
    assert "W008" not in rules(wf)


def test_called_sub_workflows_do_not_need_error_workflow():
    for prefix in ("cap-", "int-", "test-"):
        wf = variant(lambda wf: (wf.update(name=prefix + "thing"), wf["settings"].pop("errorWorkflow")))
        assert "W007" not in rules(wf)


def test_invalid_json_is_reported(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert [v.rule for v in cw.check_file(bad)] == ["W009"]
    notwf = tmp_path / "notwf.json"
    notwf.write_text('{"name": "x"}')
    assert [v.rule for v in cw.check_file(notwf)] == ["W009"]
