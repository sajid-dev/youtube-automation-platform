"""Spec 028: the compliance stage in the test stack (mock judge; specs/028-content-compliance/quickstart.md).

The judge's verdict is chosen with settings.mock_llm["compliance/youtube"]; the fail fixture reports one frame and one
title finding, so the video goes back to images first."""

from __future__ import annotations

import pytest

from tests.e2e.test_production_m5 import outputs, produce, work_json
from tests.e2e.test_scheduling import due_video, food_channel, runs


@pytest.fixture(scope="module")
def ch(h) -> dict:
    return food_channel(h)


def checks(h, v: int) -> list[dict]:
    return h.q(f"SELECT verdict, round, findings FROM compliance_checks WHERE video_id = {v} ORDER BY id")


def entries(h, v: int, stage: str) -> int:
    return int(h.val(f"""SELECT count(*) FROM cost_entries e JOIN stage_runs s ON s.id = e.stage_run_id
                          WHERE e.video_id = {v} AND s.stage = '{stage}'"""))


def video(h, v: int) -> dict:
    return h.q(f"SELECT status::text, current_stage::text AS stage, failure_reason FROM videos WHERE id = {v}")[0]


def failing(h):
    return h.setting("mock_llm", {"compliance/youtube": "fail"})


def test_a_finding_is_fixed_without_paying_for_voice_or_thumbnail_again(h, ch):
    v = due_video(h, ch, "short")
    with failing(h), h.stages(without=("images",)):
        produce(h, v)
    assert video(h, v)["stage"] == "images", runs(h, v)
    first = checks(h, v)
    assert [(c["verdict"], c["round"]) for c in first] == [("fail", 1)]
    frame = next(f for f in first[0]["findings"] if f["target"] == "frame")
    assert frame["scene_no"] >= 1
    assert h.val(f"SELECT visual_prompt FROM scenes WHERE video_id = {v} AND scene_no = {frame['scene_no']}") == frame["replacement_prompt"]
    assert h.val(f"SELECT compliance_ok({v})") is False
    before = (entries(h, v, "voiceover"), entries(h, v, "thumbnail"))

    assert produce(h, v)["status"] == "ready_for_review", runs(h, v)
    assert [c["verdict"] for c in checks(h, v)] == ["fail", "pass"]
    assert (entries(h, v, "voiceover"), entries(h, v, "thumbnail")) == before
    assert outputs(h, v, "compliance")["verdict"] == "pass" and h.val(f"SELECT compliance_ok({v})") is True


def test_a_video_that_keeps_failing_never_reaches_review_and_retry_gives_new_rounds(h, ch):
    v = due_video(h, ch, "short")
    with failing(h):
        produce(h, v)
        assert video(h, v)["status"] == "failed", runs(h, v)
        assert "compliance_failed" in video(h, v)["failure_reason"]
        assert [c["round"] for c in checks(h, v)] == [1, 2, 3]
        assert not any(r.startswith("review_request") for r in runs(h, v))
        h.exec(f"SELECT operator_recover(jsonb_build_object('action', 'retry_video', 'video_id', {v}));")
        produce(h, v)
    assert [c["round"] for c in checks(h, v)] == [1, 2, 3, 1, 2, 3]
    h.exec(f"SELECT operator_recover(jsonb_build_object('action', 'retry_video', 'video_id', {v}));")
    assert produce(h, v)["status"] == "ready_for_review", runs(h, v)


def test_a_blocked_link_is_found_and_blocked_sources_are_not_credited(h, ch):
    v = due_video(h, ch, "short")
    with h.stages(until="validate"):
        produce(h, v)
    meta = work_json(h, v, "metadata.json")
    cited = h.val(f"""SELECT outputs -> 'sources' -> 0 ->> 'url' FROM stage_runs
                       WHERE video_id = {v} AND stage = 'research' AND status = 'succeeded' ORDER BY id DESC LIMIT 1""")
    domain = cited.split("/")[2]
    meta["description"] += "\nMore at https://bit.ly/abc and http://192.168.1.1/x"
    h.work_file(h.val(f"SELECT video_work_dir({v})") + "/metadata.json", __import__("json").dumps(meta).encode())
    stored = h.one("drive_file", {"operation": "store", "channel_id": ch["id"], "video_id": v, "asset_type": "metadata",
                                  "relative_path": "metadata.json"})
    assert stored["ok"] is True, stored
    blocked = h.val("SELECT value FROM settings WHERE key = 'compliance_blocked_domains'")
    with h.setting("compliance_blocked_domains", [*blocked, domain]):
        assert produce(h, v)["status"] == "ready_for_review", runs(h, v)
    found = checks(h, v)
    assert [c["verdict"] for c in found] == ["fail", "pass"]
    assert any(f["category"] == "link" and f.get("url", "").startswith("https://bit.ly") for f in found[0]["findings"])
    assert any(f["category"] == "link" and f.get("url", "").startswith("http://192.168.1.1") for f in found[0]["findings"])
    assert cited not in work_json(h, v, "metadata.json")["description"]
    # A file changed after the pass is no longer covered by it.
    h.exec(f"UPDATE assets SET sha256 = repeat('0', 64) WHERE video_id = {v} AND asset_type = 'metadata';")
    assert h.val(f"SELECT compliance_ok({v})") is False


def test_a_judge_refusal_fails_the_video(h, ch):
    v = due_video(h, ch, "short")
    with h.setting("mock_llm", {"compliance/youtube": "refusal"}):
        produce(h, v)
    assert video(h, v)["status"] == "failed" and "compliance_failed" in video(h, v)["failure_reason"], runs(h, v)
    assert checks(h, v) == []


def test_a_cap_below_the_estimate_makes_no_model_call(h, ch):
    v = due_video(h, ch, "short")
    h.exec(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
               VALUES ('llm', 'compliance', {ch["id"]}, 'mock', 'mock-priced', '{{}}', true);
               INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
               ('mock', 'mock-priced', 'input_mtok', 5, '2026-01-01'), ('mock', 'mock-priced', 'output_mtok', 25, '2026-01-01')
               ON CONFLICT DO NOTHING;""")
    try:
        with h.setting("compliance_cap_usd", 0.0001):
            produce(h, v)
    finally:
        h.exec(f"DELETE FROM provider_configs WHERE channel_id = {ch['id']} AND route = 'compliance';")
    assert video(h, v)["stage"] == "compliance" and video(h, v)["status"] != "ready_for_review", runs(h, v)
    assert checks(h, v) == [] and entries(h, v, "compliance") == 0
