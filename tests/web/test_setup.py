"""T146: the Setup page shows the runbooks of docs/runbooks unchanged, in order, one tab each, with
live checks that equal the database (FR-1717)."""

from __future__ import annotations

import html as htmllib
import re
from pathlib import Path

RUNBOOKS = Path(__file__).resolve().parents[2] / "docs" / "runbooks"
ORDER = ["installation", "web-app", "channel-onboarding", "provider-keys", "provider-pricing",
         "startup-shutdown", "backup-restore", "failure-recovery", "credential-rotation"]


def test_tabs_list_every_runbook_in_order(client):
    html = client.get("/setup").text
    assert re.findall(r'data-doc="([a-z-]+)" data-state=', html) == ORDER
    assert sorted(ORDER) == sorted(p.stem for p in RUNBOOKS.glob("*.md"))
    assert 'href="/setup"' in client.get("/").text  # in the sidebar


def test_every_tab_renders_its_runbook(client):
    for doc in ORDER:
        r = client.get(f"/setup?doc={doc}")
        assert r.status == 200, doc
        assert 'data-testid="runbook"' in r.text, doc  # the read-only mount of docs/runbooks is there
        title = (RUNBOOKS / f"{doc}.md").read_text().splitlines()[0].removeprefix("# ").strip()
        assert htmllib.escape(title, quote=False).replace("`", "") in r.text.replace("<code>", "").replace("</code>", ""), doc


def test_unknown_tab_opens_the_first_runbook(client):
    assert 'data-testid="setup-doc" data-doc="installation"' in client.get("/setup?doc=../../.env").text


def test_checks_equal_the_database(client, db):
    html = client.get("/setup?doc=channel-onboarding").text
    tz = db.run("SELECT setting('timezone') #>> '{}'")
    assert re.search(rf'data-check="timezone" data-state="ok".*?{re.escape(tz)}', html, re.S)
    total = db.run("SELECT count(*) FROM provider_quotas")
    confirmed = db.run("SELECT count(*) FROM provider_quotas WHERE confirmed")
    assert f"{confirmed} of {total} confirmed" in html
    services = client.get("/setup?doc=installation").text
    for check in ("db", "n8n", "renderer"):
        assert f'data-check="{check}" data-state="ok"' in services, check
