"""T024-T028: int-event-log, int-notify, ops-error-handler, stage template copy, int-prompt."""

from __future__ import annotations

from tests.e2e.conftest import assert_error, post


# ---- T024 int-event-log ------------------------------------------------------------------------
def test_event_log_writes_row(h):
    ch = h.channel()
    out = h.one("event_log", {"level": "warning", "type": "e2e_event", "channel_id": ch["id"],
                              "message": "hello", "data": {"k": 1}})
    assert out["ok"] is True and out["error"] is None
    row = h.q(f"SELECT level, type, channel_id, message, data, n8n_execution_id FROM events WHERE id = {out['event_id']}")[0]
    assert row == {"level": "warning", "type": "e2e_event", "channel_id": ch["id"], "message": "hello",
                   "data": {"k": 1}, "n8n_execution_id": row["n8n_execution_id"]}
    assert row["n8n_execution_id"], "execution ID recorded"


def test_event_log_defaults_to_video_channel_then_global(h):
    ch = h.channel()
    vid = h.video(ch["id"])
    out = h.one("event_log", {"level": "info", "type": "e2e_event", "video_id": vid})
    assert out["channel_id"] == ch["id"]
    glob = h.val("SELECT id FROM channels WHERE slug = '_global'")
    assert h.one("event_log", {"level": "info", "type": "e2e_event"})["channel_id"] == glob


def test_event_log_rejects_bad_level(h):
    out = h.one("event_log", {"level": "loud", "type": "e2e_event"})
    assert_error(out, "invalid_input", retryable=False)
    assert "event_level" in out["error"]["message"]


# ---- T025 int-notify ---------------------------------------------------------------------------
def test_notify_record_only_logs_and_marks_event(h):
    ev = h.one("event_log", {"level": "error", "type": "e2e_event"})["event_id"]
    out = h.one("notify", {"subject": "Test", "body_text": "body", "kind": "e2e", "event_id": ev})
    assert out == {"ok": True, "delivered": False, "notification_event_id": out["notification_event_id"], "error": None}
    assert h.val(f"SELECT notified_at IS NOT NULL FROM events WHERE id = {ev}") is True
    n = h.q(f"SELECT type, message, data FROM events WHERE id = {out['notification_event_id']}")[0]
    assert n["type"] == "notification_sent" and n["message"] == "Test"
    assert n["data"]["mode"] == "record_only" and n["data"]["delivered"] is False


def test_notify_requires_subject_and_body(h):
    assert_error(h.one("notify", {"kind": "e2e"}), "invalid_input", retryable=False)


def test_notify_email_failure_is_normalized(h):
    """Email mode against the test stack's SMTP placeholder (smtp.invalid, never resolves)."""
    before = h.val("SELECT count(*) FROM events WHERE type = 'notification_sent'")
    with h.setting("integration_modes", {"drive": "mock", "youtube": "mock", "notify": "email"}):
        out = h.one("notify", {"subject": "Test", "body_text": "body", "kind": "e2e"})
    assert_error(out, "notify_failed", retryable=False)
    assert out["error"]["provider"] == "smtp"
    assert h.val("SELECT count(*) FROM events WHERE type = 'notification_sent'") == before


# ---- T026 ops-error-handler ----------------------------------------------------------------------
def test_error_handler_marks_stage_failed_and_releases_lease(h):
    ch = h.channel()
    vid = h.video(ch["id"])
    h.exec(f"UPDATE videos SET status = 'producing' WHERE id = {vid};")
    run = int(h.val(f"INSERT INTO stage_runs (video_id, stage, attempt) VALUES ({vid}, 'script_write', 1) RETURNING id"))
    status, _ = post("/webhook/test-failing-stage", {"stage_run_id": run, "video_id": vid})
    assert status == 200
    rows = h.wait_for(f"SELECT status, error_code, retryable, error_message FROM stage_runs "
                      f"WHERE id = {run} AND status = 'failed'")
    assert rows[0]["error_code"] == "workflow_error" and rows[0]["retryable"] is True
    assert "deliberate test failure" in rows[0]["error_message"]
    assert h.val(f"SELECT lease_owner FROM videos WHERE id = {vid}") is None
    ev = h.wait_for(f"SELECT id, notified_at FROM events WHERE type = 'stage_failed' AND video_id = {vid} "
                    f"AND notified_at IS NOT NULL")
    assert h.q(f"SELECT 1 FROM events WHERE type = 'notification_sent' AND (data->>'event_id')::bigint = {ev[0]['id']}")


# ---- T028 int-prompt -----------------------------------------------------------------------------
def test_prompt_fills_variables(h):
    out = h.one("prompt", {"name": "test/greeting", "variables": {"name": "Ada", "topic": "bread"}})
    assert out["ok"] is True and out["prompt_version"] == "test/greeting.v1"
    assert "Hello Ada." in out["text"] and "Topic: bread" in out["text"] and "{{" not in out["text"]


def test_prompt_missing_variable_fails(h):
    out = h.one("prompt", {"name": "test/greeting", "variables": {"name": "Ada"}})
    assert_error(out, "missing_variable", retryable=False)
    assert "topic" in out["error"]["message"]


def test_prompt_unknown_version_fails(h):
    assert_error(h.one("prompt", {"name": "test/unknown", "variables": {}}), "prompt_version_missing")
    assert_error(h.one("prompt", {"name": "../etc/passwd"}), "invalid_input")


def test_prompt_missing_file_fails(h):
    with h.setting("prompt_versions", {"test/greeting": 99}):
        assert_error(h.one("prompt", {"name": "test/greeting", "variables": {"name": "a", "topic": "b"}}),
                     "prompt_missing")


# ---- T027 stage template ------------------------------------------------------------------------
def test_stage_template_copy_rejects_invalid_input(h):
    out = h.one("stage_template_copy", {"video_id": "x", "stage": "nope"})
    assert out["outcome"] == "failed" and out["error"]["code"] == "invalid_input"
    good = {"video_id": 1, "channel_id": 1, "stage_run_id": 1, "attempt": 1, "stage": "script_write",
            "format": "short", "work_dir": "/work/x", "dry_run": True}
    assert h.one("stage_template_copy", good) == {"outcome": "succeeded", "error": None, "assets": [], "outputs": {}}
