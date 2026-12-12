"""The channel registration form's two code nodes: what is typed, and what a refusal says."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parents[2] / "workflows/ui/ui-channel-onboarding.json"
CODE = {n["name"]: n["parameters"]["jsCode"] for n in json.loads(WORKFLOW.read_text())["nodes"] if "jsCode" in n["parameters"]}


def run(node: str, form: dict, item: dict) -> dict:
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = f"""
      const form = {json.dumps(form)}, item = {json.dumps(item)};
      const $input = {{ first: () => ({{ json: item }}) }};
      const $ = (name) => ({{ isExecuted: name === 'Register channel', first: () => ({{ json: name === 'Register channel' ? form : {{ niches: [] }} }}) }});
      const out = new Function('$', '$input', {json.dumps(CODE[node])})($, $input);
      console.log(JSON.stringify(out[0].json));
    """
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)


@pytest.mark.parametrize("typed, budget", [("", None), ("10", 10), ("0", 0), ("ten", -1)])
def test_an_empty_budget_stays_empty_and_wrong_values_reach_the_database_check(typed, budget):
    out = run("From form", {"Channel budget USD (optional)": typed, "Allocation weight": ""}, {})
    assert (out["budget_usd"], out["allocation_weight"]) == (budget, 1)


def test_an_api_key_typed_as_the_voice_id_is_not_stored():
    assert run("From form", {"Voice ID": "sk_0123456789abcdef"}, {})["voice"] == {"invalid_json": True}
    assert run("From form", {"Voice ID": "21m00Tcm4TlvDq8ikWAM"}, {})["voice"] == {"voice_id": "21m00Tcm4TlvDq8ikWAM"}


@pytest.mark.parametrize("error, words", [
    ({"message": "allocation_exceeds_daily_cap", "error": {"description": "channel budgets average 50.00 a day, above the daily cap 30"}},
     "above the daily cap 30"),
    ({"error": {"message": 'duplicate key value violates unique constraint "channels_slug_key"'}}, "slug already exists"),
    ({"error": {"message": 'new row violates check constraint "channels_budget_usd_check"'}}, "must be more than 0"),
])
def test_a_refusal_says_what_to_do(error, words):
    assert words in run("Refused", {}, error)["error"]["message"]
