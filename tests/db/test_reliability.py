"""Migration 20261205000015 (Milestone 7): retry and abandon, fallback providers, budget resume, disk stop,
notification de-duplication, housekeeping and configuration changes (T094, T095, T098-T100, data-model.md)."""

from __future__ import annotations

import json

# The fixture Short, leased and in production at :'stage', with one open run :run (attempt :att).
OPEN_RUN = """
UPDATE videos SET status = 'producing', current_stage = 'images', lease_owner = 'o',
       lease_expires_at = now() + interval '10 min' WHERE id = :vid;
SELECT (stage_begin(:vid, 'o', 'x') ->> 'run_id')::bigint AS run \\gset
"""
NEXT_RUN = """
UPDATE videos SET next_attempt_at = NULL, lease_owner = 'o', lease_expires_at = now() + interval '10 min' WHERE id = :vid;
SELECT stage_begin(:vid, 'o', 'x') AS b \\gset
SELECT ((:'b'::jsonb) ->> 'run_id')::bigint AS run \\gset
"""
STAGES = """INSERT INTO settings (key, value) VALUES ('stage_workflows', '{"images": "StageImages00001"}')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;"""
FAIL = """SELECT stage_finish(:run, 'o', '{"outcome": "failed", "error": {"retryable": true, "code": "provider_error", "message": "m"}}') AS f \\gset
"""
BLOCK = """SELECT stage_finish(:run, 'o', '{"outcome": "budget_blocked", "error": {"code": "budget_exceeded_video", "message": "cap"}}') AS f \\gset
"""
FALLBACK = """
INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active)
VALUES ('image', 'default', :ch, 'mock', 'dear', '{}', true) RETURNING id AS main \\gset
INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active, fallback_for)
VALUES ('image', 'default', :ch, 'mock', 'cheap', '{}', false, :main);
"""


def one(db, body: str, query: str):
    rows = db.tx_json(body, query)
    assert len(rows) == 1, rows
    return rows[0]


def recover(action: str) -> str:
    return f"SELECT operator_recover(jsonb_build_object('action', '{action}', 'video_id', :vid)) AS r \\gset\n"


def test_retry_gives_the_failed_stage_fresh_attempts(db):
    body = STAGES + OPEN_RUN + FAIL + NEXT_RUN + FAIL + NEXT_RUN + FAIL + recover("retry_video") + NEXT_RUN + FAIL
    out = one(db, body, """SELECT (:'r'::jsonb) ->> 'status' AS retried, (:'f'::jsonb) ->> 'video_status' AS after,
        (SELECT max(attempt) FROM stage_runs WHERE video_id = :vid) AS attempts""")
    assert out == {"retried": "producing", "after": "producing", "attempts": 4}


def test_only_stopped_videos_can_be_retried_or_abandoned(db):
    out = one(db, recover("retry_video"), "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS code")
    assert out == {"code": "invalid_video_transition"}
    body = "UPDATE videos SET status = 'producing' WHERE id = :vid; UPDATE videos SET status = 'failed' WHERE id = :vid;\n" + recover("abandon_video")
    assert one(db, body, "SELECT status::text AS s FROM videos WHERE id = :vid") == {"s": "abandoned"}


def test_failed_upload_is_retried_only_with_the_approved_files(db):
    body = """UPDATE videos SET status = 'producing' WHERE id = :vid;
    UPDATE videos SET status = 'failed', current_stage = 'upload' WHERE id = :vid;\n""" + recover("retry_video")
    assert one(db, body, "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS code") == {"code": "approval_invalid"}


def test_budget_block_tries_the_fallback_once_then_blocks(db):
    first = one(db, STAGES + FALLBACK + OPEN_RUN + BLOCK, """SELECT (:'f'::jsonb) ->> 'video_status' AS status,
        (:'f'::jsonb) -> 'continue' AS cont,
        provider_config_for('image', jsonb_build_object('channel_id', :ch, 'video_id', :vid)) ->> 'model' AS model""")
    assert first == {"status": "producing", "cont": True, "model": "cheap"}
    second = one(db, STAGES + FALLBACK + OPEN_RUN + BLOCK + NEXT_RUN + BLOCK,
                 "SELECT (:'f'::jsonb) ->> 'video_status' AS status, (:'f'::jsonb) -> 'notify' AS notify")
    assert second == {"status": "budget_blocked", "notify": True}


def test_blocked_videos_resume_on_a_new_budget_day_only_when_enabled(db):
    body = STAGES + """INSERT INTO settings (key, value) VALUES ('timezone', '"UTC"') ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
    """ + OPEN_RUN + BLOCK + "UPDATE stage_runs SET finished_at = now() - interval '1 day' WHERE id = :run;\n"
    off = one(db, body + "SELECT resume_budget_blocked_videos();", "SELECT status::text AS s FROM videos WHERE id = :vid")
    assert off == {"s": "budget_blocked"}
    on = one(db, body + """UPDATE settings SET value = 'true' WHERE key = 'resume_budget_blocked';
    SELECT resume_budget_blocked_videos();""", "SELECT status::text AS s FROM videos WHERE id = :vid")
    assert on == {"s": "producing"}


def test_nothing_is_claimed_while_the_disk_is_nearly_full(db):
    body = "UPDATE settings SET value = 'true' WHERE key = 'disk_space_low';"
    assert one(db, body, "SELECT production_claim('t') ->> 'paused' AS p") == {"p": "disk_space_low"}


def test_failure_notices_are_deduplicated(db):
    sent = """SELECT log_event('info', 'notification_sent', :ch, :vid, NULL, 's', '{"kind": "video_failed"}');
    SELECT log_event('info', 'notification_sent', :ch, :vid, NULL, 'b', '{"kind": "video_budget_blocked"}');
    UPDATE events SET occurred_at = now() - interval '3 hours' WHERE video_id = :vid AND data ->> 'kind' = 'video_budget_blocked';"""
    gate = lambda kind, extra="": f"notification_gate(jsonb_build_object('kind', '{kind}', 'video_id', :vid{extra}))"
    out = one(db, sent, f"""SELECT {gate('video_failed')} AS again, {gate('video_budget_blocked')} AS budget,
        {gate('video_failed', ", 'resend', true")} AS resend, {gate('published')} AS other, {gate('video_quality_failed')} AS kind""")
    assert out == {"again": "duplicate_within_hour", "budget": "already_notified", "resend": None, "other": None, "kind": None}


def test_housekeeping_frees_leases_and_watches_the_disk(db):
    body = """UPDATE videos SET lease_owner = 'dead', lease_expires_at = now() - interval '1 min' WHERE id = :vid;
    SELECT housekeeping(1000) AS a \\gset
    SELECT housekeeping(1000) AS b \\gset
    SELECT housekeeping(999999999999) AS c \\gset"""
    out = one(db, body, """SELECT (SELECT lease_owner FROM videos WHERE id = :vid) AS lease, (:'a'::jsonb) -> 'disk_alert' AS first,
        (:'b'::jsonb) -> 'disk_alert' AS second, (:'c'::jsonb) -> 'disk_low' AS recovered,
        (SELECT string_agg(type, ',' ORDER BY id) FROM events WHERE type LIKE 'disk_space%') AS events""")
    assert out == {"lease": None, "first": True, "second": False, "recovered": False,
                   "events": "disk_space_low,disk_space_recovered"}


def test_housekeeping_lists_reminders_resends_and_old_work_folders(db):
    body = """INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
    VALUES (:ch, 'a', 'Bread', 's', 'bread', 'selected') RETURNING id AS t \\gset
    UPDATE videos SET topic_id = :t, sequence_no = 1, status = 'producing' WHERE id = :vid;
    UPDATE videos SET status = 'ready_for_review' WHERE id = :vid;
    SELECT log_event('info', 'video_ready_for_review', :ch, :vid, NULL, 'ready', '{}');
    UPDATE events SET occurred_at = now() - interval '2 days' WHERE video_id = :vid;
    SELECT log_event('error', 'notification_undelivered', :ch, NULL, NULL, 'x', '{"kind": "cost_warning", "payload": {"subject": "x", "body_text": "y", "kind": "cost_warning"}}') AS u \\gset
    UPDATE videos SET status = 'skipped' WHERE id = :vid2;
    SELECT housekeeping(NULL) AS h \\gset"""
    out = one(db, body, """SELECT EXISTS (SELECT 1 FROM jsonb_array_elements((:'h'::jsonb) -> 'reminders') x WHERE (x ->> 'video_id')::bigint = :vid) AS reminded,
        EXISTS (SELECT 1 FROM jsonb_array_elements((:'h'::jsonb) -> 'reminders') x WHERE x ->> 'body_text' LIKE '%/review/videos/' || :vid) AS link,
        EXISTS (SELECT 1 FROM jsonb_array_elements((:'h'::jsonb) -> 'resend') x WHERE (x ->> 'event_id')::bigint = :u AND (x ->> 'resend')::boolean) AS resend""")
    assert out == {"reminded": True, "link": True, "resend": True}


def settings(kind: str, changes: dict) -> str:
    return f"SELECT apply_settings(jsonb_build_object('kind', '{kind}', 'changes', '{json.dumps(changes)}'::jsonb)) AS r \\gset\n"


ANSWER = "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS refused, jsonb_array_length(coalesce(nullif((:'r'::jsonb) -> 'warnings', 'null'), '[]')) AS warnings"


def test_an_invalid_cap_is_refused_and_nothing_changes(db):
    out = one(db, settings("settings", {"daily_total": 2, "cap_per_video_usd": {"short": 0, "long": 10}}), ANSWER + ", setting('daily_total') AS total")
    assert out == {"refused": "settings_invalid", "warnings": 0, "total": 3}
    assert one(db, settings("settings", {"daily_cap_usd": 0}), ANSWER)["refused"] == "settings_invalid"


def test_the_cost_caps_have_no_maximum(db):
    body = (settings("settings", {"daily_cap_usd": 250}) + settings("settings", {"niche_discovery_cap_usd": 75})
            + settings("settings", {"cap_per_video_usd": {"short": 40, "long": 90}}))
    out = one(db, body, ANSWER + """, cap_usd('daily_cap_usd') AS day, cap_usd('niche_discovery_cap_usd') AS niche,
        cap_usd('cap_per_video_usd', 'short') AS short""")
    assert out == {"refused": None, "warnings": 0, "day": 250, "niche": 75, "short": 40}


def test_a_cap_left_empty_is_100(db):
    body = (settings("settings", {"daily_cap_usd": None}) + settings("settings", {"niche_discovery_cap_usd": None})
            + settings("settings", {"cap_per_video_usd": {"long": 7}}))
    out = one(db, body, ANSWER + """, cap_usd('daily_cap_usd') AS day, cap_usd('niche_discovery_cap_usd') AS niche,
        cap_usd('cap_per_video_usd', 'short') AS short, cap_usd('cap_per_video_usd', 'long') AS long,
        (budget_status(:ch, NULL) ->> 'daily_cap_usd')::numeric AS reported""")
    assert out == {"refused": None, "warnings": 0, "day": 100, "niche": 100, "short": 100, "long": 7, "reported": 100}
    assert one(db, settings("settings", {"cap_per_video_usd": None}), ANSWER + ", cap_usd('cap_per_video_usd', 'long') AS long")["long"] == 100


def test_the_default_daily_cap_still_limits_channel_budgets(db):
    body = settings("settings", {"daily_cap_usd": 250}) + "UPDATE channels SET budget_usd = 150 WHERE id = :ch;\n" + settings("settings", {"daily_cap_usd": None})
    out = one(db, body, ANSWER + ", cap_usd('daily_cap_usd') AS day")
    assert out == {"refused": "settings_invalid", "warnings": 0, "day": 250}


def test_a_cap_change_is_logged(db):
    body = "SELECT coalesce(max(id), 0) AS before FROM events \\gset\n" + settings("settings", {"cap_per_video_usd": {"short": 1, "long": 2}})
    out = one(db, body, ANSWER + ", (SELECT count(*) FROM events WHERE id > :before AND type = 'settings_changed' AND data ->> 'source' = 'web') AS events")
    assert out == {"refused": None, "warnings": 0, "events": 1}


def test_unknown_settings_and_secrets_are_refused(db):
    assert one(db, settings("settings", {"integration_modes": {}}), ANSWER)["refused"] == "settings_invalid"
    secret = {"capability": "image", "route": "x", "provider": "fal", "model": "m", "params": {"api_key": "k"}, "is_active": False}
    assert one(db, settings("provider_config", secret), ANSWER)["refused"] == "invalid_input"
    limit = dict(secret, params={"max_tokens": 5})
    assert one(db, settings("provider_config", limit), ANSWER)["refused"] is None


def test_turning_a_provider_on_turns_the_active_one_off(db):
    """One save switches images from one provider to another (fal.ai, ElevenLabs, Nano Banana Pro on either)."""
    body = """UPDATE provider_configs SET is_active = false WHERE capability = 'image' AND channel_id IS NULL;
    UPDATE provider_configs SET is_active = true WHERE capability = 'image' AND channel_id IS NULL AND provider = 'fal' AND model = 'set-at-setup';
    SELECT id AS el FROM provider_configs WHERE capability = 'image' AND provider = 'elevenlabs' AND model = 'gemini-3-pro-image' AND channel_id IS NULL \\gset
    SELECT apply_settings(jsonb_build_object('kind', 'provider_config', 'changes', jsonb_build_object('id', :el, 'capability', 'image',
      'route', 'default', 'channel_id', NULL, 'provider', 'elevenlabs', 'model', 'gemini-3-pro-image', 'params', '{}'::jsonb,
      'is_active', true, 'fallback_for', NULL))) AS r \\gset
    """
    out = one(db, body, ANSWER + """, (SELECT string_agg(provider || '/' || model, ',') FROM provider_configs
        WHERE capability = 'image' AND channel_id IS NULL AND is_active) AS active""")
    assert out == {"refused": None, "warnings": 1, "active": "elevenlabs/gemini-3-pro-image"}
    # A channel override is a separate slot: turning it on leaves the default alone.
    override = body + """SELECT apply_settings(jsonb_build_object('kind', 'provider_config', 'changes', jsonb_build_object('capability', 'image',
      'route', 'default', 'channel_id', :ch, 'provider', 'fal', 'model', 'fal-ai/nano-banana-pro', 'params', '{}'::jsonb,
      'is_active', true, 'fallback_for', NULL))) AS r \\gset
    """
    out = one(db, override, ANSWER + """, (SELECT count(*) FROM provider_configs WHERE capability = 'image' AND is_active AND (channel_id IS NULL OR channel_id = :ch)) AS active""")
    assert out == {"refused": None, "warnings": 0, "active": 2}


def test_allocations_cannot_exceed_the_daily_cap(db):
    body = "SELECT apply_settings(jsonb_build_object('kind', 'channel_allocation', 'changes', jsonb_build_object('channel_id', :ch, 'budget_usd', 500, 'budget_period', 'day'))) AS r \\gset\n"
    assert one(db, body, ANSWER)["refused"] == "settings_invalid"
    year = "SELECT apply_settings(jsonb_build_object('kind', 'channel_allocation', 'changes', jsonb_build_object('channel_id', :ch, 'budget_usd', 20000, 'budget_period', 'year'))) AS r \\gset\n"
    assert one(db, year, ANSWER)["refused"] == "settings_invalid"
    week = "SELECT apply_settings(jsonb_build_object('kind', 'channel_allocation', 'changes', jsonb_build_object('channel_id', :ch, 'budget_usd', 5, 'budget_period', 'week'))) AS r \\gset\n"
    assert one(db, week, ANSWER)["refused"] == "settings_invalid"


def test_a_new_price_is_used_by_the_next_reservation(db):
    price = {"provider": "mock", "model": "priced", "unit": "image", "usd_per_unit": 0.25, "effective_from": "2001-01-01"}
    body = """INSERT INTO settings (key, value) VALUES ('timezone', '"UTC"') ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
    """ + settings("provider_pricing", price)
    out = one(db, body, "SELECT budget_price('mock', 'priced', '{\"image\": 2}', current_date) AS usd")
    assert float(out["usd"]) == 0.5
    assert one(db, body + settings("provider_pricing", price), ANSWER)["refused"] == "settings_invalid"


def test_a_cap_changed_during_the_day_applies_to_later_steps_only(db):
    reserve = """SELECT budget_call(jsonb_build_object('operation', 'reserve', 'channel_id', :ch, 'capability', 'image',
        'provider', 'mock', 'model', 'capped', 'units', jsonb_build_object('image', 1))) ->> 'entry_id' AS %s \\gset
    """
    body = """INSERT INTO settings (key, value) VALUES ('timezone', '"UTC"') ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
    INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES ('mock', 'capped', 'image', 2, '2001-01-01');
    """ + reserve % "first" + settings("settings", {"daily_cap_usd": 1})
    out = one(db, body, """SELECT (SELECT status::text FROM cost_entries WHERE id = :first) AS kept,
        (SELECT estimated_usd::float FROM cost_entries WHERE id = :first) AS usd""")
    assert out == {"kept": "reserved", "usd": 2.0}
    db.expect_error(body + """SELECT budget_reserve(:ch, NULL, NULL, 'image', 'mock', 'capped', '{"image": 1}');""",
                    "budget_exceeded_day")


def test_daily_summary_lists_undelivered_notifications(db):
    body = """INSERT INTO settings (key, value) VALUES ('timezone', '"UTC"') ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
    SELECT log_event('error', 'notification_undelivered', :ch, :vid, NULL, 'Video failed', '{"kind": "video_failed"}') AS u \\gset"""
    out = one(db, body, """SELECT EXISTS (SELECT 1 FROM jsonb_array_elements(daily_summary(current_date) -> 'undelivered_notifications') x
        WHERE (x ->> 'event_id')::bigint = :u AND x ->> 'kind' = 'video_failed') AS listed""")
    assert out == {"listed": True}


def test_a_channel_voice_is_set_and_removed_and_other_voice_settings_stay(db):
    start = """UPDATE channels SET voice = '{"settings": {"stability": 0.5}}' WHERE id = :ch;\n"""
    save = lambda v: f"SELECT apply_settings(jsonb_build_object('kind', 'channel_voice', 'changes', jsonb_build_object('channel_id', :ch, 'voice_id', {v}))) AS r \\gset\n"
    voice = ", (SELECT voice FROM channels WHERE id = :ch) AS voice"
    out = one(db, start + save("'21m00Tcm4TlvDq8ikWAM'"), ANSWER + voice)
    assert out == {"refused": None, "warnings": 0, "voice": {"settings": {"stability": 0.5}, "voice_id": "21m00Tcm4TlvDq8ikWAM"}}
    out = one(db, start + save("'abc123'") + save("NULL"), ANSWER + voice)
    assert out["voice"] == {"settings": {"stability": 0.5}}
    # An API key pasted by mistake is refused and nothing is stored.
    out = one(db, start + save("'sk_0123456789'"), ANSWER + voice)
    assert out["refused"] == "settings_invalid" and "voice_id" not in out["voice"]
