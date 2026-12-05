"""T049-T056: daily plan, production tick, per-video stage runner and the first two stages
(stage-topic-select, stage-research) in the test stack (mock providers; spec US2/US3, quickstart
Milestone 3 checkpoint).

The slot rules themselves (mix, rotation, on-demand slots, budget skips) are covered row by row in
tests/db/test_scheduling_functions.py; these tests run the n8n workflows end to end.

The test database is shared with other tests, so a test that plans or claims isolates itself: other
channels are paused (and their mock authorization made to fail, so the authorization check does not
activate them) and other runnable videos are parked; everything is restored afterwards. Plan dates are
unused dates in 2096; tick videos use dates in 2001 so they are due. The stage runner is limited to
the Milestone 3 stages (topic_select, research), so a video stops at script_write; the later stages
are covered by tests/e2e/test_production_m4.py.
"""

from __future__ import annotations

import contextlib
import json
import threading
import uuid

import pytest

from tests.e2e.conftest import assert_error

PLAN = "MainDailyPlan001"
TICK = "MainProdTick0001"
ADVANCE = "MainAdvanceVideo"
FOOD_PILLARS = [
    {"key": "cooking-chemistry", "name": "Cooking chemistry"},
    {"key": "kitchen-myths", "name": "Kitchen myths"},
    {"key": "ingredient-origins", "name": "Ingredient origins"},
]


@pytest.fixture(autouse=True)
def m3_stages_only(h):
    with h.stages(until="research"):
        yield


# ---- helpers ------------------------------------------------------------------------------------
def food_channel(h, *, status: str = "active", verified: bool = True) -> dict:
    """An active channel on its own approved niche with the topic fixture's pillars."""
    tag = uuid.uuid4().hex[:8]
    if not h.val("SELECT count(*) FROM niches WHERE scores ? 'demand'"):
        h.niche()  # scores to copy (a fresh test database has no niche yet)
    n = int(h.val(f"""
        INSERT INTO niches (name, status, approved_at, scores, overall_score, content_pillars, example_topics, discovery_run_key)
        SELECT 'Food {tag}', 'approved', now(), scores, overall_score, '{json.dumps(FOOD_PILLARS)}', example_topics, 'e2e'
          FROM niches WHERE scores ? 'demand' LIMIT 1 RETURNING id"""))
    ch = h.channel(niche_id=n)
    h.approve_link(n, ch["id"])
    h.exec(f"UPDATE channels SET status = 'active', drive_root_folder_id = 'e2e-root-{ch['slug']}', "
           f"last_auth_ok = {str(verified).lower()}, last_auth_check_at = now() WHERE id = {ch['id']};")
    if status != "active":
        h.exec(f"UPDATE channels SET status = '{status}' WHERE id = {ch['id']};")
    ch["niche_id"] = n
    return ch


def free_date(h) -> str:
    return h.val("""SELECT d::date::text FROM generate_series('2096-01-01'::date, '2096-12-31', '1 day') d
                     WHERE NOT EXISTS (SELECT 1 FROM daily_plans p WHERE p.plan_date = d::date)
                       AND NOT EXISTS (SELECT 1 FROM daily_plans p WHERE p.plan_date = d::date - 1)
                     ORDER BY random() LIMIT 1""")


@contextlib.contextmanager
def only_channels(h, keep: list[dict], failing: tuple[dict, ...] = ()):
    """Pause every other active channel and make every other channel's mock authorization fail; the
    `failing` channels stay active but fail their authorization check."""
    ids = ", ".join(str(c["id"]) for c in [*keep, *failing]) or "0"
    snap = h.q(f"""SELECT id, status::text, last_auth_ok, youtube_channel_id FROM channels
                    WHERE status <> 'system' AND id NOT IN ({ids})""")
    mapping = {r["youtube_channel_id"]: "UCisolatedbytheschedulingtest" for r in snap if r["youtube_channel_id"]}
    mapping.update({c["youtube_channel_id"]: "UCisolatedbytheschedulingtest" for c in failing})
    with h.setting("mock_youtube", {"authenticated_channel_ids": mapping}):
        h.exec(f"UPDATE channels SET status = 'paused' WHERE status = 'active' AND id NOT IN ({ids});")
        try:
            yield
        finally:
            for r in snap:
                ok = "NULL" if r["last_auth_ok"] is None else str(r["last_auth_ok"]).lower()
                h.exec(f"UPDATE channels SET status = '{r['status']}', last_auth_ok = {ok} WHERE id = {r['id']};")


@contextlib.contextmanager
def only_videos(h, keep: list[int]):
    """Park every other video a tick could claim; restore its next_attempt_at afterwards."""
    ids = ", ".join(map(str, keep)) or "0"
    parked = h.q(f"""SELECT id, next_attempt_at::text AS at FROM videos
                      WHERE status IN ('planned', 'producing', 'approved', 'publishing') AND id NOT IN ({ids})""")
    if parked:
        h.exec(f"UPDATE videos SET next_attempt_at = now() + interval '100 years' "
               f"WHERE id IN ({', '.join(str(p['id']) for p in parked)});")
    try:
        yield
    finally:
        for p in parked:
            at = "NULL" if p["at"] is None else f"'{p['at']}'"
            h.exec(f"UPDATE videos SET next_attempt_at = {at} WHERE id = {p['id']};")


def due_video(h, ch: dict, fmt: str = "short") -> int:
    """A planned video on a past date (due for the tick)."""
    h.exec("INSERT INTO daily_plans (plan_date, status, total_slots) VALUES ('2001-01-01', 'planned', 20) "
           "ON CONFLICT DO NOTHING;")
    slot = int(h.val(f"SELECT coalesce(max(slot_number), 0) + 1 FROM videos WHERE channel_id = {ch['id']} "
                     f"AND production_date = '2001-01-01'"))
    return int(h.val(f"""INSERT INTO videos (channel_id, production_date, slot_number, format)
                         VALUES ({ch['id']}, '2001-01-01', {slot}, '{fmt}') RETURNING id"""))


def advance(h, video: int) -> dict:
    owner = f"e2e-{uuid.uuid4().hex[:6]}"
    h.exec(f"UPDATE videos SET lease_owner = '{owner}', lease_expires_at = now() + interval '20 min' WHERE id = {video};")
    return h.one(ADVANCE, {"video_id": video, "owner": owner})


def runs(h, video: int) -> list[str]:
    return [f"{r['stage']}:{r['status']}" for r in
            h.q(f"SELECT stage::text, status::text FROM stage_runs WHERE video_id = {video} ORDER BY id")]


# ---- daily plan --------------------------------------------------------------------------------
def test_daily_plan_creates_three_slots_once(h):
    a, b = food_channel(h), food_channel(h)
    paused = food_channel(h, status="paused")
    failing = food_channel(h)
    day = free_date(h)
    with only_channels(h, [a, b, paused], failing=(failing,)):
        out = h.one(PLAN, {"date": day})
        again = h.one(PLAN, {"date": day})
        assert h.val(f"SELECT status::text FROM channels WHERE id = {failing['id']}") == "auth_failed"
    assert out["ok"] is True and out["status"] == "planned" and out["already_planned"] is False, out
    assert len(out["created"]) == 3
    rows = h.q(f"SELECT channel_id, format::text FROM videos WHERE production_date = '{day}' ORDER BY id")
    assert len(rows) == 3 and {r["channel_id"] for r in rows} == {a["id"], b["id"]}
    assert sorted(r["format"] for r in rows) == ["long", "short", "short"]
    assert again["ok"] is True and again["already_planned"] is True and again["created"] == []
    assert h.val(f"SELECT count(*) FROM videos WHERE production_date = '{day}'") == 3
    assert h.val(f"SELECT count(*) FROM events WHERE type = 'daily_plan_created' AND data ->> 'plan_date' = '{day}'") == 1
    # One calendar per channel with a slot, written to /work and stored in the channel's Drive folder.
    assert sorted(c["channel_id"] for c in out["calendars"]) == sorted([a["id"], b["id"]])
    assert all(c["ok"] for c in out["calendars"]), out["calendars"]
    cal = json.loads(h.read_work_file(f"/work/{a['slug']}/calendar/{day[:7]}.json"))
    assert cal["month"] == day[:7] and any(v["production_date"] == day for v in cal["videos"])


def test_daily_plan_without_eligible_channels_notifies(h):
    day = free_date(h)
    with only_channels(h, []):
        out = h.one(PLAN, {"date": day})
    assert out["ok"] is True and out["status"] == "no_eligible_channels" and out["created"] == [], out
    ev = h.q(f"SELECT id, notified_at IS NOT NULL AS notified FROM events WHERE type = 'no_eligible_channels' "
             f"AND data ->> 'plan_date' = '{day}'")
    assert len(ev) == 1 and ev[0]["notified"] is True, ev


def test_daily_plan_refused_on_timezone_mismatch(h):
    day = free_date(h)
    with h.setting("timezone", "Europe/Paris"):
        out = h.one(PLAN, {"date": day})
    assert_error(out, "timezone_mismatch", retryable=False)
    assert h.val(f"SELECT count(*) FROM daily_plans WHERE plan_date = '{day}'") == 0
    ev = h.q("SELECT message, notified_at IS NOT NULL AS notified FROM events WHERE type = 'daily_plan_refused' "
             "ORDER BY id DESC LIMIT 1")[0]
    assert "Europe/Paris" in ev["message"] and ev["notified"] is True


def test_daily_plan_refuses_a_bad_date(h):
    assert_error(h.one(PLAN, {"date": "next tuesday"}), "invalid_input", retryable=False)


# ---- stage runner ------------------------------------------------------------------------------
def test_video_advances_through_topic_selection_and_research(h):
    ch = food_channel(h)
    v = due_video(h, ch)
    out = advance(h, v)
    assert out["ok"] is True and out["stopped_because"] == "stage_not_available" and out["stage"] == "script_write", out
    assert runs(h, v) == ["topic_select:succeeded", "research:succeeded"]
    row = h.q(f"""SELECT v.status::text, v.lease_owner, v.sequence_no, v.work_dir, t.status::text AS topic_status, t.title
                    FROM videos v JOIN topics t ON t.id = v.topic_id WHERE v.id = {v}""")[0]
    assert row["status"] == "producing" and row["lease_owner"] is None and row["sequence_no"] == 1
    assert row["topic_status"] == "selected" and row["work_dir"].startswith(f"/work/{ch['slug']}/")
    research = h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {v} AND stage = 'research'")[0]["outputs"]
    assert research["independent_domains"] >= 2 and research["sources"], research
    stored = json.loads(h.read_work_file(f"{row['work_dir']}/research_sources.json"))
    assert stored["sources"] and h.val(f"SELECT count(*) FROM assets WHERE video_id = {v} "
                                       f"AND asset_type = 'research_sources'") == 1


def test_near_duplicate_topic_is_rejected_for_the_next_video(h):
    ch = food_channel(h)
    first, second = due_video(h, ch), due_video(h, ch)
    advance(h, first)
    advance(h, second)
    titles = h.q(f"""SELECT v.id, t.title FROM videos v JOIN topics t ON t.id = v.topic_id
                      WHERE v.id IN ({first}, {second}) ORDER BY v.id""")
    assert titles[0]["title"] != titles[1]["title"], titles
    discarded = h.q(f"""SELECT title, rejection_reason FROM topics WHERE channel_id = {ch['id']} AND status = 'discarded'""")
    assert any(r["title"] == titles[0]["title"] and r["rejection_reason"].startswith("duplicate of")
               and "similarity" in r["rejection_reason"] for r in discarded), discarded


def test_research_with_one_domain_is_retried_later(h):
    """Fewer than two independent domains: the research stage fails retryably (another search may find more)."""
    ch = food_channel(h)
    v = due_video(h, ch)
    with h.setting("mock_web_research", {"research/notes": "one_domain"}):
        out = advance(h, v)
    assert out["status"] == "producing" and out["stage"] == "research", out
    err = h.q(f"SELECT error_code, retryable FROM stage_runs WHERE video_id = {v} AND stage = 'research'")
    assert err == [{"error_code": "insufficient_sources", "retryable": True}]
    assert h.val(f"SELECT next_attempt_at > now() FROM videos WHERE id = {v}") is True
    assert h.val(f"SELECT count(*) FROM events WHERE video_id = {v} AND type = 'stage_retry_scheduled'") == 1


def test_a_crashing_stage_workflow_is_a_retryable_failure(h):
    ch = food_channel(h)
    v = due_video(h, ch)
    stages = h.val("SELECT value FROM settings WHERE key = 'stage_workflows'")
    with h.setting("stage_workflows", {**stages, "topic_select": "NoSuchWorkflow1"}):
        out = advance(h, v)
    assert out["status"] == "producing" and out["stage"] == "topic_select", out
    run = h.q(f"SELECT status::text, error_code, retryable FROM stage_runs WHERE video_id = {v}")
    assert run == [{"status": "failed", "error_code": "stage_crashed", "retryable": True}]
    assert h.val(f"SELECT next_attempt_at > now() AND lease_owner IS NULL FROM videos WHERE id = {v}") is True


def test_advance_needs_the_lease(h):
    ch = food_channel(h)
    v = due_video(h, ch)
    out = h.one(ADVANCE, {"video_id": v, "owner": "not-the-owner"})
    assert out["stopped_because"] == "lease_lost" and runs(h, v) == [], out
    assert_error(h.one(ADVANCE, {"video_id": v}), "invalid_input", retryable=False)


# ---- tick --------------------------------------------------------------------------------------
def test_tick_claims_due_videos_and_runs_them(h):
    ch = food_channel(h)
    v = due_video(h, ch)
    with only_channels(h, [ch]), only_videos(h, [v]):
        out = h.one(TICK, {"skip_plan": True, "wait": True})
    assert out["ok"] is True and out["plan"] is None, out
    assert out["claimed"] == [v] and out["skipped"] == []
    assert [r["stopped_because"] for r in out["runs"]] == ["stage_not_available"]
    assert runs(h, v) == ["topic_select:succeeded", "research:succeeded"]
    assert h.val(f"SELECT lease_owner FROM videos WHERE id = {v}") is None


def test_tick_ignores_planned_videos_of_paused_channels(h):
    ch = food_channel(h)
    v = due_video(h, ch)
    h.exec(f"UPDATE channels SET status = 'paused' WHERE id = {ch['id']};")
    with only_channels(h, [ch]), only_videos(h, [v]):
        out = h.one(TICK, {"skip_plan": True, "wait": True})
    assert out["claimed"] == [] and runs(h, v) == [], out


def test_concurrent_claims_never_share_a_video(h):
    ch = food_channel(h)
    vids = [due_video(h, ch) for _ in range(4)]
    results: dict[str, list[int]] = {}

    def claim(owner: str) -> None:
        out = h.db.run(f"SELECT claim_videos('{owner}');")
        results[owner] = json.loads(out.splitlines()[-1])["claimed"]

    with only_channels(h, [ch]), only_videos(h, vids), h.setting("max_parallel_videos", 4):
        threads = [threading.Thread(target=claim, args=(f"race-{i}",)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        h.exec(f"UPDATE videos SET lease_owner = NULL, lease_expires_at = NULL WHERE id IN ({', '.join(map(str, vids))});")
    a, b = results["race-0"], results["race-1"]
    assert not set(a) & set(b), results
    assert set(a) | set(b) == set(vids)


@pytest.mark.parametrize("payload", [{"video_id": "1", "owner": "x"}, {"owner": "x"}])
def test_advance_validates_its_input(h, payload):
    assert_error(h.one(ADVANCE, payload), "invalid_input", retryable=False)
