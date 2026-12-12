"""Spec 029: the violation analysis in the test stack (mock search, judge and embeddings;
specs/029-violation-reports/quickstart.md). The reported video is a real stub-rendered Short, uploaded privately
through the mock channel adapter."""

from __future__ import annotations

import pytest

from tests.e2e.test_production_m5 import produce
from tests.e2e.test_publishing import decide, publication
from tests.e2e.test_scheduling import advance, due_video, food_channel

ANALYSIS = "MainViolation001"


@pytest.fixture(scope="module")
def ch(h) -> dict:
    return food_channel(h)


@pytest.fixture(scope="module")
def video(h, stack, ch) -> int:
    v = due_video(h, ch, "short")
    assert produce(h, v)["status"] == "ready_for_review"
    assert decide(stack, h, v, "approve_keep_private")[0] == 200
    advance(h, v)
    assert publication(h, v)["youtube_url"]
    return v


def report(h, v: int) -> int:
    return int(h.val(f"""SELECT violation_report_create(jsonb_build_object('video_id', {v}, 'violation_type', 'removal',
        'notice', 'Your video was removed for a misleading thumbnail.')) ->> 'report_id'"""))


def row(h, rid: int) -> dict:
    return h.q(f"SELECT status, report, error FROM violation_reports WHERE id = {rid}")[0]


def test_a_report_is_analyzed_after_the_work_files_are_gone_and_the_next_one_finds_it(h, video):
    work = h.val(f"SELECT video_work_dir({video})")
    for name in ("final_video.mp4", "metadata.json"):
        h.remove_work_file(f"{work}/{name}")
    first = report(h, video)
    assert h.one(ANALYSIS, {"report_id": first})["ok"] is True, row(h, first)
    done = row(h, first)
    assert done["status"] == "ready" and done["report"]["issue"].startswith("Mock:")
    assert [p["name"] for p in done["report"]["policies"]] == ["Spam and deceptive practices"]  # the invented one is dropped
    assert done["report"]["policies"][0]["links"][0]["url"].startswith("https://support.google.com/youtube/")
    assert h.val(f"SELECT count(*) FROM violation_lessons WHERE report_id = {first} AND status = 'proposed'") == 1
    assert h.val(f"SELECT work_cleaned_at IS NULL FROM videos WHERE id = {video}") is True
    second = report(h, video)
    assert h.one(ANALYSIS, {"report_id": second})["ok"] is True, row(h, second)
    assert first in [s["report_id"] for s in row(h, second)["report"]["similar"]]


def test_a_refusal_fails_the_analysis_and_retry_finishes_it(h, video):
    rid = report(h, video)
    with h.setting("mock_llm", {"violation/analyze": "refusal"}):
        assert h.one(ANALYSIS, {"report_id": rid})["ok"] is False
    assert row(h, rid)["status"] == "failed" and row(h, rid)["error"]["code"] == "provider_refused"
    h.exec(f"SELECT violation_report_retry({rid});")
    assert h.one(ANALYSIS, {"report_id": rid})["ok"] is True, row(h, rid)


def test_a_cap_below_the_estimate_makes_no_model_call(h, ch, video):
    rid = report(h, video)
    h.exec(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
               VALUES ('web_research', 'violation', {ch["id"]}, 'mock', 'mock-priced', '{{}}', true);
               INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
               ('mock', 'mock-priced', 'input_mtok', 5, '2026-01-01'), ('mock', 'mock-priced', 'output_mtok', 25, '2026-01-01'),
               ('mock', 'mock-priced', 'web_search_1k', 10, '2026-01-01') ON CONFLICT DO NOTHING;""")
    try:
        with h.setting("violation_cap_usd", 0.0001):
            assert h.one(ANALYSIS, {"report_id": rid})["ok"] is False
    finally:
        h.exec(f"DELETE FROM provider_configs WHERE channel_id = {ch['id']} AND route = 'violation';")
    assert row(h, rid)["error"]["code"] == "budget_exceeded_run", row(h, rid)


def test_without_an_embedding_provider_the_report_is_still_made(h, video):
    active = [r["id"] for r in h.q("SELECT id FROM provider_configs WHERE capability = 'embedding' AND is_active")]
    ids = ", ".join(map(str, active)) or "0"
    h.exec(f"UPDATE provider_configs SET is_active = false WHERE id IN ({ids});")
    try:
        rid = report(h, video)
        assert h.one(ANALYSIS, {"report_id": rid})["ok"] is True, row(h, rid)
    finally:
        h.exec(f"UPDATE provider_configs SET is_active = true WHERE id IN ({ids});")
    assert row(h, rid)["report"]["similar"] == []
