"""Story approval (spec FR-1722-FR-1727): production stops after the storyboard until the Operator approves."""

import json

from tests.db.test_reliability import one
from tests.db.test_scheduling_functions import ISOLATE

STORY = ["topic_select", "research", "script_write", "script_check", "storyboard"]


def act(action: str, **fields) -> str:
    body = json.dumps({"action": action, **fields})
    extra = "" if action == "create_stories" else " || jsonb_build_object('video_id', :v)"
    return f"SELECT story_action('{body}'::jsonb{extra}) AS r \\gset\n"


# One story written up to its storyboard.
WRITE = ISOLATE + """
UPDATE channels SET allowed_formats = '{short,long}' WHERE id = :ch;
UPDATE settings SET value = (SELECT jsonb_object_agg(s, 'wf') FROM unnest(enum_range(NULL::stage_name)) s) WHERE key = 'stage_workflows';
SELECT story_action(jsonb_build_object('action', 'create_stories', 'channel_id', :ch, 'short', 1, 'long', 0)) AS made \\gset
SELECT ((:'made'::jsonb) -> 'video_ids' ->> 0)::bigint AS v \\gset
UPDATE videos SET lease_owner = 'o', lease_expires_at = now() + interval '10 min' WHERE id = :v;
""" + """SELECT stage_finish(((stage_begin(:v, 'o', 'x')) ->> 'run_id')::bigint, 'o', '{"outcome": "succeeded"}') AS f \\gset
""" * len(STORY)

STATE = "SELECT status::text AS status, current_stage::text AS stage, story_approved_at IS NOT NULL AS approved FROM videos WHERE id = :v"


def test_production_stops_after_the_storyboard(db):
    out = one(db, WRITE + "SELECT stage_begin(:v, 'o', 'y') AS b \\gset\n",
              "SELECT status::text AS status, current_stage::text AS stage, (:'f'::jsonb) -> 'continue' AS cont, "
              "(:'b'::jsonb) ->> 'reason' AS reason FROM videos WHERE id = :v")
    assert out == {"status": "story_review", "stage": "images", "cont": False, "reason": "not_runnable"}


def test_approving_lets_production_continue(db):
    assert one(db, WRITE + act("approve_story"), STATE) == {"status": "producing", "stage": "images", "approved": True}


def test_rejecting_ends_the_story(db):
    out = one(db, WRITE + act("reject_story", reason="Not accurate"), STATE.replace(" FROM", ", skip_reason FROM"))
    assert out == {"status": "abandoned", "stage": "images", "approved": False, "skip_reason": "Story rejected: Not accurate"}


def test_changes_go_back_to_the_script_writer_with_the_notes(db):
    body = WRITE + act("request_story_changes", notes="Shorter opening") + "SELECT stage_begin(:v, 'o', 'y') AS b \\gset\n"
    out = one(db, body, "SELECT status::text AS status, (:'b'::jsonb) ->> 'stage' AS stage, "
                        "(:'b'::jsonb) -> 'input' -> 'feedback' -> 'issues' -> 0 ->> 'detail' AS notes FROM videos WHERE id = :v")
    assert out == {"status": "producing", "stage": "script_write", "notes": "Shorter opening"}


def test_only_a_waiting_story_can_be_decided_and_changes_need_notes(db):
    refused = "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS code"
    assert one(db, WRITE + act("approve_story") + act("approve_story"), refused) == {"code": "not_waiting"}
    assert one(db, WRITE + act("request_story_changes", notes=" "), refused) == {"code": "invalid_input"}


def test_the_number_of_stories_is_limited_and_the_channel_must_be_ready(db):
    refused = "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS code, (SELECT count(*) FROM videos WHERE channel_id = :ch AND production_date = budget_today()) AS videos"
    ready = ISOLATE + "UPDATE channels SET allowed_formats = '{short}' WHERE id = :ch;\n"
    make = lambda **f: f"SELECT story_action(jsonb_build_object('action', 'create_stories', 'channel_id', :ch, 'short', {f.get('short', 0)}, 'long', {f.get('long', 0)})) AS r \\gset\n"
    assert one(db, ready + make(short=3), refused) == {"code": None, "videos": 3}
    assert one(db, ready + make(short=11), refused) == {"code": "invalid_input", "videos": 0}
    assert one(db, ready + make(long=1), refused) == {"code": "channel_not_eligible", "videos": 0}
    assert one(db, ready + "UPDATE channels SET status = 'paused' WHERE id = :ch;\n" + make(short=1), refused) == {"code": "channel_not_eligible", "videos": 0}


def test_the_daily_plan_is_off_by_default(db):
    assert one(db, "", "SELECT setting('daily_plan_enabled') AS value") == {"value": False}


def test_retrying_a_failed_script_check_rewrites_the_script_with_the_findings(db):
    ok = """SELECT stage_finish(((stage_begin(:v, 'o', 'x')) ->> 'run_id')::bigint, 'o', '{"outcome": "succeeded"}') AS f \\gset\n"""
    failed = """SELECT stage_finish(((stage_begin(:v, 'o', 'x')) ->> 'run_id')::bigint, 'o', '{"outcome": "failed",
      "outputs": {"issues": [{"kind": "structure", "detail": "Reorder it"}]},
      "error": {"retryable": false, "code": "script_check_failed", "message": "m"}}') AS f \\gset\n"""
    body = (WRITE.split("SELECT stage_finish")[0] + ok * 3 + failed
            + "SELECT operator_recover(jsonb_build_object('action', 'retry_video', 'video_id', :v));\n"
            + "UPDATE videos SET lease_owner = 'o', lease_expires_at = now() + interval '10 min' WHERE id = :v;\n"
            + "SELECT stage_begin(:v, 'o', 'y') AS b \\gset\n")
    out = one(db, body, "SELECT status::text AS status, (:'b'::jsonb) ->> 'stage' AS stage, "
                        "(:'b'::jsonb) -> 'input' -> 'feedback' -> 'issues' -> 0 ->> 'detail' AS note FROM videos WHERE id = :v")
    assert out == {"status": "producing", "stage": "script_write", "note": "Reorder it"}
