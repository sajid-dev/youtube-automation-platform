"""Migration 20261205000014 (Milestone 6): video decisions, the approval re-check, the publication record and
its status history (T089-T092, data-model.md)."""

from __future__ import annotations

from tests.conftest import compliance_pass_sql

HASH_V = "d" * 64
HASH_M = "e" * 64

# The fixture Short waiting for review with its two reviewed files stored; reviewer and timezone set.
REVIEW = f"""
INSERT INTO settings (key, value) VALUES ('operator_name', '"Db Reviewer"'), ('timezone', '"UTC"')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
VALUES (:ch, 'a', 'Bread', 's', 'bread', 'selected') RETURNING id AS t \\gset
UPDATE videos SET topic_id = :t, sequence_no = 1, status = 'producing' WHERE id = :vid;
INSERT INTO assets (video_id, channel_id, asset_type, relative_path, drive_file_id, sha256, bytes, stored_at)
VALUES (:vid, :ch, 'final_video', 'final_video.mp4', 'drv-video', '{HASH_V}', 10, now()),
       (:vid, :ch, 'metadata', 'metadata.json', 'drv-meta', '{HASH_M}', 10, now());
UPDATE videos SET status = 'ready_for_review', current_stage = 'upload' WHERE id = :vid;
""" + compliance_pass_sql(':vid')


def decide(decision: str, *, video_hash: str = HASH_V, metadata_hash: str = HASH_M, extra: str = "") -> str:
    """psql that records a decision and keeps the answer in :r."""
    return f"""SELECT record_video_decision(jsonb_build_object('subject_id', :vid, 'decision', '{decision}',
        'contains_synthetic_media', true, 'video_sha256', '{video_hash}', 'metadata_sha256', '{metadata_hash}'{extra})) AS r \\gset
"""


def one(db, body: str, query: str):
    rows = db.tx_json(body, query)
    assert len(rows) == 1, rows
    return rows[0]


STATE = """SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS refused, (SELECT status::text FROM videos WHERE id = :vid) AS status,
                  (SELECT count(*) FROM approvals WHERE video_id = :vid AND NOT is_void) AS approvals"""


def test_approval_records_hashes_reviewer_and_event(db):
    out = one(db, REVIEW + decide("approve_publish_now"), STATE + """,
        (SELECT reviewer || '|' || video_sha256 || '|' || metadata_sha256 FROM approvals WHERE video_id = :vid) AS row,
        (SELECT count(*) FROM events WHERE video_id = :vid AND type = 'operator_action' AND data ->> 'source' = 'web') AS events""")
    assert out == {"refused": None, "status": "approved", "approvals": 1, "row": f"Db Reviewer|{HASH_V}|{HASH_M}", "events": 1}


def test_a_changed_video_is_refused(db):
    out = one(db, REVIEW + decide("approve_keep_private", metadata_hash="f" * 64), STATE)
    assert out == {"refused": "hash_mismatch", "status": "ready_for_review", "approvals": 0}


def test_only_a_video_waiting_for_review_can_be_decided(db):
    out = one(db, REVIEW + decide("approve_keep_private") + decide("approve_publish_now"), STATE)
    assert out == {"refused": "not_pending", "status": "approved", "approvals": 1}


def test_reviewer_name_is_required(db):
    body = REVIEW + """UPDATE settings SET value = 'null' WHERE key = 'operator_name';\n""" + decide("approve_keep_private")
    assert one(db, body, STATE)["refused"] == "operator_name_missing"


def test_publish_time_is_local_and_in_the_future(db):
    past = one(db, REVIEW + decide("approve_publish_at", extra=", 'publish_at', '2001-01-01T10:00'"), STATE)
    assert past["refused"] == "invalid_input" and past["approvals"] == 0
    body = REVIEW + """UPDATE settings SET value = '"Asia/Kolkata"' WHERE key = 'timezone';\n""" + \
        decide("approve_publish_at", extra=", 'publish_at', '2099-06-01T10:00'")
    out = one(db, body, "SELECT to_char(publish_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI') AS at FROM approvals WHERE video_id = :vid")
    assert out == {"at": "2099-06-01 04:30"}


def test_rejection_needs_a_reason_and_stores_it_on_the_topic(db):
    assert one(db, REVIEW + decide("reject"), STATE)["refused"] == "invalid_input"
    out = one(db, REVIEW + decide("reject", extra=", 'reason', 'The narration is wrong'"), STATE + """,
        (SELECT rejection_reason FROM topics WHERE id = :t) AS topic""")
    assert out == {"refused": None, "status": "rejected", "approvals": 1, "topic": "The narration is wrong"}


def test_changing_the_metadata_voids_the_approval(db):
    body = REVIEW + decide("approve_publish_now") + """
    UPDATE assets SET sha256 = repeat('1', 64), version = version + 1 WHERE video_id = :vid AND asset_type = 'metadata';"""
    out = one(db, body, "SELECT publication_check(:vid) ->> 'code' AS code, (SELECT status::text FROM videos WHERE id = :vid) AS status")
    assert out == {"code": "approval_invalid", "status": "ready_for_review"}  # quickstart V5


def test_nothing_is_uploaded_without_an_approval(db):
    out = one(db, REVIEW, "SELECT publication_begin_upload(:vid) ->> 'code' AS code, (SELECT count(*) FROM publications WHERE video_id = :vid) AS rows")
    assert out == {"code": "approval_invalid", "rows": 0}


def test_upload_intent_is_kept_for_the_adoption_check(db):
    body = REVIEW + decide("approve_publish_now") + """
    SELECT publication_begin_upload(:vid) AS a \\gset
    SELECT publication_begin_upload(:vid) AS b \\gset"""
    out = one(db, body, """SELECT (:'a'::jsonb) -> 'prior_intent_at' AS first, (:'b'::jsonb) ->> 'prior_intent_at' IS NOT NULL AS second,
        (SELECT attempts FROM publications WHERE video_id = :vid) AS attempts, (SELECT status::text FROM videos WHERE id = :vid) AS status""")
    assert out == {"first": None, "second": True, "attempts": 2, "status": "publishing"}


def test_a_video_has_one_upload(db):
    body = REVIEW + decide("approve_publish_now") + """
    SELECT publication_begin_upload(:vid);
    SELECT publication_uploaded(:vid, 'abcDEF12345', false);"""
    out = one(db, body, "SELECT youtube_url AS url, status::text AS status, privacy FROM publications WHERE video_id = :vid")
    assert out == {"url": "https://www.youtube.com/shorts/abcDEF12345", "status": "processing", "privacy": "private"}
    db.expect_error(REVIEW + decide("approve_publish_now") + """
    SELECT publication_begin_upload(:vid);
    SELECT publication_uploaded(:vid, 'abcDEF12345', false);
    SELECT publication_uploaded(:vid, 'zzzZZZ99999', false);""", "duplicate_upload")


def test_completion_publishes_the_video_and_every_status_is_logged(db):
    body = REVIEW + decide("approve_publish_now") + """
    SELECT publication_begin_upload(:vid);
    SELECT publication_uploaded(:vid, 'abcDEF12345', false);
    SELECT publication_complete(:vid, 'public', NULL);"""
    out = one(db, body, """SELECT (SELECT status::text FROM videos WHERE id = :vid) AS video, p.privacy, p.published_at IS NOT NULL AS at,
        (SELECT string_agg(data ->> 'status', ',' ORDER BY id) FROM events WHERE video_id = :vid AND type = 'publication_status') AS history
        FROM publications p WHERE p.video_id = :vid""")
    assert out == {"video": "published", "privacy": "public", "at": True, "history": "uploading,processing,public"}


def test_a_failed_video_leaves_a_failed_publication(db):
    body = REVIEW + decide("approve_publish_now") + """
    SELECT publication_begin_upload(:vid);
    UPDATE videos SET status = 'failed', failure_reason = 'upload: channel_mismatch' WHERE id = :vid;"""
    out = one(db, body, "SELECT status::text AS status, last_error FROM publications WHERE video_id = :vid")
    assert out == {"status": "failed", "last_error": "upload: channel_mismatch"}


def test_an_approved_video_can_fail_before_its_upload_starts(db):
    body = REVIEW + decide("approve_publish_now") + "UPDATE videos SET status = 'failed' WHERE id = :vid;"
    assert one(db, body, "SELECT status::text AS status FROM videos WHERE id = :vid") == {"status": "failed"}


def test_publish_settings_and_summary(db):
    out = one(db, "", """SELECT setting('publish_poll_seconds') AS poll, setting('stage_workflows') ->> 'upload' AS upload,
        setting('stage_workflows') ->> 'publish' AS publish""")
    assert out == {"poll": 120, "upload": "StageUpload00001", "publish": "StagePublish0001"}
    db.expect_error("UPDATE settings SET value = '1' WHERE key = 'publish_poll_seconds';", "settings_publish_values")
    s = one(db, """INSERT INTO settings (key, value) VALUES ('timezone', '"UTC"') ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;""",
            "SELECT daily_summary('2099-01-01') -> 'publications' AS p")["p"]
    assert s == {"public": 0, "scheduled": 0, "private": 0}
