"""Migration 20261207000023 (lower AI cost, FR-111, FR-112, FR-1410): research_memory(), niche
embeddings, the Sonnet 5.5 web research route and the Haiku 5.5 extract route."""

from __future__ import annotations

import json


def vec(*head: float) -> str:
    values = list(head) + [0.0] * (1024 - len(head))
    return "'[" + ",".join(str(v) for v in values) + "]'::vector"


def outputs(tag: str) -> str:
    return json.dumps({"summary": f"summary {tag}", "key_facts": [{"fact": f"fact {tag}", "source_ids": ["s1"]}],
                       "sources": [{"id": "s1", "url": f"https://example.org/{tag}", "title": tag, "domain": "example.org"}]})


def earlier(channel: str, day: str, title: str, vector: str, *, model: str = "mock", status: str = "succeeded",
            finished: str = "now()") -> str:
    """An earlier video on `channel` with a topic and a finished research stage run."""
    error = "'boom'" if status == "failed" else "NULL"
    return f"""
INSERT INTO daily_plans (plan_date, status, total_slots) VALUES ('{day}', 'planned', 3) ON CONFLICT DO NOTHING;
WITH t AS (INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status, embedding, embedding_model)
           VALUES ({channel}, 'a', '{title}', 's', lower('{title}'), 'used', {vector}, '{model}') RETURNING id),
v AS (INSERT INTO videos (channel_id, production_date, slot_number, format, topic_id)
      SELECT {channel}, '{day}', 1, 'short', t.id FROM t RETURNING id)
INSERT INTO stage_runs (video_id, stage, attempt, status, started_at, finished_at, error_code, outputs)
SELECT v.id, 'research', 1, '{status}', {finished}, {finished}, {error}, '{outputs(title)}' FROM v;"""


def current(vector: str, model: str = "mock") -> str:
    """Gives the fixture video :vid on :ch its topic."""
    return f"""
WITH t AS (INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status, embedding, embedding_model)
           VALUES (:ch, 'a', 'Current', 's', 'current', 'selected', {vector}, '{model}') RETURNING id)
UPDATE videos SET topic_id = (SELECT id FROM t) WHERE id = :vid;"""


def memory(db, body: str) -> list[dict]:
    out = db.tx(f"{body}\nSELECT research_memory(:vid);")
    return json.loads(out.splitlines()[-1])


def test_related_research_of_the_channel_is_found_most_similar_first(db):
    body = current(vec(1, 0)) + "".join([
        earlier(":ch", "2099-01-02", "Close", vec(1, 0.1)),
        earlier(":ch", "2099-01-03", "Related", vec(1, 0.8)),        # cosine 0.78
        earlier(":ch", "2099-01-04", "Unrelated", vec(1, 1.2)),      # cosine 0.64
        earlier(":other", "2099-01-05", "Other channel", vec(1, 0)),
        earlier(":ch", "2099-01-06", "Failed run", vec(1, 0), status="failed"),
        earlier(":ch", "2099-01-07", "Other model", vec(1, 0), model="voyage-3"),
        earlier(":ch", "2099-01-08", "Too old", vec(1, 0), finished="now() - interval '400 days'"),
    ])
    rows = memory(db, body)
    assert [r["title"] for r in rows] == ["Close", "Related"], rows
    assert rows[0]["similarity"] > 0.99 and 0.75 <= rows[1]["similarity"] < 0.8
    assert rows[0]["summary"] == "summary Close"
    assert rows[0]["key_facts"] == [{"fact": "fact Close", "source_ids": ["s1"]}]
    assert rows[0]["sources"][0]["url"] == "https://example.org/Close"


def test_at_most_three_earlier_videos(db):
    body = current(vec(1, 0)) + "".join(earlier(":ch", f"2099-02-0{i}", f"Same {i}", vec(1, 0.01 * i)) for i in range(1, 6))
    assert [r["title"] for r in memory(db, body)] == ["Same 1", "Same 2", "Same 3"]


def test_no_reuse_without_a_topic_embedding_or_for_fast_changing_niches(db):
    related = earlier(":ch", "2099-03-01", "Close", vec(1, 0.1))
    assert memory(db, related + "\nUPDATE videos SET topic_id = NULL WHERE id = :vid;") == []
    no_vector = """
WITH t AS (INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status)
           VALUES (:ch, 'a', 'Current', 's', 'current', 'selected') RETURNING id)
UPDATE videos SET topic_id = (SELECT id FROM t) WHERE id = :vid;"""
    assert memory(db, related + no_vector) == []
    fast = "\nUPDATE niches SET risk_flags = '{fast_changing}' WHERE id = :niche;"
    assert memory(db, related + current(vec(1, 0)) + fast) == []
    assert [r["title"] for r in memory(db, related + current(vec(1, 0)))] == ["Close"]


def test_cheaper_routes_are_configured_and_priced(db):
    rows = db.tx_json("", """
        SELECT capability, route, model, params, is_active,
               budget_price(provider, model, CASE WHEN capability = 'web_research'
                 THEN '{"input_mtok": 1, "output_mtok": 1, "web_search_1k": 1}'::jsonb
                 ELSE '{"input_mtok": 1, "output_mtok": 1}'::jsonb END, current_date)::float AS price
          FROM provider_configs
         WHERE provider = 'anthropic' AND channel_id IS NULL
           AND ((capability = 'web_research' AND route = 'default') OR (capability = 'llm' AND route = 'extract'))
         ORDER BY capability""")
    assert rows == [
        {"capability": "llm", "route": "extract", "model": "claude-haiku-5-5", "params": {"effort": "low", "max_tokens": 8000},
         "is_active": False, "price": 0.6},
        {"capability": "web_research", "route": "default", "model": "claude-sonnet-5-5", "params": {"effort": "medium", "max_uses": 5},
         "is_active": False, "price": 22.0},
    ], rows
    out = db.tx_json("", "SELECT setting('prompt_versions') ->> 'research/notes' AS v, "
                         "(SELECT format_type(atttypid, atttypmod) FROM pg_attribute WHERE attrelid = 'niches'::regclass "
                         "AND attname = 'embedding') AS niche_vector")
    assert out == [{"v": "2", "niche_vector": "vector(1024)"}]
