"""T060: /captions builds SRT, VTT, JSON (and ASS for Shorts) from character alignments."""

import json
import re

from tests.conftest import alignment

SCENE1 = "Why does bread turn brown? Heat starts a reaction between sugars and proteins."
SCENE2 = "Chemists call it the Maillard reaction, and it also flavours coffee, steak and toast."


def two_scenes(work):
    a1 = alignment(work / "a1.json", SCENE1, 6.0)
    a2 = alignment(work / "a2.json", SCENE2, 7.0)
    return [a1, a2], [0, 6000]


def parse_srt(text):
    blocks = [b for b in text.strip().split("\n\n") if b]
    cues = []
    for b in blocks:
        lines = b.split("\n")
        m = re.match(r"(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})$", lines[1])
        assert m, lines
        g = [int(x) for x in m.groups()]
        cues.append(((g[0] * 3600 + g[1] * 60 + g[2]) * 1000 + g[3], (g[4] * 3600 + g[5] * 60 + g[6]) * 1000 + g[7],
                     lines[2:]))
    return cues


def test_long_form_cues_respect_line_and_duration_limits(client, work):
    al, offsets = two_scenes(work)
    body = client.post("/captions", json={"alignments": al, "scene_offsets_ms": offsets, "output_dir": f"{work}/cap",
                                          "style": "long_form", "total_duration_ms": 13000}).json()
    assert body["max_offset_error_ms"] == 0 and body["ass"] is None
    srt = parse_srt(open(body["srt"]).read())
    assert len(srt) == body["cue_count"] >= 3
    for start, end, lines in srt:
        assert len(lines) <= 2 and all(len(line) <= 42 for line in lines)
        assert 0 < end - start <= 7000 and end <= 13000
    assert all(srt[i][1] <= srt[i + 1][0] for i in range(len(srt) - 1))
    assert " ".join(" ".join(c[2]) for c in srt) == f"{SCENE1} {SCENE2}"


def test_vtt_parses_and_matches_srt_times(client, work):
    al, offsets = two_scenes(work)
    body = client.post("/captions", json={"alignments": al, "scene_offsets_ms": offsets, "output_dir": f"{work}/cap",
                                          "style": "long_form"}).json()
    vtt = open(body["vtt"]).read()
    assert vtt.startswith("WEBVTT\n\n")
    times = re.findall(r"^(\d\d:\d\d:\d\d\.\d{3}) --> (\d\d:\d\d:\d\d\.\d{3})$", vtt, re.M)
    srt_times = re.findall(r"^(\d\d:\d\d:\d\d,\d{3}) --> (\d\d:\d\d:\d\d,\d{3})$", open(body["srt"]).read(), re.M)
    assert [(a.replace(".", ","), b.replace(".", ",")) for a, b in times] == srt_times


def test_word_timings_equal_the_alignment_plus_offset(client, work):
    al, offsets = two_scenes(work)
    body = client.post("/captions", json={"alignments": al, "scene_offsets_ms": offsets, "output_dir": f"{work}/cap",
                                          "style": "long_form"}).json()
    data = json.load(open(body["json"]))
    words = [w for c in data["cues"] for w in c["words"]]
    raw = json.load(open(al[1]))
    first = SCENE2.split()[0]
    w = next(x for x in words if x["w"] == first)
    assert abs(w["start_ms"] - (6000 + raw["character_start_times_seconds"][0] * 1000)) <= 1
    last_char_end = raw["character_end_times_seconds"][len(first) - 1] * 1000
    assert abs(w["end_ms"] - (6000 + last_char_end)) <= 1
    assert data["schema_version"] == 1 and len(words) == len(SCENE1.split()) + len(SCENE2.split())


def test_shorts_burn_in_has_one_to_three_words_and_an_ass_file(client, work):
    al, offsets = two_scenes(work)
    body = client.post("/captions", json={"alignments": al, "scene_offsets_ms": offsets, "output_dir": f"{work}/cap",
                                          "style": "shorts_burn_in", "font": "DejaVu Sans",
                                          "colors": {"text": "#FFEE00", "outline": "#101010"},
                                          "ass_path": f"{work}/intermediate/captions.ass"}).json()
    assert body["ass"] == f"{work}/intermediate/captions.ass"
    data = json.load(open(body["json"]))
    assert all(1 <= len(c["words"]) <= 3 for c in data["cues"])
    ass = open(body["ass"]).read()
    assert "Style: Burn,DejaVu Sans,88,&H0000EEFF" in ass and ",&H00101010," in ass
    assert ass.count("Dialogue:") == body["cue_count"]


def test_speech_running_past_the_next_scene_is_reported(client, work):
    al, _ = two_scenes(work)
    body = client.post("/captions", json={"alignments": al, "scene_offsets_ms": [0, 5000],
                                          "output_dir": f"{work}/cap", "style": "long_form"}).json()
    assert 750 <= body["max_offset_error_ms"] <= 1000


def test_no_cue_ends_after_the_audio(client, work):
    al, offsets = two_scenes(work)
    body = client.post("/captions", json={"alignments": al, "scene_offsets_ms": offsets, "output_dir": f"{work}/cap",
                                          "style": "long_form", "total_duration_ms": 12000}).json()
    assert body["max_offset_error_ms"] > 0
    assert max(end for _, end, _ in parse_srt(open(body["srt"]).read())) <= 12000


def test_invalid_requests(client, work):
    al, _ = two_scenes(work)
    base = {"alignments": al, "scene_offsets_ms": [0, 6000], "output_dir": f"{work}/cap", "style": "long_form"}
    assert client.post("/captions", json={**base, "scene_offsets_ms": [0]}).json()["code"] == "invalid_spec"
    assert client.post("/captions", json={**base, "style": "karaoke"}).json()["code"] == "invalid_spec"
    assert client.post("/captions", json={**base, "colors": {"text": "red"}}).json()["code"] == "invalid_spec"
    assert client.post("/captions", json={**base, "output_dir": "/etc"}).json()["code"] == "invalid_path"
    (work / "bad.json").write_text("{}")
    assert client.post("/captions", json={**base, "alignments": [al[0], str(work / "bad.json")]}).json()["code"] == "invalid_spec"
