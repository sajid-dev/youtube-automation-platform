"""T046/T047: niche and review pages, and niche / channel-link decisions (contracts/web-app.md /niches,
/review; contracts/review-webhooks.md POST /webhook/ui/decision).

Each decision is made twice, once through the web application (POST /api/decisions) and once by calling
the n8n webhook directly, on two subjects set up the same way; the approvals rows, the status changes
and the events must match.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import time
import uuid

import pytest

from tests.e2e.conftest import N8N, Harness

DECISION_URL = N8N + "/webhook/ui/decision"


@pytest.fixture(scope="module")
def h(db) -> Harness:
    return Harness(db)


def n8n_decision(stack, body) -> tuple[int, dict | None]:
    req = urllib.request.Request(DECISION_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "X-Ytauto-Key": stack.env["WEB_N8N_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            status, text = resp.status, resp.read().decode()
    except urllib.error.HTTPError as err:
        status, text = err.code, err.read().decode()
    try:
        return status, json.loads(text)
    except json.JSONDecodeError:
        return status, None


def web_decision(client, body) -> tuple[int, dict]:
    r = client.post("/api/decisions", body)
    return r.status, r.json()


def recommended(h: Harness, evidence: int = 3) -> int:
    """A recommended niche with evidence (one evidence URL is http, one https)."""
    n = h.niche(approved=False)
    for i in range(evidence):
        scheme = "http" if i == 0 else "https"
        h.exec(f"""INSERT INTO niche_evidence (niche_id, url, title, source_type, metrics, retrieved_at)
                   VALUES ({n}, '{scheme}://source{i}.example.org/{uuid.uuid4().hex[:6]}', 'Source {i}',
                           '{'web' if i < 2 else 'youtube_video'}', '{{"views": {1000 * (i + 1)}}}', now());""")
    return n


def niche_state(h: Harness, n: int) -> dict:
    return h.q(f"SELECT status::text, approved_at IS NOT NULL AS has_approved_at FROM niches WHERE id = {n}")[0]


def niche_approvals(h: Harness, n: int, subject: str = "niche") -> list[dict]:
    return h.q(f"""SELECT a.subject_type::text, a.decision::text, a.reviewer, a.reason, c.slug = '_global' AS on_global,
                          a.is_void, a.decided_at IS NOT NULL AS decided
                     FROM approvals a JOIN channels c ON c.id = a.channel_id
                    WHERE a.niche_id = {n} AND a.subject_type = '{subject}' ORDER BY a.id""")


def niche_events(h: Harness, n: int) -> list[dict]:
    # data.actor: only on the change made through the web application (FR-1720; tests/web/test_actor_profile.py).
    return h.q(f"""SELECT level::text, type, data - 'approval_id' - 'subject_id' - 'niche_id' - 'n8n_execution_id' - 'actor' AS data
                     FROM events WHERE type = 'operator_action' AND (data ->> 'niche_id')::bigint = {n} ORDER BY id""")


# ---- pages -------------------------------------------------------------------------------------
def test_niche_list_shows_recommended_niches_and_filters(h, client):
    n = recommended(h)
    html = client.get("/niches").text
    assert f'data-niche-id="{n}" data-status="recommended"' in html
    assert "Run niche discovery" in html
    approved = client.get("/niches?status=approved").text
    assert f'data-niche-id="{n}"' not in approved
    statuses = set(re.findall(r'data-niche-id="\d+" data-status="(\w+)"', approved))
    assert statuses == {"approved"}


def test_niche_page_shows_scores_pillars_examples_and_evidence(h, client):
    n = recommended(h)
    html = client.get(f"/niches/{n}").text
    for key in ("demand", "competition", "opportunity", "feasibility", "monetization"):
        assert f'data-score="{key}"' in html
    assert 'data-testid="niche-pillars"' in html and "two" in html
    urls = [r["url"] for r in h.q(f"SELECT url FROM niche_evidence WHERE niche_id = {n}")]
    for url in urls:
        assert f'href="{url}"' in html
    assert f'data-decision="niche-{n}"' in html  # decision buttons while recommended
    assert client.get("/niches/999999999").status == 404
    assert client.get("/niches/abc").status == 404


def test_review_page_lists_pending_niches_links_and_videos(h, client, fixture):
    n = recommended(h)
    approved = h.niche()
    ch = h.channel(niche_id=approved)
    html = client.get("/review").text
    assert f'data-niche-id="{n}"' in html
    assert f'data-channel-id="{ch["id"]}"' in html
    assert f'data-video-id="{fixture["video2"]}"' in html  # ready_for_review
    assert f'data-channel-id="{fixture["channel"]}"' not in html.split('data-testid="review-links"')[-1]


def test_pages_require_a_session(anon):
    for path in ("/niches", "/niches/1", "/review"):
        assert anon.get(path).status == 303, path


# ---- decisions: web application == direct webhook ------------------------------------------------
def test_niche_approval_matches_the_webhook(h, client, stack):
    a, b = recommended(h), recommended(h)
    via_web = web_decision(client, {"subject_type": "niche", "subject_id": a, "decision": "approve"})
    direct = n8n_decision(stack, {"subject_type": "niche", "subject_id": b, "decision": "approve"})
    assert via_web[0] == direct[0] == 200, (via_web, direct)
    assert via_web[1]["status"] == direct[1]["status"] == "approved"
    assert niche_state(h, a) == niche_state(h, b) == {"status": "approved", "has_approved_at": True}
    assert niche_approvals(h, a) == niche_approvals(h, b) == [
        {"subject_type": "niche", "decision": "approve", "reviewer": "Test Operator", "reason": None,
         "on_global": True, "is_void": False, "decided": True}]
    assert niche_events(h, a) == niche_events(h, b) and len(niche_events(h, a)) == 1


def test_niche_rejection_needs_a_reason_and_is_recorded(h, client, stack):
    a, b = recommended(h), recommended(h)
    assert web_decision(client, {"subject_type": "niche", "subject_id": a, "decision": "reject"})[0] == 400
    assert n8n_decision(stack, {"subject_type": "niche", "subject_id": b, "decision": "reject", "reason": "x"})[0] == 400
    assert niche_state(h, a)["status"] == niche_state(h, b)["status"] == "recommended"
    body = {"decision": "reject", "reason": "Too close to an existing channel"}
    assert web_decision(client, {"subject_type": "niche", "subject_id": a, **body})[0] == 200
    assert n8n_decision(stack, {"subject_type": "niche", "subject_id": b, **body})[0] == 200
    assert niche_state(h, a) == niche_state(h, b) == {"status": "rejected", "has_approved_at": False}
    assert niche_approvals(h, a) == niche_approvals(h, b)
    assert niche_approvals(h, a)[0]["reason"] == "Too close to an existing channel"


def test_decided_niche_is_not_pending(h, client):
    n = recommended(h)
    assert web_decision(client, {"subject_type": "niche", "subject_id": n, "decision": "approve"})[0] == 200
    status, body = web_decision(client, {"subject_type": "niche", "subject_id": n, "decision": "reject",
                                         "reason": "changed my mind"})
    assert status == 409 and body["code"] == "not_pending", body
    assert niche_state(h, n)["status"] == "approved" and len(niche_approvals(h, n)) == 1


def test_link_to_an_unapproved_niche_is_refused(h, client, stack):
    a = h.channel(niche_id=recommended(h))
    b = h.channel(niche_id=recommended(h))
    via_web = web_decision(client, {"subject_type": "channel_link", "subject_id": a["id"], "decision": "approve"})
    direct = n8n_decision(stack, {"subject_type": "channel_link", "subject_id": b["id"], "decision": "approve"})
    assert via_web == direct, (via_web, direct)
    assert via_web[0] == 422 and via_web[1]["code"] == "niche_not_approved"
    assert h.val(f"SELECT count(*) FROM approvals WHERE channel_id IN ({a['id']}, {b['id']})") == 0


def test_link_approval_matches_the_webhook_and_leaves_the_channel_onboarding(h, client, stack):
    a, b = h.channel(niche_id=h.niche()), h.channel(niche_id=h.niche())
    via_web = web_decision(client, {"subject_type": "channel_link", "subject_id": a["id"], "decision": "approve"})
    direct = n8n_decision(stack, {"subject_type": "channel_link", "subject_id": b["id"], "decision": "approve"})
    assert via_web[0] == direct[0] == 200, (via_web, direct)
    rows = [h.q(f"""SELECT subject_type::text, decision::text, reviewer, channel_id = {c['id']} AS own
                     FROM approvals WHERE channel_id = {c['id']}""") for c in (a, b)]
    assert rows[0] == rows[1] == [{"subject_type": "channel_link", "decision": "approve",
                                   "reviewer": "Test Operator", "own": True}]
    assert h.val(f"SELECT status::text FROM channels WHERE id = {a['id']}") == "onboarding"
    again = web_decision(client, {"subject_type": "channel_link", "subject_id": a["id"], "decision": "approve"})
    assert again[0] == 409 and again[1]["code"] == "not_pending"


@pytest.mark.parametrize("body", [
    {"subject_type": "niche", "subject_id": 999999999, "decision": "approve"},
    {"subject_type": "channel_link", "subject_id": 999999999, "decision": "approve"},
    {"subject_type": "niche", "subject_id": 1, "decision": "maybe"},
    {"subject_type": "niche", "subject_id": 1, "decision": "approve", "extra": 1},
    {"subject_type": "niche", "subject_id": 1, "decision": "reject", "reason": "x" * 501},
])
def test_webhook_validates_decisions_itself(stack, body):
    status, answer = n8n_decision(stack, body)
    assert status == 400 and answer["code"] == "invalid_input", (status, answer)


def test_video_decisions_need_the_shown_hashes(stack):
    status, answer = n8n_decision(stack, {"subject_type": "video", "subject_id": 1,
                                          "decision": "approve_keep_private", "contains_synthetic_media": True})
    assert status == 400 and answer["code"] == "invalid_input", (status, answer)


def test_channel_without_niche_has_no_link_to_decide(h, client):
    ch = h.channel()
    status, body = web_decision(client, {"subject_type": "channel_link", "subject_id": ch["id"], "decision": "approve"})
    assert status == 400 and body["code"] == "invalid_input", body


# ---- channel names (FR-209) ----------------------------------------------------------------------
def channel_name(h: Harness, n: int) -> str | None:
    return h.val(f"SELECT channel_name FROM niches WHERE id = {n}")


def test_niche_approval_sets_the_channel_name(h, client, stack):
    tag = uuid.uuid4().hex[:6]
    a, b = recommended(h), recommended(h)
    via_web = web_decision(client, {"subject_type": "niche", "subject_id": a, "decision": "approve",
                                    "channel_name": f"  Kitchen Physics {tag} "})
    direct = n8n_decision(stack, {"subject_type": "niche", "subject_id": b, "decision": "approve",
                                  "channel_name": f"Why Food Works {tag}"})
    assert via_web[0] == direct[0] == 200, (via_web, direct)
    assert channel_name(h, a) == f"Kitchen Physics {tag}" and channel_name(h, b) == f"Why Food Works {tag}"
    assert h.val(f"SELECT data ->> 'channel_name' FROM events WHERE type = 'operator_action' "
                 f"AND data ->> 'subject_id' = '{a}'") == f"Kitchen Physics {tag}"


def test_a_taken_channel_name_refuses_the_approval(h, client):
    tag = uuid.uuid4().hex[:6]
    first, second = recommended(h), recommended(h)
    assert web_decision(client, {"subject_type": "niche", "subject_id": first, "decision": "approve",
                                 "channel_name": f"Orbit Basics {tag}"})[0] == 200
    # same slug as the first niche's name: refused, nothing recorded
    status, body = web_decision(client, {"subject_type": "niche", "subject_id": second, "decision": "approve",
                                         "channel_name": f"orbit-basics {tag}!"})
    assert status == 409 and body["code"] == "name_taken", body
    assert niche_state(h, second)["status"] == "recommended" and niche_approvals(h, second) == []


def test_channel_name_only_with_a_niche_approval(stack, h):
    n = recommended(h)
    status, body = n8n_decision(stack, {"subject_type": "niche", "subject_id": n, "decision": "reject",
                                        "reason": "not now", "channel_name": "Something"})
    assert status == 400 and body["code"] == "invalid_input", body


def test_channel_name_can_change_until_a_channel_is_registered(h, client):
    tag = uuid.uuid4().hex[:6]
    n = recommended(h)
    assert web_decision(client, {"subject_type": "niche", "subject_id": n, "decision": "approve",
                                 "channel_name": f"Starter Cosmos {tag}"})[0] == 200
    r = client.post("/api/actions", {"action": "set_channel_name", "subject_id": n, "channel_name": f"Space in a Minute {tag}"})
    assert r.status == 200 and r.json()["channel_slug"] == f"space-in-a-minute-{tag}", r.text
    assert channel_name(h, n) == f"Space in a Minute {tag}"
    assert f"Space in a Minute {tag}" in client.get(f"/niches/{n}").text
    h.channel(niche_id=n)
    r = client.post("/api/actions", {"action": "set_channel_name", "subject_id": n, "channel_name": f"Too Late {tag}"})
    assert r.status == 409 and r.json()["code"] == "channel_registered", r.text
    assert channel_name(h, n) == f"Space in a Minute {tag}"


def test_recommended_niche_page_offers_the_suggested_names(h, client):
    n = recommended(h)
    h.exec(f"UPDATE niches SET channel_name_suggestions = '{{\"Kitchen Physics\",\"Why Food Works\"}}' WHERE id = {n};")
    html = client.get(f"/niches/{n}").text
    assert 'data-testid="channel-name-suggestions"' in html and "Why Food Works" in html


def test_approved_niche_page_shows_only_the_approved_channel_name(h, client):
    """Once a name is approved the facts show it alone; the other suggestions are only in the folded change form."""
    n = recommended(h)
    tag = uuid.uuid4().hex[:6]
    h.exec(f"UPDATE niches SET channel_name_suggestions = '{{\"Kitchen Physics {tag}\",\"Why Food Works {tag}\"}}' WHERE id = {n};")
    assert web_decision(client, {"subject_type": "niche", "subject_id": n, "decision": "approve",
                                 "channel_name": f"Kitchen Physics {tag}"})[0] == 200
    html = client.get(f"/niches/{n}").text
    assert 'data-testid="channel-name-suggestions"' not in html
    assert 'data-testid="approved-channel-name"' in html and f"Kitchen Physics {tag}" in html
    assert 'data-testid="change-channel-name"' in html and 'data-testid="change-channel-name" open' not in html
    # Registering waits for the channel workflow (FR-210); Create workflow is offered.
    assert 'data-testid="register-niche-channel-disabled"' in html and 'data-testid="create-channel-workflow"' in html
    assert "/form/channel-onboarding?" not in html


# ---- the channel workflow and Force change name (FR-210) -----------------------------------------
def with_workflow(h: Harness, n: int, wf: str, slug: str) -> None:
    """What ui-channel-adapter records once n8n made and published the workflow."""
    h.exec(f"""UPDATE niches SET adapter_workflow_id = '{wf}', adapter_workflow_slug = '{slug}', adapter_created_at = now(),
                      adapter_credential_id = 'CredWeb{wf[-9:]}', adapter_credential_name = 'youtube-{slug}' WHERE id = {n};""")


def test_channel_workflow_locks_the_name_and_opens_registration(h, client):
    tag = uuid.uuid4().hex[:6]
    n = recommended(h)
    assert web_decision(client, {"subject_type": "niche", "subject_id": n, "decision": "approve",
                                 "channel_name": f"Locked Lore {tag}"})[0] == 200
    with_workflow(h, n, f"WfWeb{tag}00000", f"locked-lore-{tag}")
    html = client.get(f"/niches/{n}").text
    assert 'data-testid="workflow-created"' in html and f"WfWeb{tag}00000" in html
    assert 'data-testid="create-channel-workflow"' not in html and 'data-testid="change-channel-name"' not in html
    assert 'data-testid="force-channel-name"' in html and 'data-testid="force-channel-name-form"' in html
    # The register form opens with the niche, its name and its workflow filled in.
    assert (f"/form/channel-onboarding?niche={n}&amp;Display%20name=Locked%20Lore%20{tag}"
            f"&amp;Channel%20slug=locked-lore-{tag}&amp;Adapter%20workflow%20ID=WfWeb{tag}00000") in html
    r = client.post("/api/actions", {"action": "set_channel_name", "subject_id": n, "channel_name": f"Other Lore {tag}"})
    assert r.status == 409 and r.json()["code"] == "workflow_created", r.text
    r = client.post("/api/actions", {"action": "create_channel_workflow", "subject_id": n})
    assert r.status == 409 and r.json()["code"] == "workflow_created", r.text
    assert channel_name(h, n) == f"Locked Lore {tag}"


def test_channel_workflow_actions_are_checked_before_n8n_is_asked(h, client):
    """Refusals come from channel_workflow_plan() through ui-review-decision -> ui-channel-adapter; nothing is made."""
    n = recommended(h)
    r = client.post("/api/actions", {"action": "create_channel_workflow", "subject_id": n})
    assert r.status == 409 and r.json()["code"] == "not_approved", r.text
    r = client.post("/api/actions", {"action": "force_channel_name", "subject_id": n, "channel_name": "Anything New"})
    assert r.status == 409 and r.json()["code"] == "not_approved", r.text
    r = client.post("/api/actions", {"action": "force_channel_name", "subject_id": n})
    assert r.status == 400, r.text
    assert h.val(f"SELECT adapter_workflow_id FROM niches WHERE id = {n}") is None

# ---- more channel names on request (FR-209) ----------------------------------------------------
def name_request_event(h: Harness, run_key: str, timeout: float = 60) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = h.q(f"""SELECT type, data FROM events WHERE type IN ('niche_channel_names_suggested', 'niche_channel_names_failed')
                          AND data ->> 'run_key' = '{run_key}'""")
        if rows:
            return rows[0]
        time.sleep(1)
    return None


def test_more_channel_names_are_suggested_on_request(h, client):
    n = recommended(h)
    h.exec(f"UPDATE niches SET channel_name_suggestions = '{{\"Mock Lore Lab\"}}' WHERE id = {n};")
    r = client.post("/api/actions", {"action": "suggest_channel_names", "subject_id": n})
    assert r.status == 202 and r.json()["ok"] is True, r.text
    ev = name_request_event(h, r.json()["run_key"])
    assert ev and ev["type"] == "niche_channel_names_suggested", ev
    suggestions = h.q(f"SELECT channel_name_suggestions AS s FROM niches WHERE id = {n}")[0]["s"]
    assert "Mock Lore Lab" not in ev["data"]["added"] and len(ev["data"]["added"]) == 4  # the fixture's repeat is dropped
    assert suggestions[:4] == ev["data"]["added"] and suggestions[-1] == "Mock Lore Lab"
    assert 'data-state="done"' in client.get(f"/niches/{n}").text


def test_one_name_request_per_niche_at_a_time(h, client):
    n = recommended(h)
    h.exec(f"""SELECT log_event('info', 'niche_channel_names_started', NULL, NULL, NULL, 'test',
                                jsonb_build_object('run_key', 'cn-test-{n}', 'niche_id', {n}));""")
    r = client.post("/api/actions", {"action": "suggest_channel_names", "subject_id": n})
    assert r.status == 409 and r.json()["code"] == "names_running", r.text
    assert 'data-state="running"' in client.get(f"/niches/{n}").text


def test_names_are_not_requested_for_a_decided_niche(h, client):
    n = recommended(h)
    h.exec(f"UPDATE niches SET status = 'rejected' WHERE id = {n};")
    r = client.post("/api/actions", {"action": "suggest_channel_names", "subject_id": n})
    assert r.status == 409 and r.json()["code"] == "not_pending", r.text


def test_niche_image_needs_a_session_and_an_image(anon, client, h):
    n = h.niche()
    assert anon.get(f"/api/niches/{n}/image").status == 401
    r = client.get(f"/api/niches/{n}/image")
    assert r.status == 404 and r.json()["code"] == "not_found"
