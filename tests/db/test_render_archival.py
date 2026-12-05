"""Migration 20261205000013 (Milestone 5): render settings, channel_files, required files, cost report,
manifest, daily summary and the two new stage_finish outcomes (T078-T087, data-model.md)."""

from __future__ import annotations

HASH = "c" * 64

# Two scenes on the fixture Short: an image scene and a clip scene.
SCENES = """
INSERT INTO scenes (video_id, scene_no, narration, visual_type, visual_prompt)
VALUES (:vid, 1, 'n', 'image', 'p'), (:vid, 2, 'n', 'clip', 'p');
"""

# The fixture Short in production at stage :'stage' with an open run :run leased to 'o'.
RUNNING = """
UPDATE videos SET status = 'producing', current_stage = :'stage', lease_owner = 'o',
       lease_expires_at = now() + interval '10 min' WHERE id = :vid;
INSERT INTO stage_runs (video_id, stage, attempt, status, started_at)
VALUES (:vid, :'stage', 1, 'running', now()) RETURNING id AS run \\gset
"""


def one(db, body: str, query: str):
    rows = db.tx_json(body, query)
    assert len(rows) == 1, rows
    return rows[0]


def test_render_settings_are_seeded_and_validated(db):
    out = one(db, "", """SELECT setting('render_quality') AS quality, setting('render_poll_seconds') AS p,
                                setting('quality_thresholds') AS t,
                                setting('stage_workflows') ->> 'render' AS render,
                                setting('stage_workflows') ->> 'review_request' AS review""")
    assert out == {"quality": {"crf": 20, "preset": "medium"}, "p": 20,
                   "t": {"av_tolerance_ms": 500, "min_loudness_lufs": -40, "max_silence_ms": 4000},
                   "render": "StageRender00001", "review": "StageReviewReq01"}
    for bad in ("""UPDATE settings SET value = '{"crf": 40, "preset": "medium"}' WHERE key = 'render_quality';""",
                """UPDATE settings SET value = '{"crf": 20, "preset": "placebo"}' WHERE key = 'render_quality';""",
                """UPDATE settings SET value = '2' WHERE key = 'render_poll_seconds';""",
                """UPDATE settings SET value = '{"av_tolerance_ms": 500}' WHERE key = 'quality_thresholds';"""):
        db.expect_error(bad, "settings_render_values")


def test_required_files_follow_the_format_and_scenes(db):
    out = one(db, SCENES, """SELECT (SELECT array_agg(relative_path ORDER BY relative_path) FROM video_required_files(:vid)) AS short,
                                    (SELECT array_agg(relative_path ORDER BY relative_path) FROM video_required_files(:vid2)) AS long""")
    short = set(out["short"])
    assert {"final_video.mp4", "quality_report.json", "cost_report.json", "intermediate/render_spec.json",
            "intermediate/captions.ass", "thumbnail-9x16.png", "images/scene-01.png", "images/scene-02.png",
            "audio/scene-02.alignment.json", "video_clips/scene-02.mp4"} <= short
    assert "video_clips/scene-01.mp4" not in short  # scene 1 is an image scene
    assert len(out["short"]) == 13 + 2 + 2 * 3 + 1
    assert len(out["long"]) == 13 and "thumbnail-9x16.png" not in out["long"]  # no scenes, no Short extras


def test_missing_files_ignore_unstored_assets_and_the_except_list(db):
    body = SCENES + f"""
    INSERT INTO assets (video_id, channel_id, asset_type, relative_path, drive_file_id, sha256, bytes, stored_at)
    VALUES (:vid, :ch, 'script', 'script.md', 'drive-1', '{HASH}', 10, now());
    INSERT INTO assets (video_id, channel_id, asset_type, relative_path) VALUES (:vid, :ch, 'metadata', 'metadata.json');
    """
    out = one(db, body, """SELECT video_missing_files(:vid) AS all_missing,
                                  video_missing_files(:vid, ARRAY['cost_report.json', 'metadata.json']) AS without""")
    assert "script.md" not in out["all_missing"] and "metadata.json" in out["all_missing"]
    assert set(out["all_missing"]) - set(out["without"]) == {"cost_report.json", "metadata.json"}


def test_cost_report_lists_settled_entries_and_the_ledger(db):
    body = RUNNING.replace(":'stage'", "'images'") + """
    INSERT INTO budget_days (budget_date, daily_cap_usd) VALUES ('2099-01-01', 30);
    INSERT INTO cost_entries (budget_date, channel_id, video_id, stage_run_id, capability, provider, model,
                              estimated_usd, actual_usd, status, settled_at)
    VALUES ('2099-01-01', :ch, :vid, :run, 'image', 'fal', 'flux', 0.05, 0.04, 'settled', now()),
           ('2099-01-01', :ch, :vid, NULL, 'llm', 'anthropic', 'claude-opus-5-5', 0.2, 0.1234, 'settled', now());
    INSERT INTO cost_entries (budget_date, channel_id, video_id, capability, provider, model, estimated_usd, status)
    VALUES ('2099-01-01', :ch, :vid, 'tts', 'elevenlabs', 'v3', 0.3, 'reserved');
    UPDATE videos SET spent_usd = 0.1634 WHERE id = :vid;
    """
    r = one(db, body, "SELECT video_cost_report(:vid) AS r")["r"]
    assert r["total_usd"] == 0.1634 and r["ledger_usd"] == 0.1634 and r["cap_usd"] == 5
    assert r["by_stage"] == {"images": 0.04, "llm": 0.1234}
    assert r["by_provider"] == {"fal": 0.04, "anthropic": 0.1234}
    assert [e["provider"] for e in r["entries"]] == ["fal", "anthropic"] and r["open_reservations"] == 1
    assert (r["channel"], r["format"], r["schema_version"]) == ("fixture-ch", "short", 1)


def test_channel_files_paths_are_unique_and_checked(db):
    db.expect_error(f"""
        INSERT INTO channel_files (channel_id, path, drive_file_id, sha256, bytes, stored_at)
        VALUES (:ch, 'Channels/Fixture-Channel/Daily-Production/2099-01-01/manifest.json', 'f1', '{HASH}', 1, now());
        INSERT INTO channel_files (channel_id, path, drive_file_id) VALUES (:ch, 'Channels/Fixture-Channel/Daily-Production/2099-01-01/manifest.json', 'f2');
    """, "channel_files_path_key")
    db.expect_error("INSERT INTO channel_files (channel_id, path) VALUES (:ch, 'Channels/../x.json');", "channel_files_path_check")
    db.expect_error("INSERT INTO channel_files (channel_id, path, stored_at) VALUES (:ch, 'Channels/x.json', now());",
                    "channel_files_check")


def test_manifest_lists_the_channels_videos_of_the_date(db):
    m = one(db, "UPDATE videos SET title = 'Bread', sequence_no = 1 WHERE id = :vid;",
            "SELECT channel_manifest(:ch, '2099-01-01') AS m")["m"]
    assert (m["channel"], m["date"], m["schema_version"]) == ("fixture-ch", "2099-01-01", 1)
    assert [(v["title"], v["format"], v["status"], v["sequence_no"]) for v in m["videos"]] == [("Bread", "short", "planned", 1)]
    other = one(db, "", "SELECT channel_manifest(:other, '2099-01-01') -> 'videos' AS v")["v"]
    assert [v["format"] for v in other] == ["long"]  # the other channel's video only


def test_daily_summary_counts_and_warns_on_average_cost(db):
    body = """
    UPDATE settings SET value = '{"short": 1, "long": 8}' WHERE key = 'estimated_cost_usd';
    UPDATE videos SET status = 'producing' WHERE id = :vid;
    UPDATE videos SET status = 'ready_for_review', spent_usd = 2.5 WHERE id = :vid;
    UPDATE videos SET status = 'skipped', skip_reason = 'budget' WHERE id = :vid2;
    """
    s = one(db, body, "SELECT daily_summary('2099-01-01') AS s")["s"]
    assert (s["planned"], s["produced"], s["awaiting_review"], s["published"]) == (2, 1, 1, 0)
    assert [x["reason"] for x in s["skipped"]] == ["budget"] and s["failed"] == []
    assert s["avg_cost_7d_usd"] == {"short": 2.5} and len(s["warnings"]) == 1 and "short" in s["warnings"][0]


def test_review_request_success_makes_the_video_ready_for_review(db):
    body = RUNNING.replace(":'stage'", "'review_request'") + \
        """SELECT stage_finish(:run, 'o', '{"outcome": "succeeded", "outputs": {"notified": true}}') AS f \\gset"""
    out = one(db, body, """SELECT (:'f'::jsonb) -> 'continue' AS cont, (SELECT status FROM videos WHERE id = :vid) AS status,
                                  (SELECT count(*) FROM events WHERE video_id = :vid AND type = 'video_ready_for_review') AS events""")
    assert out == {"cont": False, "status": "ready_for_review", "events": 1}


def test_quality_failure_marks_the_video_quality_failed(db):
    body = RUNNING.replace(":'stage'", "'validate'") + """SELECT stage_finish(:run, 'o',
        '{"outcome": "failed", "error": {"retryable": false, "code": "quality_failed", "message": "duration"}}') AS f \\gset"""
    out = one(db, body, """SELECT (SELECT status FROM videos WHERE id = :vid) AS status, (:'f'::jsonb) -> 'notify' AS notify,
                                  (SELECT count(*) FROM events WHERE video_id = :vid AND type = 'video_quality_failed') AS events""")
    assert out == {"status": "quality_failed", "notify": True, "events": 1}


def test_other_final_failures_still_fail_the_video(db):
    body = RUNNING.replace(":'stage'", "'render'") + """SELECT stage_finish(:run, 'o',
        '{"outcome": "failed", "error": {"retryable": false, "code": "missing_input", "message": "scene 2 audio"}}') AS f \\gset"""
    assert one(db, body, "SELECT (SELECT status FROM videos WHERE id = :vid) AS status") == {"status": "failed"}
