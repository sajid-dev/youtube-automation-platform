"""Migration 20261206000017: pgvector topic embeddings, the embedding capability and its setting."""

from __future__ import annotations


def one(db, body: str, query: str):
    rows = db.tx_json(body, query)
    assert len(rows) == 1, rows
    return rows[0]


def vec(*head: float) -> str:
    values = list(head) + [0.0] * (1024 - len(head))
    return "'[" + ",".join(str(v) for v in values) + "]'::vector"


def test_pgvector_is_installed_and_topics_take_1024_dimensions(db):
    out = one(db, "", """SELECT (SELECT extversion FROM pg_extension WHERE extname = 'vector') AS version,
        (SELECT format_type(atttypid, atttypmod) FROM pg_attribute WHERE attrelid = 'topics'::regclass AND attname = 'embedding') AS type,
        (SELECT count(*) FROM pg_indexes WHERE indexname = 'topics_embedding_hnsw') AS index""")
    assert out == {"version": "0.8.7", "type": "vector(1024)", "index": 1}
    db.expect_error("INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status, embedding) "
                    "VALUES (:ch, 'a', 't', 's', 't', 'candidate', '[1,2,3]');", "expected 1024 dimensions")


def test_nearest_topic_by_meaning(db):
    body = f"""INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status, embedding)
    VALUES (:ch, 'a', 'Near', 's', 'near', 'used', {vec(1, 0.1)}), (:ch, 'a', 'Far', 's', 'far', 'used', {vec(0, 1)});"""
    out = one(db, body, f"""SELECT title, round((1 - (embedding <=> {vec(1, 0)}))::numeric, 3)::float AS sim FROM topics
        WHERE channel_id = :ch ORDER BY embedding <=> {vec(1, 0)} LIMIT 1""")
    assert out["title"] == "Near" and out["sim"] > 0.99


def test_embedding_capability_unit_and_setting(db):
    out = one(db, "", """SELECT setting('semantic_similarity_threshold') AS threshold,
        (SELECT count(*) FROM provider_configs WHERE capability = 'embedding' AND provider IN ('mock', 'voyage', 'openai')) AS configs,
        (SELECT jsonb_build_object('model', model, 'params', params, 'active', is_active) FROM provider_configs
          WHERE capability = 'embedding' AND provider = 'openai' AND channel_id IS NULL) AS openai,
        budget_price('mock', 'mock', '{"embed_mtok": 2}', current_date) AS mock_price""")
    assert out == {"threshold": 0.88, "configs": 3, "mock_price": 0,
                   "openai": {"model": "set-at-setup", "params": {"output_dimension": 1024}, "active": False}}
    db.expect_error("UPDATE settings SET value = '1.5' WHERE key = 'semantic_similarity_threshold';", "settings_embedding_values")
