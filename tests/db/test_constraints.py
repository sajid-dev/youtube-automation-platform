"""T023: one test per rule in data-model.md "Validation rules from the spec" and the T017–T020 Verify
lines. Every test runs in a rolled-back transaction on top of the standard FIXTURE rows."""

from __future__ import annotations

import pytest

from tests.db.conftest import HASH_A, HASH_B

# --- T017 configuration ------------------------------------------------------------------------


def test_negative_price_rejected(db):
    db.expect_error("INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)"
                    " VALUES ('x', 'y', 'image', -1, '2026-01-01');", "provider_pricing_usd_per_unit_check")


def test_unknown_pricing_unit_rejected(db):
    db.expect_error("INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)"
                    " VALUES ('x', 'y', 'per_banana', 1, '2026-01-01');", "provider_pricing_unit_check")


def test_duplicate_active_global_config_rejected(db):
    db.expect_error("INSERT INTO provider_configs (capability, route, provider, model, is_active)"
                    " VALUES ('llm', 'default', 'other', 'm', true);", "provider_configs_one_active")


def test_channel_override_config_allowed_beside_global(db):
    db.tx("INSERT INTO provider_configs (capability, route, channel_id, provider, model, is_active)"
          " VALUES ('tts', 'default', :ch, 'mock', 'voice-2', true);")


@pytest.mark.parametrize("key,value", [
    ("cap_per_video_usd", '{}'),                           # nothing set: the row is removed instead
    ("cap_per_video_usd", '{"short": 5, "medium": 5}'),   # unknown format
    ("cap_per_video_usd", '{"short": 0, "long": 10}'),    # not positive
    ("daily_cap_usd", "0"),
    ("daily_mix", '{"short": -1, "long": 1}'),
    ("daily_start_time", '"25:00"'),
    ("timezone", '"Mars/Olympus"'),
    ("integration_modes", '{"drive": "sometimes", "youtube": "mock", "notify": "email"}'),
    ("notify_email", '"not-an-email"'),
    ("web_base_url", '"http://localhost:3000/"'),
    ("web_base_url", '"http://localhost:3000/review"'),
    ("web_base_url", '"ftp://localhost"'),
    ("web_base_url", '"localhost:3000"'),
    ("web_base_url", '3000'),
    ("web_base_url", 'null'),
])
def test_invalid_setting_values_rejected(db, key, value):
    db.expect_error(f"UPDATE settings SET value = '{value}' WHERE key = '{key}';", "settings_value_valid")


def test_valid_setting_change_accepted(db):
    out = db.tx_json("UPDATE settings SET value = '{\"short\": 4.5, \"long\": 9}' WHERE key = 'cap_per_video_usd';",
                     "SELECT value FROM settings WHERE key = 'cap_per_video_usd'")
    assert out == [{"value": {"short": 4.5, "long": 9}}]


@pytest.mark.parametrize("url", ["http://localhost:3000", "https://ops.example.com", "http://127.0.0.1:3001"])
def test_web_base_url_accepts_origins(db, url):
    out = db.tx_json(f"""UPDATE settings SET value = '"{url}"' WHERE key = 'web_base_url';""",
                     "SELECT value FROM settings WHERE key = 'web_base_url'")
    assert out == [{"value": url}]


def test_web_base_url_seeded_with_local_default(db):
    assert db.run("SELECT value #>> '{}' FROM settings WHERE key = 'web_base_url'") == "http://localhost:3000"


# --- T018 discovery and channels -----------------------------------------------------------------


def test_niche_scores_need_all_five_criteria(db):
    db.expect_error("""INSERT INTO niches (name, scores, overall_score, content_pillars, example_topics, discovery_run_key)
        VALUES ('Bad', '{"demand":{"score":7,"rationale":"r"}}', 5,
                '[{"key":"a","name":"A"},{"key":"b","name":"B"},{"key":"c","name":"C"}]', '{a,b,c}', 'r');""",
                    "niches_scores_check")


def test_niche_needs_three_to_seven_pillars_and_three_topics(db):
    db.expect_error("UPDATE niches SET content_pillars = '[{\"key\":\"a\",\"name\":\"A\"}]' WHERE id = :niche;",
                    "niches_content_pillars_check")
    db.expect_error("UPDATE niches SET example_topics = '{one,two}' WHERE id = :niche;",
                    "niches_example_topics_check")


@pytest.mark.parametrize("missing,code", [
    ("niche_id", "channel_activation_refused"),  # the activation trigger needs the approved niche
    ("youtube_channel_id", "channels_active_requirements"),
    ("adapter_workflow_id", "channels_active_requirements"),
])
def test_active_channel_requires_niche_youtube_id_and_adapter(db, missing, code):
    db.expect_error(_approve_niche() + _approve_link()
                    + f"UPDATE channels SET {missing} = NULL, status = 'active' WHERE id = :ch;", code)


def test_allocation_sum_over_daily_cap_rejected(db):
    db.expect_error("UPDATE channels SET budget_usd = 20 WHERE id = :ch;"
                    "UPDATE channels SET budget_usd = 11 WHERE id = :other;",
                    "allocation_exceeds_daily_cap")


def test_lowering_daily_cap_below_allocations_rejected(db):
    db.expect_error("UPDATE channels SET budget_usd = 20 WHERE id = :ch;"
                    "UPDATE settings SET value = '15' WHERE key = 'daily_cap_usd';",
                    "allocation_exceeds_daily_cap")


def test_allocations_within_cap_accepted(db):
    db.tx("UPDATE channels SET budget_usd = 20 WHERE id = :ch;"
          "UPDATE channels SET budget_usd = 10 WHERE id = :other;")


# FR-1406/FR-1411: a month counts as 30 days and a year as 365 against the daily cap.
def test_month_and_year_budgets_count_as_their_average_per_day(db):
    db.tx("UPDATE channels SET budget_usd = 600, budget_period = 'month' WHERE id = :ch;"   # 20 a day
          "UPDATE channels SET budget_usd = 3650, budget_period = 'year' WHERE id = :other;")  # 10 a day
    db.expect_error("UPDATE channels SET budget_usd = 600, budget_period = 'month' WHERE id = :ch;"
                    "UPDATE channels SET budget_usd = 11, budget_period = 'day' WHERE id = :other;",
                    "allocation_exceeds_daily_cap")


def test_budget_period_needs_an_amount(db):
    db.expect_error("UPDATE channels SET budget_usd = NULL, budget_period = 'month' WHERE id = :ch;",
                    "channels_budget_period_needs_amount")


def test_global_channel_cannot_become_active_or_be_duplicated(db):
    db.expect_error("UPDATE channels SET status = 'active' WHERE slug = '_global';", "channel_activation_refused")
    db.expect_error("UPDATE channels SET status = 'paused' WHERE slug = '_global';", "channels_system_row")
    db.expect_error("INSERT INTO channels (slug, display_name, status) VALUES ('sys2', 'S', 'system');",
                    "channels_system_row")


@pytest.mark.parametrize("slug", ["Upper", "has space", "-lead", "trail-", "_other"])
def test_channel_slug_format(db, slug):
    db.expect_error(f"INSERT INTO channels (slug, display_name) VALUES ('{slug}', 'x');", "channels_slug_format")


def test_drive_folder_path_must_be_clean(db):
    db.expect_error("INSERT INTO drive_folders (channel_id, path, drive_folder_id)"
                    " VALUES (:ch, 'Channels/../Other', 'f1');", "drive_folders_path_check")


# --- T019 production ------------------------------------------------------------------------------


def test_duplicate_production_key_rejected(db):
    db.expect_error("INSERT INTO videos (channel_id, production_date, slot_number, format)"
                    " VALUES (:ch, '2099-01-01', 1, 'long');", "videos_production_key")


def test_duplicate_sequence_number_rejected(db):
    db.expect_error("INSERT INTO videos (channel_id, production_date, slot_number, format)"
                    " VALUES (:ch, '2099-01-01', 3, 'long');"
                    "UPDATE videos SET sequence_no = 1 WHERE channel_id = :ch;", "videos_sequence_key")


def test_new_video_must_start_planned(db):
    db.expect_error("INSERT INTO videos (channel_id, production_date, slot_number, format, status)"
                    " VALUES (:ch, '2099-01-01', 5, 'short', 'producing');", "invalid_video_transition")


def test_system_channel_cannot_produce(db):
    db.expect_error("INSERT INTO videos (channel_id, production_date, slot_number, format)"
                    " VALUES (:glob, '2099-01-01', 7, 'short');", "system_channel_cannot_produce")


def test_topic_from_another_channel_rejected(db):
    db.expect_error("INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)"
                    " VALUES (:other, 'a', 'T', 'S', 't s', 'selected') RETURNING id AS t \\gset\n"
                    "UPDATE videos SET topic_id = :t WHERE id = :vid;", "channel_mismatch")


@pytest.mark.parametrize("from_s,to_s", [
    ("planned", "published"), ("planned", "approved"), ("producing", "published"),
    ("ready_for_review", "publishing"), ("rejected", "approved"), ("published", "producing"),
])
def test_illegal_status_transition_rejected(db, from_s, to_s):
    path = {
        "planned": [], "producing": ["producing"],
        "ready_for_review": ["producing", "ready_for_review"],
        "rejected": ["producing", "ready_for_review", "rejected"],
        "published": ["producing", "ready_for_review", "approved", "publishing", "published"],
    }[from_s]
    steps = "".join(f"UPDATE videos SET status = '{s}' WHERE id = :vid;" for s in path)
    db.expect_error(steps + f"UPDATE videos SET status = '{to_s}' WHERE id = :vid;", "invalid_video_transition")


# Paths that together cover every edge of the state diagram.
TRANSITION_PATHS = [
    ["skipped"],
    ["producing", "producing", "skipped"],
    ["producing", "budget_blocked", "producing", "quality_failed", "producing", "failed", "producing",
     "ready_for_review", "approved", "ready_for_review", "approved", "publishing", "failed",
     "publishing", "published"],
    ["producing", "budget_blocked", "abandoned"],
    ["producing", "quality_failed", "abandoned"],
    ["producing", "failed", "abandoned"],
    ["producing", "ready_for_review", "rejected"],
]


@pytest.mark.parametrize("path", TRANSITION_PATHS, ids=lambda p: "-".join(p))
def test_every_diagram_transition_accepted(db, path):
    steps = "".join(f"UPDATE videos SET status = '{s}' WHERE id = :vid;" for s in path)
    out = db.tx_json(steps, "SELECT status FROM videos WHERE id = :vid")
    assert out == [{"status": path[-1]}]


def test_second_open_stage_run_rejected(db):
    db.expect_error("INSERT INTO stage_runs (video_id, stage, attempt) VALUES (:vid, 'script_write', 1);"
                    "INSERT INTO stage_runs (video_id, stage, attempt, status, n8n_execution_id)"
                    " VALUES (:vid, 'script_write', 2, 'running', 'e1');", "stage_runs_one_open")


def test_new_attempt_allowed_after_failure(db):
    db.tx("INSERT INTO stage_runs (video_id, stage, attempt, status, error_code) VALUES (:vid, 'script_write', 1, 'failed', 'x');"
          "INSERT INTO stage_runs (video_id, stage, attempt) VALUES (:vid, 'script_write', 2);")


def test_waiting_stage_run_needs_external_job(db):
    db.expect_error("INSERT INTO stage_runs (video_id, stage, attempt, status) VALUES (:vid, 'render', 1, 'waiting');",
                    "stage_runs_check")


# --- T020 assets, approvals, publications, events --------------------------------------------------


def test_cross_channel_asset_rejected(db):
    db.expect_error("INSERT INTO assets (video_id, channel_id, asset_type, relative_path)"
                    " VALUES (:vid, :other, 'script', 'script.md');", "channel_mismatch")


@pytest.mark.parametrize("path", ["../x.md", "/abs/x.md", "a/../../b.md", "a//b.md"])
def test_asset_path_must_stay_inside_video_folder(db, path):
    db.expect_error(f"INSERT INTO assets (video_id, channel_id, asset_type, relative_path)"
                    f" VALUES (:vid, :ch, 'script', '{path}');", "assets_relative_path_check")


def test_duplicate_asset_slot_rejected(db):
    db.expect_error("INSERT INTO assets (video_id, channel_id, asset_type, relative_path) VALUES (:vid, :ch, 'script', 'script.md');"
                    "INSERT INTO assets (video_id, channel_id, asset_type, relative_path) VALUES (:vid, :ch, 'script', 'script.md');",
                    "assets_video_id_asset_type_relative_path_key")


def test_cross_channel_publication_and_event_rejected(db):
    db.expect_error("INSERT INTO publications (video_id, channel_id) VALUES (:vid, :other);", "channel_mismatch")
    db.expect_error("INSERT INTO events (level, type, channel_id, video_id) VALUES ('info', 't', :other, :vid);",
                    "channel_mismatch")


def _approve_niche():
    return ("UPDATE niches SET status = 'approved', approved_at = now() WHERE id = :niche;"
            "INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)"
            " VALUES ('niche', :niche, :glob, 'approve', 'op', now());")


def _approve_link(channel=":ch"):
    return ("INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)"
            f" VALUES ('channel_link', :niche, {channel}, 'approve', 'op', now());")


def test_activation_without_approved_niche_rejected(db):
    db.expect_error(_approve_link() + "UPDATE channels SET status = 'active' WHERE id = :ch;", "channel_activation_refused")


def test_activation_without_channel_link_approval_rejected(db):
    db.expect_error(_approve_niche() + "UPDATE channels SET status = 'active' WHERE id = :ch;", "channel_activation_refused")


def test_activation_with_void_link_approval_rejected(db):
    db.expect_error(_approve_niche() + _approve_link() + "UPDATE approvals SET is_void = true WHERE subject_type = 'channel_link';"
                    "UPDATE channels SET status = 'active' WHERE id = :ch;", "channel_activation_refused")


def test_activation_with_niche_and_link_approval_accepted(db):
    out = db.tx_json(_approve_niche() + _approve_link() + "UPDATE channels SET status = 'active' WHERE id = :ch;",
                     "SELECT status FROM channels WHERE id = :ch")
    assert out == [{"status": "active"}]


def test_niche_approval_must_use_global_channel(db):
    db.expect_error("INSERT INTO approvals (subject_type, niche_id, channel_id, decision, reviewer, decided_at)"
                    " VALUES ('niche', :niche, :ch, 'approve', 'op', now());", "channel_mismatch")


def _ready_for_review():
    return ("UPDATE videos SET status = 'producing' WHERE id = :vid;"
            "UPDATE videos SET status = 'ready_for_review' WHERE id = :vid;")


@pytest.mark.parametrize("values,constraint", [
    ("'approve_publish_now', NULL, true, NULL, NULL", "approvals_video_fields"),
    (f"'approve_publish_at', NULL, true, '{HASH_A}', '{HASH_B}'", "approvals_publish_at"),
    (f"'approve_keep_private', NULL, NULL, '{HASH_A}', '{HASH_B}'", "approvals_video_fields"),
    ("'reject', NULL, NULL, NULL, NULL", "approvals_reject_reason"),
    (f"'approve', NULL, true, '{HASH_A}', '{HASH_B}'", "approvals_subject_fields"),
])
def test_video_approval_without_required_fields_rejected(db, values, constraint):
    db.expect_error(_ready_for_review() +
                    "INSERT INTO approvals (subject_type, video_id, channel_id, decision, publish_at,"
                    " contains_synthetic_media, video_sha256, metadata_sha256, reviewer, decided_at)"
                    f" VALUES ('video', :vid, :ch, {values}, 'op', now());", constraint)


def _video_approval():
    return ("INSERT INTO approvals (subject_type, video_id, channel_id, decision, contains_synthetic_media,"
            f" video_sha256, metadata_sha256, reviewer, decided_at) VALUES ('video', :vid, :ch,"
            f" 'approve_publish_now', true, '{HASH_A}', '{HASH_B}', 'op', now());")


def test_second_non_void_video_approval_rejected(db):
    db.expect_error(_ready_for_review() + _video_approval() + _video_approval(), "approvals_one_per_video")


def test_asset_replacement_voids_approval_and_returns_video_to_review(db):
    setup = (
        "INSERT INTO assets (video_id, channel_id, asset_type, relative_path, drive_file_id, sha256, bytes, stored_at)"
        f" VALUES (:vid, :ch, 'final_video', 'final_video.mp4', 'drv-1', '{HASH_A}', 10, now());"
        + _ready_for_review() + _video_approval()
        + "UPDATE videos SET status = 'approved' WHERE id = :vid;"
        + f"UPDATE assets SET sha256 = '{'c' * 64}', version = version + 1 WHERE video_id = :vid;"
    )
    out = db.tx_json(setup, "SELECT v.status, a.is_void FROM videos v JOIN approvals a ON a.video_id = v.id WHERE v.id = :vid")
    assert out == [{"status": "ready_for_review", "is_void": True}]


def test_new_approval_allowed_after_void(db):
    db.tx(_ready_for_review() + _video_approval()
          + "UPDATE approvals SET is_void = true WHERE video_id = :vid;" + _video_approval())


def test_unrelated_asset_change_keeps_approval(db):
    setup = (
        "INSERT INTO assets (video_id, channel_id, asset_type, relative_path) VALUES (:vid, :ch, 'script', 'script.md');"
        + _ready_for_review() + _video_approval()
        + "UPDATE videos SET status = 'approved' WHERE id = :vid;"
        + f"UPDATE assets SET sha256 = '{HASH_A}' WHERE asset_type = 'script';"
    )
    out = db.tx_json(setup, "SELECT v.status, a.is_void FROM videos v JOIN approvals a ON a.video_id = v.id WHERE v.id = :vid")
    assert out == [{"status": "approved", "is_void": False}]


def test_one_publication_per_video_and_unique_youtube_id(db):
    db.expect_error("INSERT INTO publications (video_id, channel_id) VALUES (:vid, :ch);"
                    "INSERT INTO publications (video_id, channel_id) VALUES (:vid, :ch);", "publications_pkey")
    db.expect_error("INSERT INTO publications (video_id, channel_id, youtube_video_id) VALUES (:vid, :ch, 'yt1');"
                    "INSERT INTO publications (video_id, channel_id, youtube_video_id) VALUES (:vid2, :other, 'yt1');",
                    "publications_youtube_video_id_key")


def test_cost_entry_cross_channel_rejected(db):
    db.expect_error("INSERT INTO budget_days (budget_date, daily_cap_usd) VALUES ('2099-01-01', 30);"
                    "INSERT INTO cost_entries (budget_date, channel_id, video_id, capability, provider, model,"
                    " estimated_usd, status) VALUES ('2099-01-01', :other, :vid, 'llm', 'mock', 'mock', 0, 'reserved');",
                    "channel_mismatch")
