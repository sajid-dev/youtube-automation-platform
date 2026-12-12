"""T039/T040/T041/T042: cap-llm, cap-web-research and int-youtube-research in the test stack (mock
providers; contracts/capabilities.md). The mock path reads fixtures/llm, fixtures/web_research and
fixtures/youtube_research; it goes through the same prompt, budget, retry and parsing nodes as the live
path, which is not exercised here (no provider keys; see docs/runbooks/provider-keys.md).

Priced runs use a channel-scoped provider config with a test-only mock model ('mock-priced'), so the
global mock prices stay at zero for every other test.
"""

from __future__ import annotations

import contextlib
import uuid

import pytest

from tests.e2e.conftest import assert_error, youtube_limit

LLM = "CapLlm0000000001"
WEB = "CapWebResearch01"
YT = "IntYtResearch001"


@pytest.fixture(scope="module")
def ch(h) -> int:
    return h.active_channel()["id"]


def entries(h, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    return h.q(f"""SELECT capability::text, provider, model, attempt, status::text, actual_usd::float AS actual
                     FROM cost_entries WHERE id IN ({', '.join(map(str, ids))}) ORDER BY id""")


@contextlib.contextmanager
def priced_channel(h, *, model: str = "mock-priced", priced: bool = True):
    """A channel whose llm and web_research configs use a mock model with a real-looking price."""
    c = h.active_channel()["id"]
    for cap in ("llm", "web_research"):
        h.exec(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
                   VALUES ('{cap}', 'default', {c}, 'mock', '{model}', '{{}}', true);""")
    if priced:
        h.exec(f"""INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
                   ('mock', '{model}', 'input_mtok', 5, '2026-01-01'), ('mock', '{model}', 'output_mtok', 25, '2026-01-01'),
                   ('mock', '{model}', 'web_search_1k', 10, '2026-01-01')
                   ON CONFLICT DO NOTHING;""")
    yield c


# ---- cap-llm -----------------------------------------------------------------------------------
def test_llm_success_settles_one_entry(h, ch):
    out = h.one(LLM, {"channel_id": ch, "prompt_name": "test/greeting", "variables": {"name": "Ada", "topic": "bread"}})
    assert out["ok"] is True and out["error"] is None, out
    assert out["result"]["text"] == "Hello from the mock provider." and out["result"]["stop_reason"] == "end_turn"
    assert out["provider"] == "mock" and out["prompt_version"] == "test/greeting.v1"
    assert set(out["cost"]) == {"estimated_usd", "actual_usd", "is_estimated_actual", "cost_entry_ids"}
    assert entries(h, out["cost"]["cost_entry_ids"]) == [
        {"capability": "llm", "provider": "mock", "model": "mock", "attempt": 1, "status": "settled", "actual": 0}]


def test_llm_refusal_is_not_retried(h, ch):
    out = h.one(LLM, {"channel_id": ch, "prompt_name": "test/greeting", "mock_variant": "refusal",
                      "variables": {"name": "Ada", "topic": "bread"}})
    assert_error(out, "provider_refused", retryable=False)
    assert [e["attempt"] for e in entries(h, out["cost"]["cost_entry_ids"])] == [1]


def test_llm_max_tokens_retries_once_with_a_larger_limit(h, ch):
    out = h.one(LLM, {"channel_id": ch, "prompt_name": "test/greeting", "mock_variant": "max_tokens",
                      "variables": {"name": "Ada", "topic": "bread"}, "max_output_tokens": 1000})
    assert_error(out, "invalid_output")
    rows = entries(h, out["cost"]["cost_entry_ids"])
    # Two requests, each with its own settled entry (cost_entries.attempt is the stage attempt).
    assert len(rows) == 2 and {r["status"] for r in rows} == {"settled"}, rows


def test_llm_invalid_json_against_a_schema_is_invalid_output(h, ch):
    out = h.one(LLM, {"channel_id": ch, "prompt_name": "test/greeting", "mock_variant": "invalid_json",
                      "variables": {"name": "Ada", "topic": "bread"},
                      "output_schema": {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}})
    assert_error(out, "invalid_output")


@pytest.mark.parametrize("payload, code", [
    ({"prompt_name": "test/greeting"}, "invalid_input"),
    ({"channel_id": 1, "prompt_name": "Greeting"}, "invalid_input"),
    ({"channel_id": 1, "prompt_name": "test/greeting", "mock_variant": "Bad-Variant"}, "invalid_input"),
])
def test_llm_validates_its_input(h, payload, code):
    assert_error(h.one(LLM, payload), code, retryable=False)


def test_llm_images_are_validated_and_the_mock_does_not_read_them(h, ch):
    call = {"channel_id": ch, "prompt_name": "test/greeting", "variables": {"name": "Ada", "topic": "bread"}}
    assert h.one(LLM, {**call, "images": ["/work/a/sheet_001.jpg"]})["ok"] is True
    for images in (["/etc/hosts.png"], ["/work/../etc/a.png"], ["/work/a.txt"], ["/work/a.jpg"] * 21, "/work/a.jpg"):
        assert_error(h.one(LLM, {**call, "images": images}), "invalid_input", retryable=False)


def test_llm_missing_fixture_or_prompt_fails_cleanly(h, ch):
    out = h.one(LLM, {"channel_id": ch, "prompt_name": "test/greeting", "mock_variant": "no_such_variant",
                      "variables": {"name": "Ada", "topic": "bread"}})
    assert out["ok"] is False and out["error"]["code"] == "mock_fixture_missing", out
    out = h.one(LLM, {"channel_id": ch, "prompt_name": "test/no_such_prompt"})
    assert out["ok"] is False, out


def test_llm_budget_refusal_sends_no_request(h):
    with priced_channel(h) as c:
        out = h.one(LLM, {"channel_id": c, "prompt_name": "test/greeting", "limit_usd": 0.0001,
                          "variables": {"name": "Ada", "topic": "bread"}})
        assert_error(out, "budget_exceeded_run", retryable=False)
        assert h.val(f"SELECT count(*) FROM cost_entries WHERE channel_id = {c} AND status <> 'released'") == 0


def test_llm_priced_success_records_the_actual_cost(h):
    with priced_channel(h) as c:
        out = h.one(LLM, {"channel_id": c, "prompt_name": "test/greeting", "variables": {"name": "Ada", "topic": "bread"}})
        assert out["ok"] is True, out
        # 40 input tokens at 5 USD/MTok + 12 output tokens at 25 USD/MTok = 0.0005 USD (4 decimals).
        assert out["cost"]["actual_usd"] == pytest.approx(0.0005, abs=1e-4)
        assert out["cost"]["estimated_usd"] >= out["cost"]["actual_usd"]
        assert h.val(f"SELECT count(*) FROM cost_entries WHERE channel_id = {c} AND status = 'settled'") == 1


def test_llm_reserves_1600_input_tokens_for_each_image(h):
    with priced_channel(h) as c:
        call = {"channel_id": c, "prompt_name": "test/greeting", "variables": {"name": "Ada", "topic": "bread"}}
        plain, pictured = h.one(LLM, call), h.one(LLM, {**call, "images": ["/work/a/1.jpg", "/work/a/2.jpg"]})
        # 2 x 1,600 tokens at 5 USD/MTok
        assert pictured["cost"]["estimated_usd"] - plain["cost"]["estimated_usd"] == pytest.approx(0.016, abs=2e-4)


def test_llm_without_pricing_is_refused(h):
    with priced_channel(h, model=f"mock-unpriced-{uuid.uuid4().hex[:6]}", priced=False) as c:
        out = h.one(LLM, {"channel_id": c, "prompt_name": "test/greeting", "variables": {"name": "Ada", "topic": "bread"}})
        assert_error(out, "pricing_missing", retryable=False)


RESEARCH_VARS = {"title": "Why bread browns", "summary": "s", "format_label": "Short", "language": "en",
                 "prior_research": "- none"}


# ---- cap-web-research --------------------------------------------------------------------------
def test_web_research_returns_notes_and_numbered_sources(h, ch):
    out = h.one(WEB, {"channel_id": ch, "prompt_name": "research/notes",
                      "variables": RESEARCH_VARS})
    assert out["ok"] is True, out
    res = out["result"]
    assert res["notes"] and res["search_count"] == 3 and res["warnings"] == []
    assert [s["id"] for s in res["sources"]] == ["s1", "s2", "s3"]
    assert {s["domain"] for s in res["sources"]} == {"example.edu", "foodsafety.example.gov", "encyclopedia.example.org"}
    assert all(s["url"].startswith("https://") for s in res["sources"])
    assert entries(h, out["cost"]["cost_entry_ids"])[0]["capability"] == "web_research"


def test_web_research_with_extraction(h, ch):
    out = h.one(WEB, {"channel_id": ch, "prompt_name": "research/notes", "extract_prompt": "research/extract_sources",
                      "variables": RESEARCH_VARS})
    assert out["ok"] is True, out
    extracted = out["result"]["extracted"]
    assert extracted and extracted.get("summary") and extracted.get("key_facts"), extracted
    caps = [e["capability"] for e in entries(h, out["cost"]["cost_entry_ids"])]
    assert caps == ["web_research", "llm"], caps


def test_web_research_one_domain_variant(h, ch):
    out = h.one(WEB, {"channel_id": ch, "prompt_name": "research/notes", "mock_variant": "one_domain",
                      "variables": RESEARCH_VARS})
    assert out["ok"] is True, out
    assert {s["domain"] for s in out["result"]["sources"]} == {"example.edu"}


def test_web_research_keeps_only_the_reused_pages_it_cites(h, ch):
    """FR-112: known sources are offered as k1.. and kept (reused) only when the extraction cites them."""
    known = [{"url": "https://archive.example.net/earlier-page", "title": "Earlier page"},
             {"url": "https://other.example.com/not-cited", "title": "Not cited"}]
    out = h.one(WEB, {"channel_id": ch, "prompt_name": "research/notes", "extract_prompt": "research/extract_sources",
                      "extract_mock_variant": "reuse", "known_sources": known, "max_searches": 2,
                      "variables": {**RESEARCH_VARS, "prior_research": "- Earlier fact (https://archive.example.net/earlier-page)"}})
    assert out["ok"] is True, out
    sources = out["result"]["sources"]
    assert [s["id"] for s in sources] == ["s1", "s2", "s3", "k1"], sources
    assert sources[-1] == {"id": "k1", "url": known[0]["url"], "title": "Earlier page", "page_age": None,
                           "domain": "archive.example.net", "reused": True}
    assert not any(s.get("reused") for s in sources[:3])


def test_web_research_validates_known_sources(h, ch):
    out = h.one(WEB, {"channel_id": ch, "prompt_name": "research/notes", "variables": RESEARCH_VARS,
                      "known_sources": [{"url": "ftp://example.org/x"}]})
    assert_error(out, "invalid_input", retryable=False)


def test_web_research_validates_domains(h, ch):
    out = h.one(WEB, {"channel_id": ch, "prompt_name": "research/notes", "allowed_domains": ["a.org"],
                      "blocked_domains": ["b.org"]})
    assert_error(out, "invalid_input", retryable=False)


def test_web_research_budget_refusal(h):
    with priced_channel(h) as c:
        out = h.one(WEB, {"channel_id": c, "prompt_name": "research/notes", "limit_usd": 0.0001,
                          "variables": RESEARCH_VARS})
        assert_error(out, "budget_exceeded_run", retryable=False)


# ---- int-youtube-research ----------------------------------------------------------------------
QUOTA_DAY = "(now() AT TIME ZONE 'America/Los_Angeles')::date"


@contextlib.contextmanager
def quota_used(h, units: int, bucket: str = "youtube_default"):
    old = h.val(f"SELECT units_used FROM quota_usage WHERE provider = 'youtube' AND bucket = '{bucket}' "
                f"AND usage_date = {QUOTA_DAY}")
    h.exec(f"""INSERT INTO quota_usage (provider, bucket, usage_date, units_used) VALUES ('youtube', '{bucket}', {QUOTA_DAY}, {units})
               ON CONFLICT (provider, bucket, usage_date) DO UPDATE SET units_used = EXCLUDED.units_used;""")
    try:
        yield
    finally:
        if old is None:
            h.exec(f"DELETE FROM quota_usage WHERE provider = 'youtube' AND bucket = '{bucket}' AND usage_date = {QUOTA_DAY};")
        else:
            h.exec(f"UPDATE quota_usage SET units_used = {old} WHERE provider = 'youtube' AND bucket = '{bucket}' "
                   f"AND usage_date = {QUOTA_DAY};")


def research_usage(h) -> int:
    """Today's units in the two buckets a research call charges (search.list and the statistics)."""
    return h.val(f"SELECT coalesce(sum(units_used), 0) FROM quota_usage WHERE provider = 'youtube' "
                 f"AND bucket IN ('youtube_search', 'youtube_default') AND usage_date = {QUOTA_DAY}")


def test_youtube_research_returns_items_with_statistics(h):
    # search.list (1 unit, youtube_search) + videos.list and channels.list (1 unit each, youtube_default)
    with quota_used(h, 0), quota_used(h, 0, "youtube_search"):
        out = h.one(YT, {"query": "maillard reaction", "max_results": 5})
        assert out["ok"] is True, out
        res = out["result"]
        assert res["partial"] is False and res["quota_units"] == 3
        assert res["items"] and all(isinstance(i["view_count"], int) for i in res["items"])
        assert research_usage(h) == 3


def test_youtube_research_without_quota_for_statistics_is_partial(h):
    # the search fits its own bucket, the statistics do not fit youtube_default
    with quota_used(h, 0, "youtube_search"), quota_used(h, youtube_limit(h) - 1):
        out = h.one(YT, {"query": "maillard reaction"})
        assert out["ok"] is True, out
        res = out["result"]
        assert res["partial"] is True and res["partial_reason"] == "quota_exhausted" and res["quota_units"] == 1
        assert res["items"] and all(i["view_count"] is None for i in res["items"])


def test_youtube_research_without_quota_is_refused(h):
    with quota_used(h, youtube_limit(h, "youtube_search"), "youtube_search"):  # no search.list calls left
        out = h.one(YT, {"query": "maillard reaction"})
        assert_error(out, "quota_exhausted")


def test_youtube_research_without_results_charges_only_the_search(h):
    with quota_used(h, 0, "youtube_search"):
        out = h.one(YT, {"query": "nothing matches", "mock_variant": "empty"})
        assert out["ok"] is True, out
        assert out["result"] == {"items": [], "partial": False, "partial_reason": None, "quota_units": 1}


@pytest.mark.parametrize("payload", [
    {"query": ""}, {"query": "x", "max_results": 26}, {"query": "x", "published_after": "yesterday"},
    {"query": "x", "region_code": "usa"},
])
def test_youtube_research_validates_its_input(h, payload):
    assert_error(h.one(YT, payload), "invalid_input", retryable=False)


def test_llm_over_the_daily_cap_is_refused_before_any_request(h):
    """A price high enough that one request's estimate exceeds the daily cap: budget_exceeded_day, and no
    entry stays reserved or settled (the request is never sent)."""
    model = f"mock-expensive-{uuid.uuid4().hex[:6]}"
    with priced_channel(h, model=model, priced=False) as c:
        h.exec(f"""INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
                   ('mock', '{model}', 'input_mtok', 5, '2026-01-01'), ('mock', '{model}', 'output_mtok', 999999, '2026-01-01');""")
        out = h.one(LLM, {"channel_id": c, "prompt_name": "test/greeting", "variables": {"name": "Ada", "topic": "bread"}})
        assert_error(out, "budget_exceeded_day", retryable=False)
        assert out["usage"] in ({}, None) or not out["usage"].get("output_tokens"), out
        assert h.val(f"SELECT count(*) FROM cost_entries WHERE channel_id = {c} AND status IN ('reserved', 'settled')") == 0


# ---- int-budget (T039) -------------------------------------------------------------------------
BUDGET = "IntBudget0000001"


def reserve(h, c: int, units: dict, model: str = "mock-priced", **extra) -> dict:
    return h.one(BUDGET, {"operation": "reserve", "channel_id": c, "capability": "llm", "provider": "mock",
                          "model": model, "units": units, **extra})


@pytest.fixture
def budget(h):
    with priced_channel(h) as c:
        yield c


def test_budget_reserve_settle_release(h, budget):
    r = reserve(h, budget, {"input_mtok": 0.01, "output_mtok": 0.002})
    assert r["ok"] is True and r["status"] == "reserved" and r["estimated_usd"] == pytest.approx(0.1), r
    assert set(r["remaining"]) >= {"day_remaining_usd"}
    s = h.one(BUDGET, {"operation": "settle", "entry_id": r["entry_id"], "units": {"input_mtok": 0.01, "output_mtok": 0.001},
                       "actual_usd": 0.075})
    assert s["ok"] is True and s["status"] == "settled" and s["actual_usd"] == pytest.approx(0.075), s
    r2 = reserve(h, budget, {"input_mtok": 0.01})
    rel = h.one(BUDGET, {"operation": "release", "entry_id": r2["entry_id"]})
    assert rel["ok"] is True and rel["status"] == "released", rel
    st = h.one(BUDGET, {"operation": "status", "channel_id": budget})
    assert st["ok"] is True and "day_remaining_usd" in st["remaining"], st


def test_budget_over_the_daily_cap(h, budget):
    out = reserve(h, budget, {"output_mtok": 100})  # 2,500 USD
    assert_error(out, "budget_exceeded_day", retryable=False)


def test_budget_over_the_video_cap(h, budget):
    v = h.video(budget)
    out = reserve(h, budget, {"output_mtok": 1}, video_id=v)  # 25 USD, more than a Short's cap
    assert_error(out, "budget_exceeded_video", retryable=False)


def test_budget_without_a_price(h, budget):
    assert_error(reserve(h, budget, {"input_mtok": 0.01}, model="mock-no-price"), "pricing_missing", retryable=False)


def test_budget_validates_the_operation(h, budget):
    assert_error(h.one(BUDGET, {"operation": "spend", "channel_id": budget}), "invalid_input", retryable=False)
