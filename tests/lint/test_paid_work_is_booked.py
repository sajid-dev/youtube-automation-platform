"""A paid call that fails after the provider delivered is booked, not released."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

CAP = Path(__file__).resolve().parents[2] / "workflows/cap"


def run(workflow: str, node: str, executed: str | None) -> dict:
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    code = next(n for n in json.loads((CAP / f"{workflow}.json").read_text())["nodes"] if n["name"] == node)["parameters"]["jsCode"]
    script = f"""
      const plan = {{ chars: 1500, duration_s: 5, entry_id: 7 }};
      const $json = {{ error: {{ code: 'write_failed' }} }};
      const $ = (name) => ({{ isExecuted: name === {json.dumps(executed)},
        first: () => ({{ json: name === 'Reserve' ? {{ entry_id: 7 }} : {{ op: 'submit', plan }} }}) }});
      console.log(JSON.stringify(new Function('$', '$json', {json.dumps(code)})($, $json)[0].json));
    """
    return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)


@pytest.mark.parametrize("workflow, node, after, units", [
    ("cap-image", "Release request", "Download", {"image": 1}),
    ("cap-tts", "Release request", "Audio file", {"tts_1k_chars": 1.5}),
    ("cap-video-clip", "Release failed", "Download", {"video_second": 5}),
])
def test_released_only_while_nothing_was_delivered(workflow, node, after, units):
    before = run(workflow, node, None)
    assert (before["operation"], before["entry_id"], "units" in before) == ("release", 7, False)
    delivered = run(workflow, node, after)
    assert (delivered["operation"], delivered["entry_id"], delivered["units"]) == ("settle", 7, units)
