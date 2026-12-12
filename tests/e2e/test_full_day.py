"""T106: one full day on mock providers across two channels - plan, three videos to ready_for_review, one
published now, one scheduled, one kept private; elapsed time recorded (SC-001) and every record
attributable to exactly one channel (AC-201)."""

from __future__ import annotations

import time

from tests.e2e.test_production_m5 import produce
from tests.e2e.test_publishing import decide
from tests.e2e.test_scheduling import PLAN, advance, food_channel, free_date, only_channels, runs


def test_full_day_from_plan_to_published(h, stack, record_property):
    a, b = food_channel(h), food_channel(h)
    day = free_date(h)
    started = time.monotonic()
    with only_channels(h, [a, b]):
        plan = h.one(PLAN, {"date": day})
    videos = h.q(f"SELECT id, format::text AS format, channel_id FROM videos WHERE production_date = '{day}' ORDER BY slot_number")
    assert len(videos) == 3 and sorted(v["format"] for v in videos) == ["long", "short", "short"], plan
    assert {v["channel_id"] for v in videos} == {a["id"], b["id"]}
    for v in videos:
        assert produce(h, v["id"])["status"] == "ready_for_review", runs(h, v["id"])
    seconds = round(time.monotonic() - started)
    record_property("seconds_to_third_review_ready_video", seconds)
    print(f"SC-001: {seconds} s from plan to the third review-ready video (mock providers)")
    assert seconds < 1800
    choices = [("approve_publish_now", {}, "public"), ("approve_publish_at", {"publish_at": "2099-01-01T09:00"}, "scheduled"),
               ("approve_keep_private", {}, "private")]
    for v, (decision, extra, expected) in zip(videos, choices):
        assert decide(stack, h, v["id"], decision, **extra)[0] == 200
        assert advance(h, v["id"])["status"] == "published", runs(h, v["id"])
        assert h.val(f"SELECT status::text FROM publications WHERE video_id = {v['id']}") == expected
    ids = ", ".join(str(v["id"]) for v in videos)
    for table in ("assets", "cost_entries", "events", "publications", "approvals"):
        assert h.val(f"""SELECT count(*) FROM {table} t JOIN videos v ON v.id = t.video_id
                          WHERE t.video_id IN ({ids}) AND t.channel_id <> v.channel_id""") == 0, table
