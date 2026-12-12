"""T059: /audio/concat joins scene audio, normalizes loudness and returns offsets."""

from tests.conftest import tone


def test_offsets_are_cumulative_input_durations_and_loudness_is_normalized(client, work):
    lengths = [6.0, 8.5, 5.25]  # loudness meters agree to well under 1 LU only past a few seconds
    # TTS scenes come at similar levels (here all 12 dB below the target); stepped levels make FFmpeg's two
    # loudness meters disagree by about 1 LU, which says nothing about speech.
    inputs = [tone(work / f"s{i}.mp3", s, freq=300 + 100 * i, volume_db=-8) for i, s in enumerate(lengths)]
    out = f"{work}/vo/voiceover.mp3"
    body = client.post("/audio/concat", json={"inputs": inputs, "output_path": out}).json()
    expected = [0, 6000, 14500]
    assert len(body["scene_offsets_ms"]) == 3
    assert all(abs(a - b) <= 20 for a, b in zip(body["scene_offsets_ms"], expected)), body
    assert abs(body["duration_ms"] - 19750) <= 60
    probe = client.post("/probe", json={"path": out}).json()
    assert abs(probe["integrated_lufs"] - (-14)) <= 1.0, probe
    assert abs(probe["duration_ms"] - body["duration_ms"]) <= 80


def test_target_loudness_can_be_chosen(client, work):
    inputs = [tone(work / "a.mp3", 12.0)]
    out = f"{work}/v.mp3"
    client.post("/audio/concat", json={"inputs": inputs, "output_path": out, "target_lufs": -20})
    assert abs(client.post("/probe", json={"path": out}).json()["integrated_lufs"] - (-20)) <= 1.0


def test_missing_input_is_reported(client, work):
    resp = client.post("/audio/concat", json={"inputs": [f"{work}/nope.mp3"], "output_path": f"{work}/v.mp3"})
    assert resp.status_code == 422 and resp.json()["code"] == "missing_input"


def test_output_outside_work_is_refused(client, work):
    resp = client.post("/audio/concat", json={"inputs": [tone(work / "a.mp3", 0.5)], "output_path": "/tmp/v.mp3"})
    assert resp.json()["code"] == "invalid_path"


def test_empty_and_out_of_range_requests_are_invalid(client, work):
    assert client.post("/audio/concat", json={"inputs": [], "output_path": f"{work}/v.mp3"}).json()["code"] == "invalid_spec"
    resp = client.post("/audio/concat", json={"inputs": [tone(work / "a.mp3", 0.5)], "output_path": f"{work}/v.mp3",
                                              "target_lufs": 3})
    assert resp.json()["code"] == "invalid_spec"
