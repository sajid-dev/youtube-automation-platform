"""T049/T052/T053/T054/T055: plan_day, produce_now, claim_videos, stage_begin, stage_finish and
quota_charge (db/migrations/20261203000011_scheduling.sql; data-model.md "Scheduling functions").

Everything runs inside the rolled-back fixture transaction (tests/db/conftest.py). Other channels and
videos in the test database are neutralised inside the same transaction (ISOLATE) so the functions only
see the rows a test creates; dates are in 2098 so nothing collides with other tests' rows.
"""

from __future__ import annotations

# Only the channels and videos a test creates take part: every other active channel loses its verified
# authorization and every other video is parked (rolled back with the test).
ISOLATE = """
UPDATE channels SET last_auth_ok = false WHERE status = 'active';
UPDATE videos SET next_attempt_at = now() + interval '50 years', lease_owner = NULL, lease_expires_at = NULL;
UPDATE niches SET status = 'approved', approved_at = now() WHERE id = :niche;
INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)
VALUES ('niche', :niche, :glob, 'approve', 'op', now());
INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)
VALUES ('channel_link', :niche, :ch, 'approve', 'op', now());
UPDATE channels SET status = 'active', last_auth_ok = true WHERE id = :ch;
"""

# A second active, verified channel (a channel has one niche and a niche one channel).
SECOND = """
INSERT INTO niches (name, status, approved_at, scores, overall_score, content_pillars, example_topics, discovery_run_key)
SELECT 'Fixture Niche 2', 'approved', now(), scores, overall_score, content_pillars, example_topics, discovery_run_key
  FROM niches WHERE id = :niche RETURNING id AS niche2 \\gset
INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)
VALUES ('niche', :niche2, :glob, 'approve', 'op', now());
INSERT INTO channels (slug, display_name, niche_id, youtube_channel_id, adapter_workflow_id)
VALUES ('fixture-ch2', 'Fixture Channel 2', :niche2, 'UCfixture000000000000002', 'FixtureAdapter01')
RETURNING id AS ch2 \\gset
INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)
VALUES ('channel_link', :niche2, :ch2, 'approve', 'op', now());
UPDATE channels SET status = 'active', last_auth_ok = true WHERE id = :ch2;
"""


def one(db, body: str, query: str):
    rows = db.tx_json(body, query)
    assert len(rows) == 1, rows
    return rows[0]


# ---- plan_day ----------------------------------------------------------------------------------
def test_plan_day_creates_exactly_three_slots_across_channels(db):
    out = one(db, ISOLATE + SECOND + "SELECT plan_day('2098-01-10') AS p \\gset",
              """SELECT (:'p'::jsonb) ->> 'status' AS status,
                        (SELECT count(*) FROM videos WHERE production_date = '2098-01-10') AS videos,
                        (SELECT count(*) FILTER (WHERE format = 'short') FROM videos WHERE production_date = '2098-01-10') AS shorts,
                        (SELECT count(DISTINCT channel_id) FROM videos WHERE production_date = '2098-01-10') AS channels,
                        (SELECT bool_and(channel_id IN (:ch, :ch2)) FROM videos WHERE production_date = '2098-01-10') AS ours,
                        (SELECT status FROM daily_plans WHERE plan_date = '2098-01-10') AS plan_status""")
    assert out == {"status": "planned", "videos": 3, "shorts": 2, "channels": 2, "ours": True,
                   "plan_status": "planned"}


def test_plan_day_twice_adds_nothing(db):
    out = one(db, ISOLATE + SECOND + "SELECT plan_day('2098-01-11');\nSELECT plan_day('2098-01-11') AS p \\gset",
              """SELECT (:'p'::jsonb) -> 'already_planned' AS again, jsonb_array_length((:'p'::jsonb) -> 'created') AS created,
                        (SELECT count(*) FROM videos WHERE production_date = '2098-01-11') AS videos,
                        (SELECT count(*) FROM events WHERE type = 'daily_plan_created'
                            AND data ->> 'plan_date' = '2098-01-11') AS events""")
    assert out == {"again": True, "created": 0, "videos": 3, "events": 1}


def test_plan_day_without_eligible_channels_notifies(db):
    out = one(db, ISOLATE + "UPDATE channels SET last_auth_ok = false WHERE id = :ch;"
                            "SELECT plan_day('2098-01-12') AS p \\gset",
              """SELECT (:'p'::jsonb) ->> 'status' AS status, (:'p'::jsonb) -> 'notify' AS notify,
                        (SELECT count(*) FROM videos WHERE production_date = '2098-01-12') AS videos,
                        (SELECT status FROM daily_plans WHERE plan_date = '2098-01-12') AS plan_status,
                        (SELECT count(*) FROM events WHERE type = 'no_eligible_channels'
                            AND data ->> 'plan_date' = '2098-01-12') AS events""")
    assert out == {"status": "no_eligible_channels", "notify": True, "videos": 0,
                   "plan_status": "no_eligible_channels", "events": 1}


def test_paused_and_unverified_channels_get_no_slot(db):
    out = one(db, ISOLATE + SECOND + "UPDATE channels SET status = 'paused' WHERE id = :ch2;"
                                     "SELECT plan_day('2098-01-13') AS p \\gset",
              """SELECT array_agg(DISTINCT channel_id) = ARRAY[:ch]::bigint[] AS only_first,
                        count(*) AS videos FROM videos WHERE production_date = '2098-01-13'""")
    assert out == {"only_first": True, "videos": 3}


def test_long_form_rotates_to_the_channel_that_waited_longest(db):
    # :ch made a long-form video yesterday, :ch2 a week ago: :ch2 gets today's long-form slot.
    body = ISOLATE + SECOND + """
    INSERT INTO daily_plans (plan_date, status, total_slots) VALUES ('2098-01-19', 'planned', 3), ('2098-01-13', 'planned', 3),
      ('2098-01-12', 'planned', 3) ON CONFLICT DO NOTHING;
    INSERT INTO videos (channel_id, production_date, slot_number, format) VALUES (:ch, '2098-01-19', 1, 'long');
    INSERT INTO videos (channel_id, production_date, slot_number, format) VALUES (:ch2, '2098-01-13', 1, 'long');
    SELECT plan_day('2098-01-20');"""
    out = one(db, body, "SELECT channel_id = :ch2 AS second FROM videos WHERE production_date = '2098-01-20' AND format = 'long'")
    assert out == {"second": True}
    body = body.replace("'2098-01-19', 1, 'long'", "'2098-01-12', 1, 'long'")
    out = one(db, body, "SELECT channel_id = :ch AS first FROM videos WHERE production_date = '2098-01-20' AND format = 'long'")
    assert out == {"first": True}


def test_channel_without_long_form_gets_only_shorts(db):
    out = one(db, ISOLATE + "UPDATE channels SET allowed_formats = '{short}' WHERE id = :ch;"
                            "SELECT plan_day('2098-01-14') AS p \\gset",
              """SELECT (:'p'::jsonb) -> 'unfilled' AS unfilled,
                        (SELECT count(*) FROM videos WHERE production_date = '2098-01-14') AS videos,
                        (SELECT notes FROM daily_plans WHERE plan_date = '2098-01-14') IS NOT NULL AS noted""")
    assert out == {"unfilled": ["long"], "videos": 2, "noted": True}


# ---- produce_now -------------------------------------------------------------------------------
def test_produce_now_before_the_plan_takes_a_slot(db):
    body = ISOLATE + SECOND + """
    SELECT produce_now(:ch, 'short', '2098-01-15') AS a \\gset
    SELECT status AS open_status FROM daily_plans WHERE plan_date = '2098-01-15' \\gset
    SELECT plan_day('2098-01-15') AS p \\gset
    SELECT produce_now(:ch, 'short', '2098-01-15') AS again \\gset"""
    out = one(db, body, """SELECT (:'a'::jsonb) -> 'ok' AS ok, (:'a'::jsonb) -> 'http_status' AS http, :'open_status' AS open_status,
                                  (:'again'::jsonb) ->> 'code' AS again,
                                  (SELECT count(*) FROM videos WHERE production_date = '2098-01-15') AS videos,
                                  (SELECT count(*) FILTER (WHERE format = 'short') FROM videos WHERE production_date = '2098-01-15') AS shorts,
                                  jsonb_array_length((:'p'::jsonb) -> 'created') AS planned""")
    assert out == {"ok": True, "http": 202, "open_status": "open", "again": "slot_unavailable", "videos": 3, "shorts": 2,
                   "planned": 2}


def test_produce_now_refusals(db):
    body = ISOLATE + """
    INSERT INTO channels (slug, display_name, niche_id, youtube_channel_id, adapter_workflow_id)
    VALUES ('fixture-onb', 'Onboarding', NULL, 'UCfixture000000000000003', 'FixtureAdapter01') RETURNING id AS onb \\gset
    SELECT produce_now(999999999, 'short', '2098-01-16') AS unknown \\gset
    SELECT produce_now(:glob, 'short', '2098-01-16') AS sys \\gset
    SELECT produce_now(:onb, 'short', '2098-01-16') AS onboarding \\gset
    SELECT produce_now(:ch, 'short', '2098-01-16') AS s1 \\gset
    SELECT produce_now(:ch, 'short', '2098-01-16') AS s2 \\gset
    SELECT produce_now(:ch, 'short', '2098-01-16') AS s3 \\gset
    UPDATE channels SET allowed_formats = '{short}' WHERE id = :ch;
    SELECT produce_now(:ch, 'long', '2098-01-16') AS nolong \\gset"""
    out = one(db, body, """SELECT (:'unknown'::jsonb) ->> 'code' AS unknown, (:'sys'::jsonb) ->> 'code' AS sys,
                                  (:'onboarding'::jsonb) ->> 'code' AS onboarding, (:'onboarding'::jsonb) -> 'http_status' AS onb_http,
                                  (:'s1'::jsonb) -> 'ok' AS s1, (:'s2'::jsonb) -> 'ok' AS s2,
                                  (:'s3'::jsonb) ->> 'code' AS s3, (:'s3'::jsonb) -> 'http_status' AS s3_http,
                                  (:'nolong'::jsonb) ->> 'code' AS nolong,
                                  (SELECT count(*) FROM videos WHERE production_date = '2098-01-16') AS videos""")
    assert out == {"unknown": "invalid_input", "sys": "invalid_input", "onboarding": "channel_not_eligible",
                   "onb_http": 422, "s1": True, "s2": True, "s3": "slot_unavailable", "s3_http": 409,
                   "nolong": "channel_not_eligible", "videos": 2}


def test_produce_now_refused_once_the_daily_total_is_reached(db):
    body = ISOLATE + """
    UPDATE settings SET value = '{"short": 5, "long": 1}' WHERE key = 'daily_mix';
    SELECT plan_day('2098-01-17');
    SELECT produce_now(:ch, 'short', '2098-01-17') AS a \\gset"""
    out = one(db, body, "SELECT (:'a'::jsonb) ->> 'code' AS code, (:'a'::jsonb) ->> 'message' LIKE '%daily total%' AS why")
    assert out == {"code": "slot_unavailable", "why": True}


# ---- claim_videos ------------------------------------------------------------------------------
CLAIMABLE = ISOLATE + """
UPDATE settings SET value = '2' WHERE key = 'max_parallel_videos';
INSERT INTO daily_plans (plan_date, status, total_slots) VALUES ('2020-01-01', 'planned', 3) ON CONFLICT DO NOTHING;
INSERT INTO videos (channel_id, production_date, slot_number, format) VALUES (:ch, '2020-01-01', 1, 'short') RETURNING id AS a \\gset
INSERT INTO videos (channel_id, production_date, slot_number, format) VALUES (:ch, '2020-01-01', 2, 'short') RETURNING id AS b \\gset
INSERT INTO videos (channel_id, production_date, slot_number, format) VALUES (:ch, '2020-01-01', 3, 'long') RETURNING id AS c \\gset
"""


def test_claims_stop_at_max_parallel_and_leases_block_a_second_tick(db):
    body = CLAIMABLE + """
    SELECT claim_videos('tick-1') AS t1 \\gset
    SELECT claim_videos('tick-2') AS t2 \\gset"""
    out = one(db, body, """SELECT (:'t1'::jsonb) -> 'claimed' AS t1, (:'t2'::jsonb) -> 'claimed' AS t2,
                                  (SELECT array_agg(lease_owner ORDER BY id) FROM videos WHERE id IN (:a, :b)) AS owners,
                                  (SELECT lease_owner FROM videos WHERE id = :c) AS third""")
    ids = out["t1"]
    assert len(ids) == 2 and out["t2"] == [] and out["owners"] == ["tick-1", "tick-1"] and out["third"] is None, out


def test_claim_skips_a_video_the_budget_cannot_cover(db):
    body = CLAIMABLE + """
    UPDATE settings SET value = '{"short": 4, "long": 500}' WHERE key = 'estimated_cost_usd';
    UPDATE videos SET next_attempt_at = now() + interval '1 day' WHERE id IN (:a, :b);
    SELECT claim_videos('tick-1') AS t \\gset"""
    out = one(db, body, """SELECT (:'t'::jsonb) -> 'claimed' AS claimed, (:'t'::jsonb) -> 'skipped' = jsonb_build_array(:c) AS skipped_c,
                                  (SELECT status FROM videos WHERE id = :c) AS status,
                                  (SELECT skip_reason LIKE 'budget:%' FROM videos WHERE id = :c) AS reason""")
    assert out == {"claimed": [], "skipped_c": True, "status": "skipped", "reason": True}


def test_claim_ignores_planned_videos_of_paused_channels(db):
    body = CLAIMABLE + "UPDATE channels SET status = 'paused' WHERE id = :ch; SELECT claim_videos('tick-1') AS t \\gset"
    out = one(db, body, "SELECT (:'t'::jsonb) -> 'claimed' AS claimed")
    assert out == {"claimed": []}


# ---- stage_begin / stage_finish ----------------------------------------------------------------
LEASED = CLAIMABLE + """
UPDATE videos SET next_attempt_at = now() + interval '1 day' WHERE id IN (:b, :c);
UPDATE videos SET lease_owner = 'o', lease_expires_at = now() + interval '10 min' WHERE id = :a;
UPDATE settings SET value = '{"topic_select": "StageTopicSelect", "research": "StageResearch001"}' WHERE key = 'stage_workflows';
SELECT stage_begin(:a, 'o', 'x1') AS b \\gset
SELECT ((:'b'::jsonb) ->> 'run_id')::bigint AS run \\gset
"""


def test_stage_begin_opens_the_first_stage(db):
    out = one(db, LEASED, """SELECT (:'b'::jsonb) ->> 'workflow_id' AS wf, (:'b'::jsonb) ->> 'stage' AS stage,
                                    (:'b'::jsonb) -> 'input' ->> 'work_dir' LIKE '/work/fixture-ch/%' AS work_dir,
                                    (SELECT status FROM videos WHERE id = :a) AS video,
                                    (SELECT status || '/' || attempt FROM stage_runs WHERE id = :run) AS run""")
    assert out == {"wf": "StageTopicSelect", "stage": "topic_select", "work_dir": True, "video": "producing",
                   "run": "pending/1"}


def test_stage_begin_refuses_without_the_lease(db):
    out = one(db, LEASED + "SELECT stage_begin(:a, 'someone-else', 'x2') AS other \\gset",
              "SELECT (:'other'::jsonb) ->> 'reason' AS reason")
    assert out == {"reason": "lease_lost"}


def test_success_moves_to_the_next_stage(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "succeeded", "outputs": {"topic_id": 1}}') AS f \\gset"""
    out = one(db, body, """SELECT (:'f'::jsonb) -> 'continue' AS cont, (SELECT current_stage FROM videos WHERE id = :a) AS stage,
                                  (SELECT status FROM stage_runs WHERE id = :run) AS run""")
    assert out == {"cont": True, "stage": "research", "run": "succeeded"}


def test_stage_without_a_workflow_waits_an_hour(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "succeeded"}');
    SELECT stage_finish(((stage_begin(:a, 'o', 'x2')) ->> 'run_id')::bigint, 'o', '{"outcome": "succeeded"}');
    SELECT stage_begin(:a, 'o', 'x3') AS s \\gset"""
    out = one(db, body, """SELECT (:'s'::jsonb) ->> 'reason' AS reason, (:'s'::jsonb) ->> 'stage' AS stage,
                                  (SELECT next_attempt_at > now() + interval '50 min' FROM videos WHERE id = :a) AS later""")
    assert out == {"reason": "stage_not_available", "stage": "script_write", "later": True}


def test_retryable_failure_schedules_a_retry_then_fails_after_max_attempts(db):
    fail = """SELECT stage_finish(:run, 'o', '{"outcome": "failed", "error": {"retryable": true, "code": "provider_error", "message": "m"}}') AS f \\gset\n"""
    again = """UPDATE videos SET next_attempt_at = NULL WHERE id = :a;
    SELECT stage_begin(:a, 'o', 'x') AS b \\gset
    SELECT ((:'b'::jsonb) ->> 'run_id')::bigint AS run \\gset
    """
    body = LEASED + fail + "SELECT (:'f'::jsonb) AS f1 \\gset\n" + again + fail + again + fail
    out = one(db, body, """SELECT (:'f1'::jsonb) ->> 'video_status' AS first, (:'f'::jsonb) ->> 'video_status' AS last,
                                  (:'f'::jsonb) -> 'notify' AS notify,
                                  (SELECT count(*) FROM stage_runs WHERE video_id = :a AND stage = 'topic_select') AS runs,
                                  (SELECT count(*) FROM events WHERE video_id = :a AND type = 'stage_retry_scheduled') AS retries""")
    assert out == {"first": "producing", "last": "failed", "notify": True, "runs": 3, "retries": 2}


def test_non_retryable_failure_fails_the_video(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "failed", "error": {"retryable": false, "code": "insufficient_sources", "message": "one domain"}}') AS f \\gset"""
    out = one(db, body, """SELECT (:'f'::jsonb) -> 'notify' AS notify, (SELECT status FROM videos WHERE id = :a) AS status,
                                  (SELECT failure_reason LIKE 'topic_select: insufficient_sources%' FROM videos WHERE id = :a) AS reason""")
    assert out == {"notify": True, "status": "failed", "reason": True}


def test_invalid_outcome_is_a_failure(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "done"}') AS f \\gset"""
    out = one(db, body, "SELECT (SELECT error_code FROM stage_runs WHERE id = :run) AS code")
    assert out == {"code": "invalid_output"}


def test_skipped_outcome_skips_the_video(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "skipped", "skip_reason": "no new topic"}') AS f \\gset"""
    out = one(db, body, "SELECT status, skip_reason FROM videos WHERE id = :a")
    assert out == {"status": "skipped", "skip_reason": "no new topic"}


def test_waiting_stage_resumes_the_same_run_after_poll_after(db):
    body = LEASED + """
    SELECT stage_finish(:run, 'o', '{"outcome": "waiting", "external_job_id": "job-1", "poll_after_seconds": 30}') AS f \\gset
    SELECT stage_begin(:a, 'o', 'x2') AS early \\gset
    UPDATE stage_runs SET poll_after = now() - interval '1 s' WHERE id = :run;
    SELECT stage_begin(:a, 'o', 'x3') AS later \\gset"""
    out = one(db, body, """SELECT (:'f'::jsonb) -> 'continue' AS cont, (:'early'::jsonb) ->> 'reason' AS early,
                                  ((:'later'::jsonb) ->> 'run_id')::bigint = :run AS same_run,
                                  (:'later'::jsonb) -> 'input' ->> 'external_job_id' AS job,
                                  (SELECT count(*) FROM stage_runs WHERE video_id = :a) AS runs""")
    assert out == {"cont": False, "early": "waiting", "same_run": True, "job": "job-1", "runs": 1}


def test_waiting_without_a_job_id_is_invalid(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "waiting"}');"""
    assert one(db, body, "SELECT error_code FROM stage_runs WHERE id = :run") == {"error_code": "invalid_output"}


def test_send_back_returns_to_an_earlier_stage_with_feedback(db):
    body = LEASED + """
    SELECT stage_finish(:run, 'o', '{"outcome": "succeeded"}');
    SELECT stage_begin(:a, 'o', 'x2') AS r \\gset
    SELECT stage_finish(((:'r'::jsonb) ->> 'run_id')::bigint, 'o',
                        '{"outcome": "send_back", "send_back_to": "topic_select", "feedback": {"note": "too broad"}}') AS f \\gset
    SELECT stage_begin(:a, 'o', 'x3') AS again \\gset"""
    out = one(db, body, """SELECT (:'f'::jsonb) -> 'continue' AS cont, (:'again'::jsonb) ->> 'stage' AS stage,
                                  (:'again'::jsonb) -> 'input' -> 'attempt' AS attempt,
                                  (:'again'::jsonb) -> 'input' -> 'feedback' AS feedback""")
    assert out == {"cont": True, "stage": "topic_select", "attempt": 2, "feedback": {"note": "too broad"}}


def test_send_back_rounds_do_not_use_up_attempts_but_still_end(db):
    """max_attempts 3: five rounds of "do it again" are cut off by script_rewrite_limit 4, not by the third run."""
    one_round = """SELECT stage_finish(:run, 'o', '{"outcome": "succeeded"}');
    SELECT stage_begin(:a, 'o', 'x') AS b \\gset
    SELECT stage_finish(((:'b'::jsonb) ->> 'run_id')::bigint, 'o', '{"outcome": "send_back", "send_back_to": "topic_select"}');
    SELECT stage_begin(:a, 'o', 'x') AS b \\gset
    SELECT coalesce(((:'b'::jsonb) ->> 'run_id')::bigint, 0) AS run \\gset
    """
    runs = "(SELECT count(*) FROM stage_runs WHERE video_id = :a AND stage = 'topic_select') AS runs"
    state = "(SELECT status FROM videos WHERE id = :a) AS status, " + runs
    limit = "UPDATE settings SET value = '4' WHERE key = 'script_rewrite_limit';\n"
    assert one(db, LEASED + limit + one_round * 4, "SELECT " + state) == {"status": "producing", "runs": 5}
    # Past the limit the runs count against max_attempts again: two more rounds, then the video fails.
    assert one(db, LEASED + limit + one_round * 7, "SELECT " + state) == {"status": "failed", "runs": 7}


def test_send_back_to_a_later_stage_is_invalid(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "send_back", "send_back_to": "research"}');"""
    assert one(db, body, "SELECT error_code FROM stage_runs WHERE id = :run") == {"error_code": "invalid_output"}


def test_budget_blocked_outcome_blocks_the_video(db):
    body = LEASED + """SELECT stage_finish(:run, 'o', '{"outcome": "budget_blocked", "error": {"retryable": false, "code": "budget_exceeded_day", "message": "m"}}') AS f \\gset"""
    out = one(db, body, "SELECT (:'f'::jsonb) -> 'notify' AS notify, status FROM videos WHERE id = :a")
    assert out == {"notify": True, "status": "budget_blocked"}


def test_an_interrupted_run_is_failed_and_redone(db):
    body = LEASED + """
    UPDATE stage_runs SET status = 'running' WHERE id = :run;
    SELECT stage_begin(:a, 'o', 'x2') AS again \\gset"""
    out = one(db, body, """SELECT (SELECT status || '/' || error_code FROM stage_runs WHERE id = :run) AS old,
                                  (:'again'::jsonb) -> 'input' -> 'attempt' AS attempt""")
    assert out == {"old": "failed/interrupted", "attempt": 2}


def test_release_frees_only_the_owners_lease(db):
    body = LEASED + "SELECT video_release(:a, 'x') AS wrong \\gset\nSELECT video_release(:a, 'o') AS right \\gset"
    out = one(db, body, "SELECT :'wrong' AS wrong, :'right' AS right, (SELECT lease_owner FROM videos WHERE id = :a) AS owner")
    assert out == {"wrong": "f", "right": "t", "owner": None}


# ---- quota_charge ------------------------------------------------------------------------------
QUOTA = """
INSERT INTO provider_quotas (provider, bucket, method, unit_cost, daily_limit, reset_timezone, confirmed) VALUES
  ('testq', 'b1', 'search', 100, 250, 'UTC', false),
  ('testq', 'b1', 'list', 1, 250, 'UTC', false),
  ('testq', 'b2', 'other', 1, 250, 'UTC', false);
"""


def test_quota_charge_is_all_or_nothing(db):
    body = QUOTA + """
    SELECT quota_charge('testq', ARRAY['search']) AS a \\gset
    SELECT quota_charge('testq', ARRAY['search', 'list']) AS b \\gset
    SELECT quota_charge('testq', ARRAY['search']) AS c \\gset"""
    out = one(db, body, """SELECT (:'a'::jsonb) -> 'units_used' AS a, (:'b'::jsonb) -> 'units_used' AS b,
                                  (:'c'::jsonb) -> 'ok' AS c_ok, (:'c'::jsonb) ->> 'code' AS c_code,
                                  (:'c'::jsonb) -> 'units_used' AS c_used, (:'c'::jsonb) -> 'daily_limit' AS lim""")
    # 201 used of 250: another 100 does not fit, so nothing is charged.
    assert out == {"a": 100, "b": 201, "c_ok": False, "c_code": "quota_exhausted", "c_used": 201, "lim": 250}


def test_quota_charge_counts_methods_together(db):
    body = QUOTA + """
    SELECT quota_charge('testq', ARRAY['search', 'list']) AS a \\gset
    SELECT quota_charge('testq', ARRAY['search', 'list']) AS b \\gset
    SELECT quota_charge('testq', ARRAY['search', 'list']) AS c \\gset"""
    out = one(db, body, """SELECT (:'a'::jsonb) -> 'units' AS units, (:'b'::jsonb) -> 'units_used' AS used,
                                  (:'c'::jsonb) -> 'ok' AS c_ok, (:'c'::jsonb) -> 'units_used' AS still""")
    assert out == {"units": 101, "used": 202, "c_ok": False, "still": 202}


def test_quota_charge_rejects_unknown_or_mixed_methods(db):
    db.expect_error(QUOTA + "SELECT quota_charge('testq', ARRAY['nope']);", "invalid_input")
    db.expect_error(QUOTA + "SELECT quota_charge('testq', ARRAY['search', 'other']);", "invalid_input")
