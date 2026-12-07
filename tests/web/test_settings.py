"""T126: the settings and provider pages (US8 scenario 5, FR-1405, FR-1406, FR-1707)."""

from __future__ import annotations

import uuid

import pytest

from tests.e2e.conftest import Harness


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


def test_pages_show_configuration_and_no_secret(client, stack):
    for path in ("/settings", "/settings?section=providers"):
        page = client.get(path)
        assert page.status == 200, path
        for key in ("WEB_N8N_API_KEY", "WEB_SESSION_SECRET", "WEB_DB_PASSWORD", "N8N_ENCRYPTION_KEY"):
            assert stack.env[key] not in page.text, (path, key)
    page = client.get("/settings").text
    for testid in ("setting-daily_cap_usd", "provider-configs", "prices", "quotas"):  # providers, prices and quotas are tabs
        assert f'data-testid="{testid}"' in page, testid
    assert "/settings?section=providers" in client.get("/settings/providers").headers.get("location", "")


def test_cap_above_the_maximum_is_refused_and_the_old_value_stays(h, client):
    before = h.val("SELECT value FROM settings WHERE key = 'daily_cap_usd'")
    r = client.post("/api/settings", {"kind": "settings", "changes": {"daily_cap_usd": 31}})
    assert r.status == 422 and r.json()["code"] == "settings_invalid" and "30" in r.json()["message"], r.text
    assert h.val("SELECT value FROM settings WHERE key = 'daily_cap_usd'") == before


def test_new_price_row_appears_and_is_used(h, client):
    model = f"web-{uuid.uuid4().hex[:8]}"
    r = client.post("/api/settings", {"kind": "provider_pricing", "changes": {
        "provider": "mock", "model": model, "unit": "image", "usd_per_unit": 0.2, "effective_from": "2026-01-01"}})
    assert r.status == 200 and r.json()["ok"] is True, r.text
    assert model in client.get("/settings?section=prices").text
    assert float(h.val(f"SELECT budget_price('mock', '{model}', '{{\"image\": 3}}', current_date)")) == pytest.approx(0.6)


def test_secret_fields_are_refused(client):
    r = client.post("/api/settings", {"kind": "settings", "changes": {"anthropic_api_key": "x"}})
    assert r.status == 400
