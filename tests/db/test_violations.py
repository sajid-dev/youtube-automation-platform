"""Migration 20261213000041 (spec 029): violation reports, their retry and recording, similar reports, and lessons
(specs/029-violation-reports/data-model.md)."""

from __future__ import annotations

import json

from tests.db.test_publishing import one

NOTICE = "Your video was removed for a misleading thumbnail."
UPLOADED = "INSERT INTO publications (video_id, channel_id, youtube_video_id) VALUES (:vid, :ch, 'yt-violation-1');\n"


def create(video: str = ":vid", kind: str = "removal", notice: str = NOTICE) -> str:
    """One report; the answer is kept in :r and the report ID in :rid."""
    return f"""SELECT violation_report_create(jsonb_build_object('video_id', {video}, 'violation_type', '{kind}',
  'notice', '{notice}')) AS r \\gset
SELECT coalesce((:'r'::jsonb) ->> 'report_id', '0') AS rid \\gset
"""


def record(rid: str = ":rid", lessons: tuple = ("A thumbnail shows only what the video explains.",), vector: int = 1,
           model: str = "mock") -> str:
    embedding = json.dumps([1 if i == vector else 0 for i in range(1024)])
    return f"""SELECT violation_record(jsonb_build_object('report_id', {rid}, 'report', '{{"issue": "i"}}'::jsonb,
  'lessons', '{json.dumps(list(lessons))}'::jsonb, 'embedding', '{embedding}'::jsonb, 'embedding_model', '{model}',
  'prompt_version', '1', 'model', 'mock')) AS x \\gset
"""


def decide(decision: str, scope: str = "channel", text: str | None = None) -> str:
    extra = f", 'text', '{text}'" if text else ""
    return f"""SELECT violation_lesson_decide(jsonb_build_object('lesson_id', (SELECT max(id) FROM violation_lessons),
  'decision', '{decision}', 'scope', '{scope}'{extra})) AS d \\gset
"""


ANSWER = "SELECT (:'r'::jsonb) -> 'refuse' ->> 1 AS refused"
LESSONS = "SELECT violation_lessons_text(:ch) AS mine, violation_lessons_text(:other) AS theirs"


def test_only_an_uploaded_video_with_a_usable_notice_is_reported(db):
    assert one(db, create(), ANSWER) == {"refused": "not_uploaded"}
    assert one(db, UPLOADED + create(kind="ban"), ANSWER) == {"refused": "invalid_input"}
    assert one(db, UPLOADED + create(notice="short"), ANSWER) == {"refused": "invalid_input"}
    assert one(db, UPLOADED + create() + create(), ANSWER) == {"refused": "analysis_running"}
    assert one(db, UPLOADED + create(), ANSWER) == {"refused": None}


def test_only_a_failed_or_stopped_analysis_is_retried(db):
    retry = "SELECT violation_report_retry(:rid) AS r \\gset\n"
    assert one(db, UPLOADED + create() + retry, ANSWER) == {"refused": "analysis_running"}
    stopped = "UPDATE violation_reports SET started_at = now() - interval '1 hour' WHERE id = :rid;\n"
    assert one(db, UPLOADED + create() + stopped + retry, ANSWER) == {"refused": None}
    failed = """SELECT violation_fail(:rid, '{"code": "x", "message": "m"}');\n"""
    assert one(db, UPLOADED + create() + failed + retry, ANSWER + ", (SELECT status FROM violation_reports) AS status") \
        == {"refused": None, "status": "analyzing"}


def test_recording_again_replaces_only_undecided_lessons(db):
    body = UPLOADED + create() + record(lessons=("First lesson to keep.",)) + decide("approve") + \
        record(lessons=("Second lesson proposed.", "short"))
    out = db.tx_json(body, "SELECT text, status FROM violation_lessons ORDER BY id")
    assert out == [{"text": "First lesson to keep.", "status": "approved"},
                   {"text": "Second lesson proposed.", "status": "proposed"}]


def test_similar_reports_come_only_from_the_same_channel(db):
    other = "INSERT INTO publications (video_id, channel_id, youtube_video_id) VALUES (:vid2, :other, 'yt-violation-2');\n"
    first = UPLOADED + create() + record()
    theirs = other + create(":vid2") + record()
    second = create() + "SELECT violation_similar(:rid, '%s'::jsonb, 'mock') AS s \\gset\n" % json.dumps(
        [1 if i == 1 else 0 for i in range(1024)])
    out = one(db, first + theirs + second, "SELECT jsonb_array_length(:'s'::jsonb) AS n, (:'s'::jsonb) -> 0 ->> 'issue' AS issue")
    assert out == {"n": 1, "issue": "i"}


def test_a_lesson_reaches_prompts_only_once_approved_and_where_it_was_approved_for(db):
    base = UPLOADED + create() + record()
    assert one(db, base, LESSONS) == {"mine": "none", "theirs": "none"}
    assert one(db, base + decide("approve", text="Edited lesson for this channel."), LESSONS) \
        == {"mine": "- Edited lesson for this channel.", "theirs": "none"}
    everywhere = one(db, base + decide("approve", "all"), LESSONS)
    assert everywhere["theirs"] == everywhere["mine"] != "none"
    assert one(db, base + decide("approve", "all") + decide("reject"), LESSONS) == {"mine": "none", "theirs": "none"}


def test_prompts_get_the_newest_twenty_lessons(db):
    many = """INSERT INTO violation_lessons (report_id, channel_id, text, status, decided_at)
SELECT :rid, :ch, 'Approved lesson number ' || n, 'approved', now() FROM generate_series(1, 25) n;\n"""
    out = one(db, UPLOADED + create() + many, "SELECT violation_lessons_text(:ch) AS t")["t"].splitlines()
    assert len(out) == 20 and out[0].endswith("number 25") and out[-1].endswith("number 6")


def test_the_web_role_only_reads(db):
    out = one(db, "", """SELECT bool_or(has_table_privilege('ytauto_web', t, p)) AS writes FROM
        unnest(ARRAY['violation_reports', 'violation_lessons']) t, unnest(ARRAY['INSERT', 'UPDATE', 'DELETE']) p""")
    assert out == {"writes": False}
