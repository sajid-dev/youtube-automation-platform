"""Migration 20261202000009: Drive and working-folder path functions (FR-1101, constitution IV)."""

from __future__ import annotations


def test_drive_name_and_topic_slug(db):
    out = db.tx_json("", """
        SELECT drive_name('Cooking Science!') AS a, drive_name('  --A  b--  ') AS b,
               topic_slug('Why Bread Browns: The Maillard Reaction, explained in depth') AS c,
               topic_slug('???') AS d""")[0]
    assert out["a"] == "Cooking-Science" and out["b"] == "A-b"
    assert out["c"] == "why-bread-browns-the-maillard-reaction-e" and len(out["c"]) <= 40
    assert out["d"] == "untitled"


def test_channel_and_video_paths(db):
    out = db.tx_json(r"""
        INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
        VALUES (:ch, 'a', 'Bread & Butter', 's', 'bread butter', 'selected') RETURNING id AS t \gset
        UPDATE videos SET topic_id = :t, sequence_no = 7 WHERE id = :vid;
    """, """
        SELECT channel_drive_path(:ch) AS ch, channel_drive_path(:glob) AS glob,
               video_drive_path(:vid) AS vid, video_work_dir(:vid) AS work, video_drive_path(:vid2) AS no_topic""")[0]
    assert out["ch"] == "Channels/Fixture-Channel" and out["glob"] == "Daily-Summaries"
    assert out["vid"] == "Channels/Fixture-Channel/Daily-Production/2099-01-01/video-007-bread-butter"
    assert out["work"] == "/work/fixture-ch/2099-01-01/video-007-bread-butter"
    assert out["no_topic"] is None


def test_drive_path_access(db):
    rows = db.tx_json("", """
        SELECT p, drive_path_access(:ch, p) AS access FROM unnest(ARRAY[
          'YouTube-Automation', 'Channels', 'Channels/Fixture-Channel', 'Channels/Fixture-Channel/Brand',
          'Channels/Other-Channel/Brand', 'Channels/Fixture-ChannelX', 'Daily-Summaries',
          'Channels/Fixture-Channel/../Other-Channel', '/Channels/Fixture-Channel', 'Channels//Fixture-Channel'
        ]) AS p""")
    access = {r["p"]: r["access"] for r in rows}
    assert access == {
        "YouTube-Automation": "ancestor", "Channels": "ancestor",
        "Channels/Fixture-Channel": "own", "Channels/Fixture-Channel/Brand": "own",
        "Channels/Other-Channel/Brand": None, "Channels/Fixture-ChannelX": None, "Daily-Summaries": None,
        "Channels/Fixture-Channel/../Other-Channel": None, "/Channels/Fixture-Channel": None,
        "Channels//Fixture-Channel": None,
    }
    assert db.tx_json("", "SELECT drive_path_access(:glob, 'Daily-Summaries/2026-12-03.json') AS a")[0]["a"] == "own"


def test_channels_cannot_share_a_drive_tree(db):
    db.expect_error("INSERT INTO channels (slug, display_name) VALUES ('fixture-2', 'fixture channel!');",
                    "channels_drive_name")
    db.expect_error("INSERT INTO channels (slug, display_name) VALUES ('punct', '!!!');",
                    "channels_display_name_usable")
