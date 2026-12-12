"""Migration 20261212000040 (spec 028): the compliance rounds, the gates on approval and upload, and the moves of
videos that existed before the check (specs/028-content-compliance/data-model.md)."""

from __future__ import annotations

import json

from tests.conftest import ROOT, compliance_pass_sql
from tests.db.test_publishing import HASH_M, HASH_V, decide, one

HASH_T = "9" * 64

# The fixture Short at the compliance stage with its reviewed files stored and three scenes.
VIDEO = f"""
INSERT INTO settings (key, value) VALUES ('operator_name', '"Db Reviewer"'), ('timezone', '"UTC"')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
UPDATE videos SET status = 'producing', current_stage = 'compliance' WHERE id = :vid;
INSERT INTO assets (video_id, channel_id, asset_type, relative_path, drive_file_id, sha256, bytes, stored_at)
VALUES (:vid, :ch, 'final_video', 'final_video.mp4', 'drv-video', '{HASH_V}', 10, now()),
       (:vid, :ch, 'metadata', 'metadata.json', 'drv-meta', '{HASH_M}', 10, now()),
       (:vid, :ch, 'thumbnail', 'thumbnail.png', 'drv-thumb', '{HASH_T}', 10, now());
INSERT INTO scenes (video_id, scene_no, narration, visual_type, visual_prompt, content_updated_at)
SELECT :vid, n, 'n' || n, 'image', 'prompt ' || n, '2000-01-01' FROM generate_series(1, 3) n;
"""

FRAME = {"category": "sexual", "target": "frame", "detail": "d", "fix": "f", "scene_no": 2, "replacement_prompt": "a calm kitchen"}
TITLE = {"category": "platform_policy", "target": "title", "detail": "d", "fix": "f"}


def check(findings: list, attempt: int = 1) -> str:
    """One run of the stage; the outcome is kept in :r."""
    return f"""INSERT INTO stage_runs (video_id, stage, attempt, status) VALUES (:vid, 'compliance', {attempt}, 'succeeded')
RETURNING id AS crun \\gset
SELECT compliance_record(jsonb_build_object('video_id', :vid, 'stage_run_id', :crun, 'findings', '{json.dumps(findings)}'::jsonb,
  'video_sha256', '{HASH_V}', 'metadata_sha256', '{HASH_M}', 'thumbnail_sha256s', jsonb_build_array('{HASH_T}'),
  'prompt_version', '1', 'model', 'mock')) AS r \\gset
"""


OUT = """SELECT (:'r'::jsonb) ->> 'outcome' AS outcome, (:'r'::jsonb) ->> 'send_back_to' AS back,
                (:'r'::jsonb) -> 'error' ->> 'code' AS code, ((:'r'::jsonb) -> 'outputs' ->> 'round')::int AS round"""


def test_a_clean_video_passes(db):
    out = one(db, VIDEO + check([]), OUT + ", compliance_ok(:vid) AS ok")
    assert out == {"outcome": "succeeded", "back": None, "code": None, "round": 1, "ok": True}


def test_a_finding_goes_back_to_the_earliest_stage_and_replaces_the_flagged_prompt(db):
    out = one(db, VIDEO + check([TITLE, FRAME]), OUT + """, compliance_ok(:vid) AS ok,
        (SELECT string_agg(visual_prompt, ',' ORDER BY scene_no) FROM scenes WHERE video_id = :vid) AS prompts,
        (SELECT string_agg(scene_no::text, ',') FROM scenes WHERE video_id = :vid AND content_updated_at > '2001-01-01') AS changed,
        compliance_feedback(:vid, 'metadata') IS NOT NULL AS metadata, compliance_feedback(:vid, 'thumbnail') AS thumbnail""")
    assert out == {"outcome": "send_back", "back": "images", "code": None, "round": 1, "ok": False,
                   "prompts": "prompt 1,a calm kitchen,prompt 3", "changed": "2", "metadata": True, "thumbnail": None}


def test_rounds_run_out_then_start_again(db):
    two = check([TITLE], 1) + check([TITLE], 2)
    assert one(db, VIDEO + two, OUT)["outcome"] == "send_back"
    out = one(db, VIDEO + two + check([TITLE], 3), OUT)
    assert out == {"outcome": "failed", "back": None, "code": "compliance_failed", "round": 3}
    assert one(db, VIDEO + two + check([TITLE], 3) + check([TITLE], 4), OUT)["round"] == 1  # after a Retry
    assert one(db, VIDEO + check([TITLE], 1) + check([], 2) + check([TITLE], 3), OUT)["round"] == 1  # after a pass


def test_each_changed_file_voids_the_pass(db):
    for asset in ("final_video", "metadata", "thumbnail"):
        body = VIDEO + check([]) + f"UPDATE assets SET sha256 = '{'7' * 64}' WHERE video_id = :vid AND asset_type = '{asset}';\n"
        assert one(db, body, "SELECT compliance_ok(:vid) AS ok") == {"ok": False}, asset


REVIEW = VIDEO + "UPDATE videos SET status = 'ready_for_review', current_stage = 'upload' WHERE id = :vid;\n"


def test_an_unchecked_video_cannot_be_approved_but_can_be_rejected(db):
    refused = "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS refused"
    assert one(db, REVIEW + decide("approve_keep_private"), refused) == {"refused": "compliance_missing"}
    assert one(db, REVIEW + decide("reject", extra=", 'reason', 'Not suitable'"), refused) == {"refused": None}
    assert one(db, REVIEW + compliance_pass_sql(":vid") + decide("approve_keep_private"), refused) == {"refused": None}


def test_an_unchecked_video_cannot_be_uploaded(db):
    body = REVIEW + compliance_pass_sql(":vid") + decide("approve_publish_now") + "DELETE FROM compliance_checks WHERE video_id = :vid;\n"
    out = one(db, body, """SELECT publication_check(:vid) ->> 'code' AS checked, publication_begin_upload(:vid) ->> 'code' AS begun,
                                  (SELECT count(*) FROM publications WHERE video_id = :vid) AS rows""")
    assert out == {"checked": "compliance_missing", "begun": "compliance_missing", "rows": 0}


def test_a_send_back_from_compliance_always_renews_attempts(db):
    body = VIDEO + """
UPDATE videos SET lease_owner = 'o', lease_expires_at = now() + interval '1 hour' WHERE id = :vid;
INSERT INTO stage_runs (video_id, stage, attempt, status, outputs)
SELECT :vid, 'compliance', n, 'succeeded', '{"send_back_to": "images"}' FROM generate_series(1, 4) n;
INSERT INTO stage_runs (video_id, stage, attempt, status) VALUES (:vid, 'images', 6, 'succeeded');
INSERT INTO stage_runs (video_id, stage, attempt, status) VALUES (:vid, 'compliance', 5, 'running') RETURNING id AS run \\gset
SELECT stage_finish(:run, 'o', '{"outcome": "send_back", "send_back_to": "images"}') AS f \\gset
"""
    out = one(db, body, "SELECT (attempt_floor ->> 'images')::int AS images FROM videos WHERE id = :vid")
    assert out == {"images": 6}


def test_videos_not_yet_uploaded_are_sent_back_to_the_check(db):
    migration = (ROOT / "db" / "migrations" / "20261212000040_compliance.sql").read_text()
    moves = migration[migration.index("CREATE TEMP TABLE compliance_recheck"):migration.index("-- migrate:down")]
    body = REVIEW + compliance_pass_sql(":vid") + decide("approve_publish_now") + """
UPDATE videos SET status = 'producing' WHERE id = :vid2;
UPDATE videos SET status = 'failed', current_stage = 'upload' WHERE id = :vid2;
""" + moves
    out = db.tx_json(body, """SELECT status::text, current_stage::text AS stage,
        (SELECT count(*) FROM approvals a WHERE a.video_id = v.id AND NOT a.is_void) AS approvals
        FROM videos v WHERE id IN (:vid, :vid2) ORDER BY id""")
    assert out == [{"status": "producing", "stage": "compliance", "approvals": 0},
                   {"status": "failed", "stage": "compliance", "approvals": 0}]
