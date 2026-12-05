"""T118: the write path to n8n and the secret boundary (FR-1703, FR-1706, AC-1703)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tests.conftest import ROOT
from tests.web.conftest import wait_web_healthy


def test_request_reaches_n8n_with_the_key(client):
    r = client.post("/api/test/echo", {"hello": "world", "n": 3})
    assert r.status == 200, r.text
    assert r.json() == {"ok": True, "echo": {"hello": "world", "n": 3}, "key_header_present": True}
    assert "x-ytauto-key" not in r.headers and "server" not in {k for k in r.headers if "n8n" in k}


def test_n8n_refuses_calls_without_the_key():
    import urllib.error
    import urllib.request
    for headers in ({}, {"X-Ytauto-Key": "0" * 64}):
        req = urllib.request.Request("http://127.0.0.1:5679/webhook/ui/echo", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", **headers})
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(req, timeout=10)
        assert err.value.code == 403


@pytest.mark.parametrize("path,body", [
    ("/api/actions", {"action": "delete_everything"}),
    ("/api/actions", {"action": "produce_now", "subject_id": 1}),
    ("/api/decisions", {"subject_type": "video", "subject_id": 1, "decision": "approve_publish_now"}),
    ("/api/settings", {"kind": "settings", "changes": {"anthropic_api_key": "sk-test"}}),
    ("/api/test/echo", ["not", "an", "object"]),
])
def test_invalid_bodies_are_refused_before_n8n(client, path, body):
    r = client.post(path, body)
    assert r.status == 400 and r.json()["code"] == "invalid_input"


def test_non_json_body_is_refused(client):
    r = client.request("POST", "/api/actions", raw=b"action=run_niche_discovery",
                       headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status == 400


def test_valid_request_without_its_workflow_maps_to_workflow_not_active(client):
    """The settings webhook (ui-settings) arrives with T126; until then the path ends at n8n's 404.
    (This used the decision webhook until T047 built it in Milestone 3.)"""
    r = client.post("/api/settings", {"kind": "settings", "changes": {"daily_total": 3}})
    assert r.status == 503 and r.json()["code"] == "workflow_not_active"


def _set_web_api_key(value: str) -> None:
    script = ('. scripts/compose.sh; set -a; . ./.env.test; set +a; . scripts/lib-credentials.sh; '
              'printf "%s\\n%s\\n" X-Ytauto-Key "$KEY" | '
              'import_credential WebApiAuthCred01 web-api-auth httpHeaderAuth name value')
    # compose.sh finds the repository from $0, so $0 must be a path inside scripts/.
    subprocess.run(["sh", "-c", script, str(ROOT / "scripts" / "test-api")], cwd=ROOT, check=True, capture_output=True, timeout=120,
                   env={**os.environ, "YTAUTO_STACK": "test", "KEY": value})


def test_wrong_key_maps_to_orchestrator_auth_failed(client, stack):
    _set_web_api_key("f" * 64)
    try:
        r = client.post("/api/test/echo", {"x": 1})
        assert r.status == 500
        assert r.json()["code"] == "orchestrator_auth_failed"
    finally:
        _set_web_api_key(stack.env["WEB_N8N_API_KEY"])
    assert client.post("/api/test/echo", {"x": 1}).status == 200


def test_n8n_stopped_maps_to_503(client, stack):
    stack.compose("stop", "n8n", timeout=120)
    try:
        r = client.post("/api/test/echo", {"x": 1})
        assert r.status == 503
        body = r.json()
        assert body["code"] == "orchestrator_unavailable" and body["retryable"] is True
    finally:
        stack.compose("start", "n8n", timeout=120)
        stack.wait_healthy(timeout=300)
        wait_web_healthy()


SECRET_KEYS = ("WEB_N8N_API_KEY", "WEB_SESSION_SECRET", "WEB_DB_PASSWORD", "WEB_OPERATOR_PASSWORD_HASH",
               "WEB_TEST_PASSWORD", "YTAUTO_DB_PASSWORD", "N8N_DB_PASSWORD", "N8N_ENCRYPTION_KEY",
               "POSTGRES_SUPERUSER_PASSWORD", "REVIEW_TEST_PASSWORD")


def _secrets(stack) -> dict[str, str]:
    return {k: stack.env[k] for k in SECRET_KEYS if len(stack.env.get(k, "")) >= 8}


def test_no_secret_in_browser_bundles(stack, tmp_path):
    dest = tmp_path / "static"
    stack.compose("cp", "web:/app/.next/static", str(dest))
    files = [p for p in Path(dest).rglob("*") if p.is_file()]
    assert files, "no static files copied"
    secrets = _secrets(stack)
    assert len(secrets) >= 8
    for f in files:
        content = f.read_bytes()
        for name, value in secrets.items():
            assert value.encode() not in content, f"{name} found in {f.relative_to(dest)}"
        assert b"NEXT_PUBLIC_" not in content


def test_no_secret_in_html_responses(client, anon, fixture, stack):
    secrets = _secrets(stack)
    pages = [anon.get("/login"), client.get("/"), client.get("/videos"), client.get(f"/videos/{fixture['video']}"),
             client.get(f"/videos/{fixture['video']}/content"), client.get("/monitor"), client.get("/topics"),
             client.get("/no-such-page")]
    for page in pages:
        for name, value in secrets.items():
            assert value not in page.text, name
