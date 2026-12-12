"""Accounts with per-task permissions (FR-1719, AC-1708; contracts/web-app.md) on the test stack.

A new account is a viewer: it reads every page and is refused (403 forbidden) on every write, without n8n
being called. The Operator grants tasks on the Users page (POST /api/users) and may disable an account.
"""

from __future__ import annotations

import uuid

import pytest

from tests.web.conftest import WebClient

PASSWORD = "viewer password 1"
PAGES = ["/", "/review", "/videos", "/monitor", "/channels", "/niches", "/topics", "/trends", "/usage",
         "/events", "/setup", "/operations", "/settings"]
WRITES = [
    ("/api/actions", {"action": "run_niche_discovery"}),
    ("/api/actions", {"action": "suggest_channel_names", "subject_id": 1}),
    ("/api/actions", {"action": "set_channel_name", "subject_id": 1, "channel_name": "Name"}),
    ("/api/actions", {"action": "create_channel_workflow", "subject_id": 1}),
    ("/api/actions", {"action": "produce_now", "subject_id": 1, "format": "short"}),
    ("/api/actions", {"action": "retry_video", "subject_id": 1}),
    ("/api/decisions", {"subject_type": "niche", "subject_id": 1, "decision": "approve"}),
    ("/api/decisions", {"subject_type": "video", "subject_id": 1, "decision": "approve_keep_private",
                        "contains_synthetic_media": True, "video_sha256": "a" * 64, "metadata_sha256": "b" * 64}),
    ("/api/settings", {"kind": "settings", "changes": {"daily_video_count": 3}}),
    ("/api/operations", {"action": "run_daily_plan"}),
    ("/api/violations", {"action": "retry", "report_id": 1}),
    ("/api/users", {"user_id": 1, "permissions": []}),
]


def sign_up(name: str | None = None) -> tuple[WebClient, dict]:
    c = WebClient()
    username = name or f"v{uuid.uuid4().hex[:10]}"
    r = c.post("/api/signup", {"username": username, "display_name": f"Viewer {username}", "password": PASSWORD})
    assert r.status == 201, r.text
    assert c.cookie, "sign-up signs the new account in"
    return c, r.json()


@pytest.fixture
def viewer() -> tuple[WebClient, dict]:
    return sign_up()


def test_sign_up_creates_a_viewer_and_stores_only_a_hash(viewer, db):
    c, body = viewer
    assert body["permissions"] == []
    row = db.run(f"SELECT permissions::text || '|' || status || '|' || left(password_hash, 7) FROM web_users WHERE id = {body['user_id']};")
    assert row.splitlines()[-1] == "{}|active|scrypt:"
    assert PASSWORD not in db.run(f"SELECT password_hash FROM web_users WHERE id = {body['user_id']};")
    page = c.get("/")
    assert page.status == 200
    assert body["display_name"] in page.text and "Viewer (read only)" in page.text


def test_viewer_reads_every_page(viewer):
    c, _ = viewer
    for path in PAGES:
        assert c.get(path).status == 200, path
    assert c.get("/users").status == 404


def test_viewer_is_refused_on_every_write(viewer, db):
    c, _ = viewer
    before = db.run("SELECT count(*) FROM events;").splitlines()[-1]
    for path, body in WRITES:
        r = c.post(path, body)
        assert r.status == 403, (path, body, r.status, r.text)
        assert r.json()["code"] == "forbidden"
    assert db.run("SELECT count(*) FROM events;").splitlines()[-1] == before


def test_viewer_pages_show_no_write_buttons(viewer, client):
    c, _ = viewer
    ops = c.get("/operations").text
    assert "Pause production" not in ops and "Back up now" not in ops
    # The label stays in the page data (props of a button that hides itself); no button is drawn.
    assert ">Run niche discovery</button>" not in c.get("/niches").text
    assert ">Run niche discovery</button>" in client.get("/niches").text
    assert "Pause production" in client.get("/operations").text or "Resume production" in client.get("/operations").text


def test_operator_grants_one_task_and_disables(viewer, client):
    c, body = viewer
    uid = body["user_id"]
    r = client.post("/api/users", {"user_id": uid, "permissions": ["edit_settings"]})
    assert r.status == 200, r.text
    assert r.json()["permissions"] == ["edit_settings"]
    # Now exactly that task passes the permission check (n8n then answers as it would for the Operator).
    assert c.post("/api/settings", {"kind": "settings", "changes": {"no_such_setting_x": 1}}).status != 403
    assert c.post("/api/operations", {"action": "run_daily_plan"}).status == 403
    assert client.post("/api/users", {"user_id": uid, "permissions": ["manage_users"]}).status == 400
    r = client.post("/api/users", {"user_id": uid, "status": "disabled"})
    assert r.status == 200, r.text
    assert c.get("/").status == 303
    assert c.post("/api/logout").status in (204, 401)
    assert WebClient().login(PASSWORD, body["username"]).status == 403


def test_username_rules(viewer, client):
    _, body = viewer
    assert WebClient().post("/api/signup", {"username": body["username"].upper(), "display_name": "x",
                                            "password": PASSWORD}).status == 409
    assert WebClient().post("/api/signup", {"username": "operator", "display_name": "x", "password": PASSWORD}).status == 409
    assert WebClient().post("/api/signup", {"username": "ok-name", "display_name": "x", "password": "short"}).status == 400


def test_operator_keeps_full_access(client):
    assert client.get("/users").status == 200
    assert "Admin" in client.get("/").text
