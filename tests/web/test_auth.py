"""T117: nothing is reachable without signing in (FR-1701, FR-1710, AC-1701)."""

from __future__ import annotations

import pytest

from tests.web.conftest import BASE, WebClient, wait_web_healthy

PAGES = ["/", "/videos", "/videos/1", "/videos/1/content", "/monitor", "/topics", "/no-such-page"]
APIS = [("POST", "/api/actions"), ("POST", "/api/decisions"), ("POST", "/api/settings"), ("POST", "/api/logout"),
        ("POST", "/api/test/echo"), ("GET", "/api/assets/1/file")]


def test_public_endpoints(anon):
    assert anon.get("/api/health").json() == {"ok": True}
    login = anon.get("/login")
    html = login.text.lower()  # React writes autoComplete; HTML attributes are case-insensitive
    assert login.status == 200 and 'autocomplete="username"' in html and 'autocomplete="current-password"' in html


@pytest.mark.parametrize("path", PAGES)
def test_pages_redirect_to_login_without_session(anon, path):
    r = anon.get(path)
    assert r.status == 303
    assert r.headers["location"].endswith("/login?next=" + path.replace("/", "%2F"))


@pytest.mark.parametrize("method,path", APIS)
def test_apis_answer_401_without_session(anon, method, path):
    r = anon.request(method, path, {} if method == "POST" else None)
    assert r.status == 401
    assert r.json() == {"ok": False, "code": "unauthenticated", "message": "Sign in first.", "retryable": False}


def test_forged_cookie_is_rejected(anon):
    anon.cookie = "ytauto_session=Fe26.2**forged**value"
    assert anon.get("/").status == 303


def test_wrong_password_is_refused(anon):
    r = anon.login("definitely not the password")
    assert r.status == 401 and r.json()["code"] == "invalid_credentials"
    assert anon.cookie is None


def test_wrong_username_is_refused_like_a_wrong_password(anon, web_password):
    r = anon.login(web_password, username="someone-else")
    assert r.status == 401 and r.json()["message"] == "Wrong username or password." and anon.cookie is None


def test_sign_in_sets_a_protected_cookie_and_opens_pages(anon, web_password):
    r = anon.login(web_password)
    assert r.status == 204
    cookie = next(c for c in anon.set_cookies if c.startswith("ytauto_session="))
    attrs = [a.strip().lower() for a in cookie.split(";")[1:]]
    assert "httponly" in attrs and "samesite=strict" in attrs and "path=/" in attrs
    assert any(a.startswith("max-age=43") for a in attrs)
    page = anon.get("/")
    assert page.status == 200 and "Sign out" in page.text
    assert anon.get("/login").status == 303  # signed in: back to the overview


@pytest.mark.parametrize("origin", ["http://evil.example", "http://127.0.0.1:3000", None])
def test_post_from_foreign_or_missing_origin_is_refused(client, origin):
    r = client.post("/api/actions", {"action": "run_niche_discovery"}, origin=origin)
    assert r.status == 403 and r.json()["code"] == "forbidden_origin"


@pytest.mark.parametrize("path", ["/api/login", "/api/logout", "/api/actions", "/api/decisions", "/api/settings"])
def test_no_get_route_changes_state(client, path):
    assert client.get(path).status == 405


def test_sign_out_clears_and_revokes_the_session(client):
    stolen = client.cookie
    r = client.post("/api/logout")
    assert r.status == 204 and client.cookie is None
    assert client.get("/").status == 303
    replay = WebClient(cookie=stolen)
    assert replay.get("/").status == 303
    assert replay.post("/api/actions", {"action": "run_niche_discovery"}).status == 401


def test_sixth_failed_sign_in_is_throttled(stack, web_password):
    """Runs last in this module: it blocks sign-in, so the web container is restarted afterwards."""
    c = WebClient()
    try:
        for i in range(5):
            assert c.login(f"wrong password {i}").status == 401
        blocked = c.login(web_password)
        assert blocked.status == 429
        assert blocked.json()["code"] == "too_many_attempts" and int(blocked.headers["retry-after"]) > 0
        logs = stack.compose("logs", "--no-color", "--since", "5m", "web").stdout
        assert "login_failed" in logs and "wrong password" not in logs and web_password not in logs
    finally:
        stack.compose("restart", "web", timeout=120)
        wait_web_healthy()
    assert WebClient().login(web_password).status == 204
