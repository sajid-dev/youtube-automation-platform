"""T155: the model usage pages (FR-1412) show each run's calls with tokens and cost as stored."""

from __future__ import annotations

import re


def test_usage_page_lists_the_video_run_with_its_cost(client, db, fixture):
    html = client.get("/usage?days=7").text
    run = f"video-{fixture['video']}"
    assert f'data-run="{run}"' in html and f'href="/usage/{run}"' in html
    calls = db.run(f"SELECT count(*) FROM model_usage WHERE run_id = '{run}' AND status <> 'released'")
    row = re.search(rf'data-run="{run}".*?</tr>', html, re.S).group(0)
    assert f'<td class="num">{calls}</td>' in row and "$0.08" in row


def test_run_page_lists_each_call(client, db, fixture):
    run = f"video-{fixture['video']}"
    html = client.get(f"/usage/{run}").text
    assert f'data-cost-entry="{fixture["cost"]}"' in html
    assert "mock-1" in html and 'data-testid="run-calls-table"' in html


def test_a_run_key_groups_calls_outside_videos(client, db, fixture):
    key = f"nd-web-{fixture['tag']}"
    db.run(f"""INSERT INTO cost_entries (budget_date, channel_id, capability, provider, model, attempt, units_actual,
                 estimated_usd, actual_usd, status, settled_at, run_key, route, step)
               SELECT budget_today(), id, 'llm', 'mock', 'mock-1', 1, '{{"input_mtok": 0.012345, "output_mtok": 0.000678}}',
                      0.05, 0.04, 'settled', now(), '{key}', 'extract', 'research/notes'
                 FROM channels WHERE slug = '_global';""")
    html = client.get(f"/usage/{key}").text
    assert "Niche discovery" in html and "research/notes" in html and "route extract" in html
    assert 'data-input-tokens="12345"' in html and 'data-output-tokens="678"' in html


def test_unknown_or_malformed_runs_are_not_found(client):
    assert client.get("/usage/nd-no-such-run").status == 404
    assert client.get("/usage/Bad%20Run").status == 404


def test_usage_ranges_reach_three_years(client):
    html = client.get("/usage?days=1095").text
    assert 'data-testid="usage-totals"' in html and ">3 years<" in html
    assert client.get("/usage?days=365&kind=video").status == 200
