"""T043/T044/T045/T047: main-niche-discovery (mock web research, YouTube statistics and evaluation
fixtures) and the human approval that gates a niche (contracts/review-webhooks.md; spec US1).

The fixtures describe three candidates: two have enough evidence and are saved as recommended, the
third ('Space facts for beginners') has two evidence sources and is dropped. Niches with the fixture
names from earlier runs are renamed first so each test run saves fresh rows.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid

import pytest

from tests.e2e.conftest import N8N, assert_error, youtube_limit

DISCOVERY = "MainNicheDiscovr"
SAVED = {"Everyday food science", "History of everyday objects"}
SCORES = {"demand", "competition", "opportunity", "feasibility", "monetization"}


def ui(stack, path: str, body: dict) -> tuple[int, dict | None]:
    req = urllib.request.Request(f"{N8N}/webhook/ui/{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Ytauto-Key": stack.env["WEB_N8N_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            status, text = resp.status, resp.read().decode()
    except urllib.error.HTTPError as err:
        status, text = err.code, err.read().decode()
    try:
        return status, json.loads(text)
    except json.JSONDecodeError:
        return status, None


def fresh_names(h) -> None:
    tag = uuid.uuid4().hex[:6]
    names = ", ".join(f"'{n}'" for n in SAVED)
    h.exec(f"UPDATE niches SET name = name || ' (earlier {tag})' WHERE name IN ({names});")


@pytest.fixture(scope="module")
def run(h) -> dict:
    fresh_names(h)
    key = f"e2e-nd-{uuid.uuid4().hex[:8]}"
    out = h.one(DISCOVERY, {"run_key": key})
    return {"key": key, "out": out}


def test_discovery_saves_ranked_evidenced_recommendations(h, run):
    out = run["out"]
    assert out["ok"] is True and out["error"] is None, out
    assert {n["name"] if isinstance(n, dict) else n for n in out["saved"]} == SAVED, out
    assert out["dropped"] == [{"name": "Space facts for beginners", "reason": "only 2 evidence sources"}]
    rows = h.q(f"""SELECT n.name, n.status::text, n.scores, n.overall_score::float AS overall, n.content_pillars,
                          n.example_topics, n.discovery_run_key, n.channel_name_suggestions, n.channel_name,
                          (SELECT count(*) FROM niche_evidence e WHERE e.niche_id = n.id) AS evidence
                     FROM niches n WHERE n.discovery_run_key = '{run['key']}' ORDER BY n.overall_score DESC""")
    assert {r["name"] for r in rows} == SAVED
    for r in rows:
        assert r["status"] == "recommended"
        assert set(r["scores"]) == SCORES
        assert all(isinstance(s["score"], (int, float)) and s["rationale"] for s in r["scores"].values())
        assert 0 <= r["overall"] <= 10
        assert 3 <= len(r["content_pillars"]) <= 7 and all(p["key"] and p["name"] for p in r["content_pillars"])
        assert len(r["example_topics"]) >= 3
        assert r["evidence"] >= 3
        # FR-209: discovery suggests channel names; the Operator chooses one when approving
        assert 3 <= len(r["channel_name_suggestions"]) <= 5 and r["channel_name"] is None
    assert [r["overall"] for r in rows] == sorted((r["overall"] for r in rows), reverse=True)


def test_discovery_logs_start_and_completion_once(h, run):
    events = h.q(f"SELECT type FROM events WHERE data ->> 'run_key' = '{run['key']}' ORDER BY id")
    assert [e["type"] for e in events] == ["niche_discovery_started", "niche_discovery_completed"]


def test_completion_is_notified(h, run):
    ev = h.q(f"""SELECT notified_at IS NOT NULL AS notified FROM events
                  WHERE type = 'niche_discovery_completed' AND data ->> 'run_key' = '{run['key']}'""")
    assert ev == [{"notified": True}]


def test_discovery_without_youtube_quota_is_marked_partial(h):
    day = "(now() AT TIME ZONE 'America/Los_Angeles')::date"
    buckets = ("youtube_search", "youtube_default")  # search.list and the statistics
    old = {b: h.val(f"SELECT units_used FROM quota_usage WHERE provider = 'youtube' AND bucket = '{b}' AND usage_date = {day}")
           for b in buckets}
    for b in buckets:
        full = youtube_limit(h, b)
        h.exec(f"""INSERT INTO quota_usage (provider, bucket, usage_date, units_used) VALUES ('youtube', '{b}', {day}, {full})
                   ON CONFLICT (provider, bucket, usage_date) DO UPDATE SET units_used = {full};""")
    try:
        fresh_names(h)
        out = h.one(DISCOVERY, {"run_key": f"e2e-nd-{uuid.uuid4().hex[:8]}"})
    finally:
        for b in buckets:
            h.exec(f"UPDATE quota_usage SET units_used = {old[b] or 0} WHERE provider = 'youtube' AND bucket = '{b}' "
                   f"AND usage_date = {day};")
    assert out["ok"] is True and out["partial"] is True, out


def test_evidence_urls_are_web_or_youtube(h, run):
    rows = h.q(f"""SELECT e.url, e.source_type FROM niche_evidence e JOIN niches n ON n.id = e.niche_id
                    WHERE n.discovery_run_key = '{run['key']}'""")
    assert rows and all(r["url"].startswith(("http://", "https://")) for r in rows)
    assert {r["source_type"] for r in rows} <= {"web", "youtube_video", "youtube_channel"}
    assert any(r["source_type"] == "youtube_video" for r in rows)


def test_rerun_keeps_decided_niches_unchanged(h, stack):
    """A niche already decided keeps its row when a later run finds a candidate with the same name.
    Other tests rename the fixture-named niches, so this test makes its own first run."""
    fresh_names(h)
    key = f"e2e-nd-{uuid.uuid4().hex[:8]}"
    assert h.one(DISCOVERY, {"run_key": key})["ok"] is True
    names = ", ".join(f"'{n}'" for n in SAVED)
    nid = h.val(f"SELECT min(id) FROM niches WHERE discovery_run_key = '{key}' AND name IN ({names})")
    assert nid, "the first run saved no fixture-named niche"
    status, _ = ui(stack, "decision", {"subject_type": "niche", "subject_id": nid, "decision": "approve"})
    assert status == 200
    out = h.one(DISCOVERY, {"run_key": f"e2e-nd-{uuid.uuid4().hex[:8]}"})
    assert out["ok"] is True, out
    assert h.val(f"SELECT status::text FROM niches WHERE id = {nid}") == "approved"
    assert h.val(f"SELECT discovery_run_key FROM niches WHERE id = {nid}") == key
    # FR-111: the candidate that means the same as the approved niche is not evaluated again; the
    # recommended niche of the same name is refreshed, not dropped.
    approved = h.val(f"SELECT name FROM niches WHERE id = {nid}")
    dropped = {d["name"]: d["reason"] for d in out["dropped"]}
    assert dropped.get(approved, "").startswith(f'means the same as the known niche "{approved}"'), out
    assert not (SAVED - {approved}) & set(dropped), out


def test_saved_niches_carry_a_name_embedding(h, run):
    """FR-111: saved niches keep the vector of their name for the next run's same-meaning check."""
    rows = h.q(f"""SELECT embedding IS NOT NULL AS has_vector, embedding_model FROM niches
                    WHERE discovery_run_key = '{run['key']}'""")
    assert rows and all(r["has_vector"] and r["embedding_model"] for r in rows), rows
    check = h.val(f"""SELECT data ->> 'semantic_check' FROM events
                       WHERE type = 'niche_discovery_completed' AND data ->> 'run_key' = '{run['key']}'""")
    assert check == "done"


def test_a_second_run_is_refused_while_one_is_running(h, stack, run):
    busy = f"e2e-busy-{uuid.uuid4().hex[:8]}"
    h.exec(f"""SELECT log_event('info', 'niche_discovery_started', NULL, NULL, NULL, 'test: still running',
                                jsonb_build_object('run_key', '{busy}', 'source', 'test'));""")
    try:
        out = h.one(DISCOVERY, {"run_key": f"e2e-nd-{uuid.uuid4().hex[:8]}"})
        assert_error(out, "discovery_running", retryable=True)
        status, body = ui(stack, "action", {"action": "run_niche_discovery"})
        assert status == 409 and body["code"] == "discovery_running", (status, body)
    finally:
        h.exec(f"""SELECT log_event('info', 'niche_discovery_failed', NULL, NULL, NULL, 'test: closed',
                                    jsonb_build_object('run_key', '{busy}', 'source', 'test'));""")


def test_web_action_starts_a_run_without_waiting(h, stack, run):
    status, body = ui(stack, "action", {"action": "run_niche_discovery"})
    assert status == 202 and body["ok"] is True and body["run_key"], (status, body)
    done = h.wait_for(f"""SELECT type FROM events WHERE data ->> 'run_key' = '{body['run_key']}'
                            AND type IN ('niche_discovery_completed', 'niche_discovery_failed')""", timeout=180)
    assert done[0]["type"] == "niche_discovery_completed"
    assert h.val(f"SELECT data ->> 'source' FROM events WHERE type = 'niche_discovery_started' "
                 f"AND data ->> 'run_key' = '{body['run_key']}'") == "web"


@pytest.mark.parametrize("payload", [{"count": 2}, {"count": 9}, {"language": "english!"}])
def test_discovery_validates_its_input_and_closes_the_run(h, payload):
    """A refused run is logged as failed, so it never blocks the next run as 'still running'."""
    key = f"e2e-nd-{uuid.uuid4().hex[:8]}"
    out = h.one(DISCOVERY, {"run_key": key, **payload})
    assert_error(out, "invalid_input", retryable=False)
    assert out["run_key"] == key
    events = h.q(f"SELECT type FROM events WHERE data ->> 'run_key' = '{key}' ORDER BY id")
    assert [e["type"] for e in events] == ["niche_discovery_started", "niche_discovery_failed"]


# ---- approval gates the niche -------------------------------------------------------------------
def test_unapproved_niche_cannot_be_linked_or_activated(h, stack):
    n = h.niche(approved=False)
    ch = h.channel(niche_id=n)
    status, body = ui(stack, "decision", {"subject_type": "channel_link", "subject_id": ch["id"], "decision": "approve"})
    assert status == 422 and body["code"] == "niche_not_approved", (status, body)
    with pytest.raises(AssertionError, match="channel_activation_refused"):
        h.exec(f"UPDATE channels SET status = 'active' WHERE id = {ch['id']};")


def test_approval_records_reviewer_and_time(h, stack):
    n = h.niche(approved=False)
    status, body = ui(stack, "decision", {"subject_type": "niche", "subject_id": n, "decision": "approve"})
    assert status == 200 and body["status"] == "approved", body
    row = h.q(f"""SELECT a.reviewer, a.decided_at IS NOT NULL AS decided, c.slug, a.id = {body['approval_id']} AS same,
                         n.approved_at IS NOT NULL AS approved_at
                    FROM approvals a JOIN channels c ON c.id = a.channel_id JOIN niches n ON n.id = a.niche_id
                   WHERE a.niche_id = {n}""")
    assert row == [{"reviewer": "Test Operator", "decided": True, "slug": "_global", "same": True, "approved_at": True}]


def test_rejected_niche_never_produces_content(h, stack):
    n = h.niche(approved=False)
    ch = h.channel(niche_id=n)
    status, _ = ui(stack, "decision", {"subject_type": "niche", "subject_id": n, "decision": "reject",
                                       "reason": "Not a fit for the portfolio"})
    assert status == 200
    status, body = ui(stack, "decision", {"subject_type": "channel_link", "subject_id": ch["id"], "decision": "approve"})
    assert status == 422 and body["code"] == "niche_not_approved"
    status, body = ui(stack, "action", {"action": "produce_now", "subject_id": ch["id"], "format": "short"})
    assert status == 422 and body["code"] == "channel_not_eligible"
    with pytest.raises(AssertionError, match="channel_activation_refused"):
        h.exec(f"UPDATE channels SET status = 'active' WHERE id = {ch['id']};")
    assert h.val(f"SELECT count(*) FROM videos WHERE channel_id = {ch['id']}") == 0


# ---- a typed niche and the niche image (spec 027) ------------------------------------------------
def ended(h, run_key: str, prefix: str = "niche_discovery") -> dict:
    ends = "'niche_discovery_completed', 'niche_discovery_failed'" if prefix == "niche_discovery" \
        else "'niche_image_created', 'niche_image_failed'"
    return h.wait_for(f"""SELECT type, data FROM events WHERE data ->> 'run_key' = '{run_key}'
                             AND type IN ({ends})""", timeout=180)[0]


def test_a_typed_niche_is_researched_and_saved(h, stack):
    name = f"Typed niche {uuid.uuid4().hex[:6]}"
    status, body = ui(stack, "action", {"action": "research_niche", "niche_name": name})
    assert status == 202, body
    done = ended(h, body["run_key"])
    assert done["type"] == "niche_discovery_completed" and done["data"]["saved"] == [name], done
    row = h.q(f"""SELECT status::text, advice, ai_recommends, cardinality(channel_name_suggestions) AS names
                    FROM niches WHERE name = '{name}'""")[0]
    assert row["status"] == "recommended" and row["advice"] and row["ai_recommends"] is True and row["names"] >= 3, row
    status, body = ui(stack, "action", {"action": "research_niche", "niche_name": name.upper()})
    assert status == 409 and body["code"] == "name_taken", body


def test_a_typed_niche_with_too_little_evidence_is_not_saved(h, stack):
    name = f"Thin niche {uuid.uuid4().hex[:6]}"
    with h.setting("mock_web_research", {"niche/research_one": "thin"}):
        status, body = ui(stack, "action", {"action": "research_niche", "niche_name": name})
        assert status == 202, body
        done = ended(h, body["run_key"])
    assert done["data"]["dropped"] == [{"name": name, "reason": "only 2 evidence sources"}], done
    assert h.val(f"SELECT count(*) FROM niches WHERE name = '{name}'") == 0


def approve_and_wait_for_image(h, stack) -> tuple[int, dict]:
    n = h.niche(approved=False)
    status, body = ui(stack, "decision", {"subject_type": "niche", "subject_id": n, "decision": "approve"})
    assert status == 200 and body["status"] == "approved" and body["approval_id"], body
    key = h.wait_for(f"""SELECT data ->> 'run_key' AS k FROM events
                          WHERE type = 'niche_image_started' AND data ->> 'niche_id' = '{n}'""")[0]["k"]
    return n, ended(h, key, "niche_image")


def test_approval_makes_the_image(h, stack):
    n, done = approve_and_wait_for_image(h, stack)
    assert done["type"] == "niche_image_created", done
    assert h.val(f"SELECT image_path FROM niches WHERE id = {n}") == f"/work/niches/{n}.png"
    assert h.read_work_file(f"/work/niches/{n}.png")
    status, body = ui(stack, "action", {"action": "generate_niche_image", "subject_id": n})
    assert status == 409 and body["code"] == "image_exists", body


def test_a_refused_image_leaves_the_approval_and_can_be_retried(h, stack):
    with h.setting("mock_media", {"image": "refuse"}):
        n, done = approve_and_wait_for_image(h, stack)
    assert done["type"] == "niche_image_failed" and done["data"]["error"]["code"] == "provider_refused", done
    assert h.val(f"SELECT status::text FROM niches WHERE id = {n}") == "approved"
    status, body = ui(stack, "action", {"action": "generate_niche_image", "subject_id": n})
    assert status == 202, body
    assert ended(h, body["run_key"], "niche_image")["type"] == "niche_image_created"
