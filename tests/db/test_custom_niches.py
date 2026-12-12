"""Spec 027: start_niche_research() and start_niche_image() (migration 20261212000038)."""

from __future__ import annotations


def call(db, body: str, expr: str) -> dict:
    return db.tx_json(body, f"SELECT {expr} AS r")[0]["r"]


def research(db, name: str, body: str = "") -> dict:
    return call(db, body, f"start_niche_research('{name}', 'x1')")


RUNNING = """SELECT log_event('info', 'niche_discovery_started', NULL, NULL, NULL, 't',
                              jsonb_build_object('run_key', 'busy-027'));"""


def test_research_starts_and_logs_the_typed_name(db):
    rows = db.tx_json("SELECT start_niche_research('  Deep sea animals  ', 'x1') AS r \\gset",
                      """SELECT data ->> 'niche' AS niche, data ->> 'action' AS action FROM events
                          WHERE type = 'niche_discovery_started' ORDER BY id DESC LIMIT 1""")
    assert rows == [{"niche": "Deep sea animals", "action": "research_niche"}]
    out = research(db, "Deep sea animals")
    assert out["start"] is True and out["http_status"] == 202 and out["run_key"].startswith("nd-"), out


def test_research_refusals(db):
    for name, body, status, code in [
        ("ab", "", 400, "invalid_input"),
        ("x" * 101, "", 400, "invalid_input"),
        ("fixture niche", "", 409, "name_taken"),
        ("Deep sea animals", RUNNING, 409, "discovery_running"),
    ]:
        out = research(db, name, body)
        assert (out["start"], out["http_status"], out["body"]["code"]) == (False, status, code), (name, out)


APPROVE = "UPDATE niches SET status = 'approved', approved_at = now() WHERE id = :niche;"


def image(db, body: str = "") -> dict:
    return call(db, body, "start_niche_image(:niche, 'x1')")


def test_image_starts_once_for_an_approved_niche(db):
    out = image(db, APPROVE)
    assert out["start"] is True and out["run_key"].startswith("ni-"), out
    rows = db.tx_json(APPROVE + "SELECT start_niche_image(:niche, 'x1') AS r \\gset",
                      "SELECT count(*) AS n FROM events WHERE type = 'niche_image_started' AND data ->> 'niche_id' = ':niche'")
    assert len(rows) == 1
    again = image(db, APPROVE + "SELECT start_niche_image(:niche, 'x0') AS first \\gset")
    assert again["body"]["code"] == "image_running", again


def test_image_refusals(db):
    assert image(db)["body"]["code"] == "not_approved"
    has = APPROVE + "UPDATE niches SET image_path = '/work/niches/1.png' WHERE id = :niche;"
    assert image(db, has)["body"]["code"] == "image_exists"
    missing = call(db, "", "start_niche_image(987654321, 'x1')")
    assert missing["body"]["code"] == "invalid_input"
