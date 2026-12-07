"""A niche's channel workflow and the channel-name lock (FR-209, FR-210, migration 20261207000026):
channel_workflow_plan(), record_channel_workflow() and niche_channel_name_problem(.., p_force)."""

from __future__ import annotations

# An approved niche with a chosen channel name and no channel: psql variable :ap.
APPROVED = r"""
INSERT INTO niches (name, status, approved_at, channel_name, scores, overall_score, content_pillars, example_topics, discovery_run_key)
SELECT 'Workflow Niche', 'approved', now(), 'Wfixture Tales', scores, overall_score, content_pillars, example_topics, 'wf-run'
  FROM niches WHERE id = :niche
RETURNING id AS ap \gset
"""


def one(db, body: str, query: str):
    return db.tx_json(APPROVED + body, query)[0]


def test_create_plan_names_the_workflow_and_a_new_credential(db):
    p = one(db, "", "SELECT channel_workflow_plan('create', :ap, NULL) AS p")["p"]
    assert p["ok"] and p["slug"] == "wfixture-tales" and p["workflow_name"] == "int-youtube-adapter--wfixture-tales"
    assert p["credential_id"] is None and p["credential_name"] == "youtube-wfixture-tales" and p["old_workflow_id"] is None


def test_create_needs_an_approved_niche_with_a_name(db):
    assert one(db, "", "SELECT channel_workflow_plan('create', :niche, NULL) -> 'refuse' ->> 1 AS c")["c"] == "not_approved"
    assert one(db, "UPDATE niches SET channel_name = NULL WHERE id = :ap;",
               "SELECT channel_workflow_plan('create', :ap, NULL) -> 'refuse' ->> 1 AS c")["c"] == "no_channel_name"


def test_recording_the_workflow_locks_the_name(db):
    r = one(db, """SELECT record_channel_workflow('create', :ap, NULL, 'WfTest0000000001', 'CredTest00000001', 'x') AS r \\gset rec_""",
            """SELECT n.adapter_workflow_id AS wf, n.adapter_credential_name AS cred, n.adapter_workflow_slug AS slug,
                      channel_workflow_plan('create', :ap, NULL) -> 'refuse' ->> 1 AS again,
                      niche_channel_name_problem(:ap, 'Something Else') ->> 1 AS rename,
                      (SELECT count(*) FROM events WHERE type = 'channel_workflow_created' AND data ->> 'niche_id' = :ap::text) AS events
                 FROM niches n WHERE n.id = :ap""")
    assert r == {"wf": "WfTest0000000001", "cred": "youtube-wfixture-tales", "slug": "wfixture-tales",
                 "again": "workflow_created", "rename": "workflow_created", "events": 1}


def test_force_rename_keeps_the_credential_and_replaces_the_workflow(db):
    r = one(db, """SELECT record_channel_workflow('create', :ap, NULL, 'WfTest0000000001', 'CredTest00000001', 'x');
                   SELECT channel_workflow_plan('force', :ap, 'Wfixture Legends') AS plan \\gset
                   SELECT record_channel_workflow('force', :ap, 'Wfixture Legends', 'WfTest0000000002', 'CredTest00000001', 'y');""",
            """SELECT :'plan'::jsonb AS plan, n.channel_name, n.adapter_workflow_id AS wf, n.adapter_workflow_slug AS slug,
                      n.adapter_credential_id AS cred_id, n.adapter_credential_name AS cred,
                      (SELECT data FROM events WHERE type = 'channel_renamed' AND data ->> 'niche_id' = :ap::text) AS ev
                 FROM niches n WHERE n.id = :ap""")
    assert r["plan"]["credential_id"] == "CredTest00000001" and r["plan"]["credential_name"] == "youtube-wfixture-tales"
    assert r["plan"]["old_workflow_id"] == "WfTest0000000001" and r["plan"]["workflow_name"] == "int-youtube-adapter--wfixture-legends"
    assert (r["channel_name"], r["wf"], r["slug"], r["cred_id"], r["cred"]) == (
        "Wfixture Legends", "WfTest0000000002", "wfixture-legends", "CredTest00000001", "youtube-wfixture-tales")
    assert r["ev"]["channel_name_before"] == "Wfixture Tales" and r["ev"]["old_workflow_id"] == "WfTest0000000001"


def test_force_rename_renames_the_registered_channel(db):
    r = one(db, """SELECT record_channel_workflow('create', :ap, NULL, 'WfTest0000000001', 'CredTest00000001', 'x');
                   INSERT INTO channels (slug, display_name, niche_id, youtube_channel_id, adapter_workflow_id, credential_ref)
                   VALUES ('wfixture-tales', 'Wfixture Tales', :ap, 'UCworkflow00000000000001', 'WfTest0000000001', 'youtube-wfixture-tales')
                   RETURNING id AS wch \\gset
                   SELECT niche_channel_name_problem(:ap, 'Wfixture Myths') ->> 1 AS unforced \\gset
                   SELECT record_channel_workflow('force', :ap, 'Wfixture Myths', 'WfTest0000000003', 'CredTest00000001', 'z');""",
            """SELECT :'unforced' AS unforced, c.display_name, c.slug, c.adapter_workflow_id AS wf, c.credential_ref
                 FROM channels c WHERE c.id = :wch""")
    assert r == {"unforced": "channel_registered", "display_name": "Wfixture Myths", "slug": "wfixture-myths",
                 "wf": "WfTest0000000003", "credential_ref": "youtube-wfixture-tales"}


def test_force_rename_is_refused_when_unchanged_unapproved_or_busy(db):
    unchanged = one(db, "SELECT record_channel_workflow('create', :ap, NULL, 'WfTest0000000001', 'CredTest00000001', 'x');",
                    "SELECT channel_workflow_plan('force', :ap, 'Wfixture Tales') -> 'refuse' ->> 1 AS c")["c"]
    unapproved = one(db, "", "SELECT channel_workflow_plan('force', :niche, 'Brand New Name') -> 'refuse' ->> 1 AS c")["c"]
    # Before the workflow (and without a channel) the name is not locked: Change the name does it.
    unlocked = one(db, "", "SELECT channel_workflow_plan('force', :ap, 'Brand New Name') -> 'refuse' ->> 1 AS c")["c"]
    assert unlocked == "not_locked"
    busy = one(db, "UPDATE niches SET status = 'approved', approved_at = now() WHERE id = :niche;",
               "SELECT niche_channel_name_problem(:niche, 'Brand New Name', true) ->> 1 AS c")
    assert (unchanged, unapproved) == ("name_unchanged", "not_approved")
    # :ch (the fixture channel of :niche) has the planned video :vid, so a forced rename waits.
    assert busy["c"] == "videos_in_progress"


def test_record_refuses_without_ids_and_changes_nothing(db):
    r = one(db, "SELECT record_channel_workflow('create', :ap, NULL, '', 'CredTest00000001', 'x') AS r \\gset",
            "SELECT :'r'::jsonb -> 'refuse' ->> 1 AS c, adapter_workflow_id AS wf FROM niches WHERE id = :ap")
    assert r == {"c": "invalid_input", "wf": None}


def test_workflow_columns_come_as_a_pair(db):
    db.expect_error(APPROVED + "UPDATE niches SET adapter_workflow_id = 'WfTest0000000001' WHERE id = :ap;", "niches_adapter_complete")
    db.expect_error(APPROVED + "UPDATE niches SET adapter_credential_id = 'CredTest00000001' WHERE id = :ap;",
                    "niches_adapter_credential_named")

