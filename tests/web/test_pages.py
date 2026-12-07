"""T119, T123, T127: overview numbers equal the database; generated text is shown escaped."""

from __future__ import annotations

import re

from tests.web.conftest import SCRIPT_TEXT


def _value(html: str, testid: str) -> str:
    m = re.search(rf'data-testid="{testid}">([^<]*)<', html)
    assert m, testid
    return m.group(1)


def test_overview_counts_equal_direct_sql(client, db, fixture):
    html = client.get("/").text
    assert _value(html, "awaiting-review") == db.run("SELECT count(*) FROM videos WHERE status = 'ready_for_review'")
    assert _value(html, "needs-attention") == db.run(
        "SELECT count(*) FROM videos WHERE status IN ('failed', 'quality_failed', 'budget_blocked')")
    spent = float(db.run("SELECT budget_status(NULL, NULL) ->> 'day_spent_usd'"))
    assert _value(html, "day-spent") == f"${spent:.2f}"
    by_status = dict(re.findall(r'data-status="([a-z_]+)" data-count="(\d+)"', html))
    expected = dict(line.split("|") for line in db.run(
        "SELECT status, count(*) FROM videos WHERE production_date = budget_today() GROUP BY 1").splitlines())
    assert by_status == expected
    row = re.search(rf'<tr data-channel="web-{fixture["tag"]}".*?</tr>', html, re.S).group(0)  # Totals for the period
    assert 'data-testid="period-channels"' in html and "Spend by channel" not in html
    assert row.count("<td") == 8  # channel, status, spend, reached review, failed, approval rate, budget, left
    assert "Run niche discovery" not in html  # on the Niches page only (operator request 2026-12-07)
    assert 'data-testid="day-budget"' in html and 'data-testid="recent-events"' in html


def test_layout_navigation_and_headers(client):
    r = client.get("/")
    assert '<nav aria-label="Main"' in r.text and 'href="/videos"' in r.text and 'href="/monitor"' in r.text
    assert 'href="/settings"' in r.text and client.get("/settings").status == 200  # linked only once the page exists
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "'nonce-" in csp and "unsafe-inline" not in csp
    nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
    scripts = re.findall(r"<script([^>]*)>", r.text)
    assert scripts and all('src="/_next/' in s or f'nonce="{nonce}"' in s for s in scripts)
    assert "https://" not in "".join(re.findall(r'<(?:link|script)[^>]*>', r.text))


def test_not_found_page_shows_nothing_internal(client):
    r = client.get("/no-such-page")
    assert r.status == 404 and "Not found" in r.text


def test_topics_are_filtered_by_channel_and_escaped(client, fixture):
    html = client.get(f"/topics?channel={fixture['channel']}").text
    ids = {int(x) for x in re.findall(r'data-topic-id="(\d+)"', html)}
    assert {fixture["topic"], fixture["topic2"]} <= ids and fixture["topic3"] not in ids
    assert "Too similar to an earlier video" in html
    assert "&lt;b&gt;Bread&lt;/b&gt;" in html and "<script>alert(1)</script>" not in html
    other = client.get(f"/topics?channel={fixture['other']}").text
    assert {int(x) for x in re.findall(r'data-topic-id="(\d+)"', other)} == {fixture["topic3"]}


def test_content_page_renders_files_escaped(client, assets, fixture):
    html = client.get(f"/videos/{fixture['video']}/content").text
    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in html
    assert "<script>alert('x')</script>" not in html and "<img src=x" not in html
    assert "# Why bread browns" in html and SCRIPT_TEXT.splitlines()[0] in html
    assert 'href="https://example.org/maillard"' in html and "Maillard reaction &lt;i&gt;review&lt;/i&gt;" in html
    assert "javascript:alert" not in html
