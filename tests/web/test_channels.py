"""T121: channel pages and the channel actions of ui-review-decision (verify, pause, resume, produce_now).

Every action is made twice, once through the web application and once by calling the n8n webhook
directly, on two channels set up the same way; the resulting channel rows and events must match.
produce_now (T055) creates the video through produce_now() (tests/db/test_scheduling_functions.py covers
the slot rules); here it is checked through both paths for the refusals that do not depend on the date.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

import pytest

from tests.e2e.conftest import N8N, Harness

ACTION_URL = N8N + "/webhook/ui/action"


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


def n8n_action(stack, body: dict, key: str | None = None) -> tuple[int, dict | None]:
    """POST /webhook/ui/action directly, the way the web application's server does."""
    req = urllib.request.Request(ACTION_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "X-Ytauto-Key": key if key is not None else stack.env["WEB_N8N_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            status, text = resp.status, resp.read().decode()
    except urllib.error.HTTPError as err:
        status, text = err.code, err.read().decode()
    try:
        return status, json.loads(text)
    except json.JSONDecodeError:  # n8n's own 403 for a wrong key is plain text
        return status, None


def web_action(client, body: dict) -> tuple[int, dict]:
    r = client.post("/api/actions", body)
    return r.status, r.json()


def verified(h: Harness, ch: dict) -> dict:
    h.exec(f"UPDATE channels SET last_auth_ok = true, last_auth_check_at = now() WHERE id = {ch['id']};")
    return ch


def ready(h: Harness) -> dict:
    """Onboarding channel with an approved niche, an approved link and a Drive folder: verify activates it."""
    n = h.niche()
    ch = h.channel(niche_id=n)
    h.approve_link(n, ch["id"])
    h.exec(f"UPDATE channels SET drive_root_folder_id = 'e2e-root-{ch['slug']}' WHERE id = {ch['id']};")
    return ch


def channel_state(h: Harness, ch: dict) -> dict:
    return h.q(f"SELECT status::text, last_auth_ok FROM channels WHERE id = {ch['id']}")[0]


def events_of(h: Harness, ch: dict) -> list[dict]:
    """The channel's events without the fields that differ per run (ids, times, execution IDs) and without the
    web account that made the change (data.actor, only on changes made through the web application, FR-1720)."""
    return h.q(f"SELECT level::text, type, message, data - 'actor' AS data FROM events WHERE channel_id = {ch['id']} ORDER BY id")


def same_effect(h, client, stack, body_for, a: dict, b: dict) -> tuple[tuple, tuple]:
    """Runs one action on channel a through the web application and on b directly; both must match."""
    via_web = web_action(client, body_for(a))
    direct = n8n_action(stack, body_for(b))
    assert via_web == direct, (via_web, direct)
    assert channel_state(h, a) == channel_state(h, b)
    assert events_of(h, a) == events_of(h, b)
    return via_web, direct


# ---- pages -----------------------------------------------------------------------------------------
def test_channel_list_matches_the_database(client, db, fixture):
    html = client.get("/channels").text
    rows = Harness(db).q("SELECT id FROM channels WHERE status <> 'system'")
    ids = {int(x) for x in re.findall(r'data-channel-id="(\d+)"', html)}
    assert ids == {r["id"] for r in rows}
    assert f'data-channel-id="{fixture["channel"]}" data-status="active"' in html
    # Registration stays in the n8n form (test stack editor on 5679).
    assert 'href="http://localhost:5679/form/channel-onboarding"' in html


def test_channel_page_matches_its_records(client, db, fixture):
    h = Harness(db)
    html = client.get(f"/channels/{fixture['channel']}").text
    today = h.q(f"""SELECT (SELECT count(*) FROM videos WHERE channel_id = {fixture['channel']}
                              AND production_date = budget_today()) AS videos,
                           (budget_status({fixture['channel']}, NULL) ->> 'channel_charged_today_usd')::numeric AS spent""")[0]
    assert today["videos"] == 3 and float(today["spent"]) == pytest.approx(0.08)
    assert f'data-videos-today="{today["videos"]}"' in html
    assert 'data-spent-today="0.08"' in html
    assert f"Web niche {fixture['tag']}" in html
    assert 'data-link="approve"' in html
    assert f'href="https://drive.google.com/drive/folders/root-web-{fixture["tag"]}"' in html
    shown = {int(x) for x in re.findall(r'data-video-id="(\d+)"', html)}
    assert {fixture["video"], fixture["video2"], fixture["video3"]} <= shown
    # Active channel: verify, pause and produce-now are offered; resume is not.
    assert "Verify" in html and "Pause" in html and "Resume" not in html and "Produce a Short now" in html


def test_channel_pages_are_isolated_and_safe(client, fixture):
    other = client.get(f"/channels/{fixture['other']}").text
    assert f'data-video-id="{fixture["video"]}"' not in other
    assert client.get("/channels/999999999").status == 404
    assert client.get("/channels/abc").status == 404


def test_system_channel_has_no_page(client, db):
    glob = Harness(db).val("SELECT id FROM channels WHERE slug = '_global'")
    assert client.get(f"/channels/{glob}").status == 404


def test_pages_require_a_session(anon):
    assert anon.get("/channels").status == 303
    assert anon.get("/channels/1").status == 303


# ---- actions: web application == direct webhook -----------------------------------------------------
def test_pause_and_resume_match_the_webhook(h, client, stack):
    a, b = verified(h, h.active_channel()), verified(h, h.active_channel())

    (status, body), _ = same_effect(h, client, stack, lambda c: {"action": "pause_channel", "subject_id": c["id"]}, a, b)
    assert status == 200 and body == {"ok": True, "status": "paused", "message": "Channel paused."}
    assert channel_state(h, a) == {"status": "paused", "last_auth_ok": True}
    ev = events_of(h, a)[-1]
    assert ev == {"level": "info", "type": "operator_action", "message": "Channel paused",
                  "data": {"source": "web", "action": "pause_channel", "status_before": "active", "status_after": "paused"}}

    (status, body), _ = same_effect(h, client, stack, lambda c: {"action": "resume_channel", "subject_id": c["id"]}, a, b)
    assert status == 200 and body["status"] == "active" and body["message"] == "Channel resumed."
    assert channel_state(h, a)["status"] == "active"
    assert events_of(h, a)[-1]["data"]["status_after"] == "active"


def test_pause_twice_is_harmless(h, client):
    a = verified(h, h.active_channel())
    assert web_action(client, {"action": "pause_channel", "subject_id": a["id"]})[0] == 200
    status, body = web_action(client, {"action": "pause_channel", "subject_id": a["id"]})
    assert status == 200 and body["message"] == "The channel is already paused."


def test_resume_refused_until_authorization_is_verified(h, client, stack):
    a, b = h.active_channel(), h.active_channel()  # never checked: last_auth_ok is null
    for c in (a, b):
        h.exec(f"UPDATE channels SET status = 'paused' WHERE id = {c['id']};")
    (status, body), _ = same_effect(h, client, stack, lambda c: {"action": "resume_channel", "subject_id": c["id"]}, a, b)
    assert status == 422 and body["code"] == "channel_not_eligible" and "Run Verify" in body["message"]
    assert channel_state(h, a)["status"] == "paused"
    assert events_of(h, a) == []  # a refused request changes nothing


def test_onboarding_channel_cannot_be_paused(h, client):
    ch = h.channel()
    status, body = web_action(client, {"action": "pause_channel", "subject_id": ch["id"]})
    assert status == 422 and body["code"] == "channel_not_eligible"
    assert channel_state(h, ch)["status"] == "onboarding"


def test_verify_matches_the_webhook_and_activates(h, client, stack):
    a, b = ready(h), ready(h)
    (status, body), _ = same_effect(h, client, stack, lambda c: {"action": "verify_channel", "subject_id": c["id"]}, a, b)
    assert status == 200
    assert {k: body[k] for k in ("ok", "status", "youtube_ok", "drive_ok", "error")} == \
        {"ok": True, "status": "active", "youtube_ok": True, "drive_ok": True, "error": None}
    assert channel_state(h, a) == {"status": "active", "last_auth_ok": True}
    assert [e["type"] for e in events_of(h, a)] == ["channel_activated", "operator_action"]
    assert events_of(h, a)[-1]["data"] == {"source": "web", "action": "verify_channel", "status_after": "active",
                                          "youtube_ok": True, "drive_ok": True}


def test_verify_reports_a_wrong_channel(h, client):
    ch = h.active_channel()
    with h.setting("mock_youtube", {"authenticated_channel_ids": {ch["youtube_channel_id"]: "UCsomeoneelse0000000000"}}):
        status, body = web_action(client, {"action": "verify_channel", "subject_id": ch["id"]})
    assert status == 200
    assert body["ok"] is False and body["status"] == "auth_failed" and body["youtube_ok"] is False
    assert body["error"]["code"] == "channel_mismatch"
    assert channel_state(h, ch) == {"status": "auth_failed", "last_auth_ok": False}


def test_verify_keeps_a_paused_channel_paused(h, client):
    ch = verified(h, h.active_channel())
    h.exec(f"UPDATE channels SET status = 'paused' WHERE id = {ch['id']};")
    status, body = web_action(client, {"action": "verify_channel", "subject_id": ch["id"]})
    assert status == 200 and body["status"] == "paused"


@pytest.mark.parametrize("body", [
    {"action": "verify_channel", "subject_id": 999999999},
    {"action": "pause_channel", "subject_id": 999999999},
    {"action": "resume_channel", "subject_id": 999999999},
])
def test_unknown_channel_is_invalid_input(client, stack, body):
    assert web_action(client, body)[0] == 400
    status, answer = n8n_action(stack, body)
    assert status == 400 and answer["code"] == "invalid_input"


def test_system_channel_is_not_a_channel(h, client):
    glob = h.val("SELECT id FROM channels WHERE slug = '_global'")
    for action in ("verify_channel", "pause_channel"):
        status, body = web_action(client, {"action": action, "subject_id": glob})
        assert status == 400 and body["code"] == "invalid_input", body
    assert h.val("SELECT status::text FROM channels WHERE slug = '_global'") == "system"


@pytest.mark.parametrize("body", [
    {"action": "pause_channel"},
    {"action": "pause_channel", "subject_id": "1"},
    {"action": "pause_channel", "subject_id": 1, "status": "active"},
    {"action": "delete_channel", "subject_id": 1},
    [1, 2],
])
def test_webhook_validates_bodies_itself(stack, body):
    """The web application validates first; the webhook does too, since it is reachable on n8n's port."""
    status, answer = n8n_action(stack, body)
    assert status == 400 and answer["code"] == "invalid_input", answer


def test_webhook_refuses_a_wrong_key_and_writes_nothing(h, stack):
    ch = verified(h, h.active_channel())
    for key in ("f" * 64, ""):
        status, _ = n8n_action(stack, {"action": "pause_channel", "subject_id": ch["id"]}, key=key)
        assert status == 403
    assert channel_state(h, ch)["status"] == "active" and events_of(h, ch) == []


def test_produce_now_refuses_a_channel_that_is_not_active(h, client, stack):
    def body(ch):
        return {"action": "produce_now", "subject_id": ch["id"], "format": "short"}
    via_web, _ = same_effect(h, client, stack, body, h.channel(), h.channel())
    assert via_web[0] == 422 and via_web[1]["code"] == "channel_not_eligible", via_web


def test_produce_now_refused_when_todays_mix_is_full(h, client, stack, fixture):
    """The fixture made two Shorts and a long-form video today: no Short slot is left."""
    def body(ch):
        return {"action": "produce_now", "subject_id": ch["id"], "format": "short"}
    via_web, _ = same_effect(h, client, stack, body, verified(h, h.active_channel()), verified(h, h.active_channel()))
    assert via_web[0] == 409 and via_web[1]["code"] == "slot_unavailable", via_web


@pytest.mark.parametrize("body", [
    {"action": "produce_now", "subject_id": 1},
    {"action": "produce_now", "subject_id": 1, "format": "medium"},
])
def test_produce_now_needs_a_format(client, stack, body):
    assert web_action(client, body)[0] == 400
    status, answer = n8n_action(stack, body)
    assert status == 400 and answer["code"] == "invalid_input", answer


@pytest.mark.parametrize("body", [
    {"action": "retry_video", "subject_id": 999999999},
    {"action": "abandon_video", "subject_id": 999999999},
])
def test_recovery_actions_name_an_unknown_video(client, body):
    status, answer = web_action(client, body)
    assert status == 400 and answer["code"] == "invalid_input", (status, answer)


def test_buttons_follow_the_channel_status(h, client):
    paused = verified(h, h.active_channel())
    h.exec(f"UPDATE channels SET status = 'paused' WHERE id = {paused['id']};")
    html = client.get(f"/channels/{paused['id']}").text
    assert "Resume" in html and ">Pause<" not in html and "Produce a" not in html
    onboarding = h.channel()
    html = client.get(f"/channels/{onboarding['id']}").text
    assert "Verify" in html and "Resume" not in html and ">Pause<" not in html and "Produce a" not in html
