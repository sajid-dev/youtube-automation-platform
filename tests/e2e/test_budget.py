"""T096: budgets end to end - a cap that cannot be met blocks the video before any paid step (quickstart V3),
a pre-approved fallback is tried first, blocked videos resume on a new day when enabled, and parallel
reservations never overspend (US4, AC-1401)."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor

from tests.e2e.test_production_m5 import produce
from tests.e2e.test_scheduling import advance, due_video, food_channel, runs


def priced_voice(h, ch: dict, usd: float = 0.5) -> int:
    model = f"mock-voice-{uuid.uuid4().hex[:6]}"
    h.exec(f"""INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
               VALUES ('mock_alt', '{model}', 'tts_1k_chars', {usd}, '2026-01-01');""")
    return int(h.val(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
                         VALUES ('tts', 'default', {ch['id']}, 'mock_alt', '{model}', '{{}}', true) RETURNING id"""))


def blocked_video(h, ch: dict) -> int:
    v = due_video(h, ch, "short")
    with h.stages(until="video_clips"):
        produce(h, v)
    with h.setting("cap_per_video_usd", {"short": 0.01, "long": 0.01}):
        advance(h, v)
    return v


def entries(h, v: int) -> int:
    return h.val(f"SELECT count(*) FROM cost_entries WHERE video_id = {v}")


def test_paid_step_is_refused_before_anything_is_spent(h):
    ch = food_channel(h)
    priced_voice(h, ch)
    v = blocked_video(h, ch)
    assert h.val(f"SELECT status::text FROM videos WHERE id = {v}") == "budget_blocked", runs(h, v)
    assert h.val(f"SELECT failure_reason FROM videos WHERE id = {v}").startswith("voiceover: budget_exceeded_video")
    assert float(h.val(f"SELECT spent_usd FROM videos WHERE id = {v}")) == 0
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {v} AND type = 'video_budget_blocked'") == 1
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {v} AND type = 'notification_sent' AND data ->> 'kind' = 'video_budget_blocked'") == 1
    before = entries(h, v)
    advance(h, v)
    assert entries(h, v) == before


def test_fallback_provider_is_used_instead_of_blocking(h):
    ch = food_channel(h)
    main = priced_voice(h, ch)
    h.exec(f"""INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active, fallback_for)
               VALUES ('tts', 'default', {ch['id']}, 'mock', 'mock', '{{}}', false, {main});""")
    v = blocked_video(h, ch)
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {v} AND type = 'budget_fallback'") == 1
    assert h.val(f"SELECT count(*) FROM stage_runs WHERE video_id = {v} AND stage = 'voiceover' AND status = 'succeeded'") == 1, runs(h, v)


def test_blocked_video_resumes_on_the_next_budget_day(h):
    ch = food_channel(h)
    priced_voice(h, ch)
    v = blocked_video(h, ch)
    h.exec(f"UPDATE stage_runs SET finished_at = now() - interval '1 day' WHERE video_id = {v} AND status = 'budget_blocked';")
    with h.setting("resume_budget_blocked", True):
        assert v in h.val("SELECT resume_budget_blocked_videos()")
    assert h.val(f"SELECT status::text FROM videos WHERE id = {v}") == "producing"
    with h.stages(until="voiceover"):
        advance(h, v)
    assert h.val(f"SELECT count(*) FROM stage_runs WHERE video_id = {v} AND stage = 'voiceover' AND status = 'succeeded'") == 1


def test_parallel_reservations_never_overspend(h):
    ch = food_channel(h)
    priced_voice(h, ch)
    model = h.val(f"SELECT model FROM provider_configs WHERE channel_id = {ch['id']} AND capability = 'tts'")
    h.exec(f"UPDATE channels SET daily_budget_usd = 1 WHERE id = {ch['id']};")
    request = json.dumps({"operation": "reserve", "channel_id": ch["id"], "capability": "tts", "provider": "mock_alt",
                          "model": model, "units": {"tts_1k_chars": 1.2}})  # 0.60 USD each
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: h.one("IntBudget0000001", json.loads(request)), range(4)))
    assert sum(r["ok"] is True for r in results) == 1, results
    assert all(r["error"]["code"] == "budget_exceeded_channel" for r in results if not r["ok"])
