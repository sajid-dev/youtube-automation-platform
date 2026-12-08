"""Who did it (FR-1720) and the Profile page (FR-1721) on the test stack.

Every change made in the web application records the signed-in account (from the session, never the body):
data.actor on its events, decided_by on its approvals; the Events, Operations, niche and video pages show it.
Each account edits its own profile (not its username) through n8n ui-users.
"""

from __future__ import annotations

import pytest

from tests.e2e.conftest import Harness
from tests.web.test_accounts import sign_up
from tests.web.test_niches import recommended


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


def last_event(h: Harness, type_: str) -> dict:
    return h.q(f"SELECT id, data FROM events WHERE type = '{type_}' ORDER BY id DESC LIMIT 1")[0]


def same_production_state(h: Harness) -> dict:
    """An operations control that changes nothing: pause when paused, resume when running (still logged)."""
    running = h.val("SELECT coalesce((setting('scheduler_enabled') #>> '{}')::boolean, false)")
    return {"action": "resume_production" if running else "pause_production"}


def test_operator_change_records_the_operator(h, client, stack):
    current = h.val("SELECT coalesce((setting('daily_total') #>> '{}')::int, 3)")
    r = client.post("/api/settings", {"kind": "settings", "changes": {"daily_total": current}})
    assert r.status == 200, r.text
    ev = last_event(h, "settings_changed")
    username = stack.env.get("WEB_OPERATOR_USERNAME") or "operator"
    assert ev["data"]["actor"]["kind"] == "operator" and ev["data"]["actor"]["username"] == username
    assert ev["data"]["actor"]["user_id"] is None
    html = client.get(f"/events?type=settings_changed&by={username}").text
    assert f'data-event-id="{ev["id"]}"' in html and f'data-actor="{username}"' in html


def test_account_decision_records_the_account(h, client):
    c, body = sign_up()
    user = body["username"]
    assert client.post("/api/users", {"user_id": body["user_id"], "permissions": ["decide_niches"]}).status == 200
    n = recommended(h)
    r = c.post("/api/decisions", {"subject_type": "niche", "subject_id": n, "decision": "approve",
                                  "actor": {"username": "someone-else"}})
    assert r.status == 400  # the body cannot name the actor
    r = c.post("/api/decisions", {"subject_type": "niche", "subject_id": n, "decision": "approve"})
    assert r.status == 200, r.text
    approval = h.q(f"SELECT reviewer, decided_by, decided_by_name FROM approvals WHERE niche_id = {n} AND subject_type = 'niche'")
    assert approval == [{"reviewer": "Test Operator", "decided_by": user, "decided_by_name": f"Viewer {user}"}]
    ev = h.q(f"SELECT id, data -> 'actor' AS actor FROM events WHERE type = 'operator_action' AND (data ->> 'niche_id')::bigint = {n}")
    assert ev[0]["actor"] == {"kind": "user", "username": user, "display_name": f"Viewer {user}", "user_id": body["user_id"]}
    assert f"by Viewer {user} ({user})" in c.get(f"/niches/{n}").text.replace("<!-- -->", "")  # React text separators
    events = client.get(f"/events?by={user}").text
    assert f'data-event-id="{ev[0]["id"]}"' in events and f'<option value="{user}"' in events


def test_operations_page_shows_who_acted(h, client):
    r = client.post("/api/operations", same_production_state(h))
    assert r.status == 200, r.text
    ev = last_event(h, "operator_action")
    assert ev["data"]["actor"]["kind"] == "operator"
    assert f'data-actor="{ev["data"]["actor"]["username"]}"' in client.get("/operations").text


def test_profile_page_and_update(h, client):
    c, body = sign_up()
    user, uid = body["username"], body["user_id"]
    page = c.get("/profile")
    assert page.status == 200
    assert 'data-testid="profile-username"' in page.text and f'value="{user}"' in page.text and 'href="/profile"' in page.text
    profile = {"display_name": "Robin Q", "first_name": "Robin", "last_name": "Quinn", "date_of_birth": "1991-03-04",
               "phone": "+44 20 7946 0000", "address_line1": "1 High Street", "address_line2": "", "city": "London",
               "region": "Greater London", "postal_code": "SW1A 1AA", "country": "GB"}
    assert c.post("/api/profile", {**profile, "username": "renamed"}).status == 400
    assert c.post("/api/profile", {**profile, "date_of_birth": "2999-01-01"}).status == 400
    r = c.post("/api/profile", profile)
    assert r.status == 200, r.text
    assert "display_name" in r.json()["changed"]
    row = h.q(f"SELECT p.first_name, p.city, p.country, to_char(p.date_of_birth, 'YYYY-MM-DD') AS dob, p.address_line2, "
              f"u.username, u.display_name FROM web_profiles p JOIN web_users u ON u.id = p.user_id WHERE p.user_id = {uid}")
    assert row == [{"first_name": "Robin", "city": "London", "country": "GB", "dob": "1991-03-04", "address_line2": None,
                    "username": user, "display_name": "Robin Q"}]
    ev = last_event(h, "web_profile_changed")
    assert ev["data"]["actor"]["username"] == user and ev["data"]["user_id"] == uid
    assert "London" not in str(ev["data"])  # only field names are logged
    page = c.get("/profile").text
    assert 'value="Robin"' in page and "Robin Q" in page  # the sidebar shows the new display name


def test_operator_profile_names_the_operator(h, client):
    try:
        page = client.get("/profile")
        assert page.status == 200 and "You are the Operator" in page.text
        r = client.post("/api/profile", {"display_name": "Op Person", "first_name": "Op"})
        assert r.status == 200, r.text
        assert "Op Person" in client.get("/").text
        assert client.post("/api/operations", same_production_state(h)).status == 200
        assert last_event(h, "operator_action")["data"]["actor"]["display_name"] == "Op Person"
    finally:
        h.exec("DELETE FROM web_profiles WHERE account = 'operator';")
