"""pgvector topic embeddings in the test stack: cap-embed (mock provider) and the meaning check in topic
selection (research R10 update, FR-109, AC-102)."""

from __future__ import annotations

import math
import uuid

from tests.e2e.test_scheduling import advance, due_video, food_channel, runs

EMBED = "CapEmbed00000001"
# The mock LLM's first topic candidate (fixtures/llm/topic/candidates.json), as topic selection embeds it.
FIRST = ("Why bread browns: the Maillard reaction explained\n"
         "Explains the reaction between sugars and amino acids that browns bread. Shows why temperature matters.")


def embed(h, channel_id: int, *texts: str) -> list[list[float]]:
    out = h.one(EMBED, {"channel_id": channel_id, "texts": list(texts)})
    assert out["ok"] is True, out
    return out["result"]["embeddings"]


def cosine(a, b) -> float:
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def test_mock_embeddings_are_deterministic_and_comparable(h):
    ch = h.active_channel()
    a, again, close, other = embed(h, ch["id"], FIRST, FIRST, FIRST.replace("Explains", "Describes"),
                                   "Does salt really make water boil faster?")
    assert len(a) == 1024 and abs(sum(x * x for x in a) - 1) < 1e-3
    assert a == again
    assert cosine(a, close) > 0.9 > 0.3 > cosine(a, other)
    entry = h.q(f"SELECT capability, provider, status::text AS status FROM cost_entries WHERE channel_id = {ch['id']} ORDER BY id DESC LIMIT 1")[0]
    assert entry == {"capability": "embedding", "provider": "mock", "status": "settled"}


def test_no_active_provider_is_reported(h):
    ch = h.active_channel()
    h.exec("UPDATE provider_configs SET is_active = false WHERE capability = 'embedding';")
    try:
        out = h.one(EMBED, {"channel_id": ch["id"], "texts": ["x"]})
    finally:
        h.exec("UPDATE provider_configs SET is_active = true WHERE capability = 'embedding' AND provider = 'mock';")
    assert out["ok"] is False and out["error"]["code"] == "provider_not_configured"


def test_topic_with_the_same_meaning_is_rejected(h):
    ch = food_channel(h)
    [vector] = embed(h, ch["id"], FIRST)
    # Different wording (the title check alone would let it through), same meaning as the first candidate.
    h.exec(f"""INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status, embedding, embedding_model)
               VALUES ({ch['id']}, 'cooking-chemistry', 'Golden crusts {uuid.uuid4().hex[:6]}', 's', 'golden crusts', 'used',
                       '{vector}'::vector, 'mock');""")
    v = due_video(h, ch, "short")
    with h.stages(until="topic_select"):
        advance(h, v)
    out = h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {v} AND stage = 'topic_select' ORDER BY id DESC LIMIT 1")[0]["outputs"]
    assert out["semantic_check"] == "checked", (out, runs(h, v))
    reasons = {r["title"]: r["reason"] for r in out["rejected"]}
    assert "meaning similarity 1.00" in reasons["Why bread browns: the Maillard reaction explained"], reasons
    saved = h.q(f"""SELECT t.embedding IS NOT NULL AS has_vector, t.embedding_model FROM videos v JOIN topics t ON t.id = v.topic_id
                     WHERE v.id = {v}""")[0]
    assert saved == {"has_vector": True, "embedding_model": "mock"}


def test_topic_selection_runs_without_an_embedding_provider(h):
    ch = food_channel(h)
    v = due_video(h, ch, "short")
    h.exec("UPDATE provider_configs SET is_active = false WHERE capability = 'embedding';")
    try:
        with h.stages(until="topic_select"):
            advance(h, v)
    finally:
        h.exec("UPDATE provider_configs SET is_active = true WHERE capability = 'embedding' AND provider = 'mock';")
    out = h.q(f"SELECT status::text AS s, outputs FROM stage_runs WHERE video_id = {v} AND stage = 'topic_select' ORDER BY id DESC LIMIT 1")[0]
    assert out["s"] == "succeeded" and out["outputs"]["semantic_check"] == "skipped: provider_not_configured", out


def only_provider(h, provider: str, model: str, params: str) -> None:
    h.exec(f"""UPDATE provider_configs SET is_active = false WHERE capability = 'embedding';
               UPDATE provider_configs SET is_active = true, model = '{model}', params = '{params}'::jsonb
                WHERE capability = 'embedding' AND provider = '{provider}' AND channel_id IS NULL;""")


def restore_providers(h) -> None:
    h.exec("""UPDATE provider_configs SET is_active = false, model = 'set-at-setup', params = '{"output_dimension": 1024}'::jsonb
               WHERE capability = 'embedding' AND provider IN ('voyage', 'openai') AND channel_id IS NULL;
              UPDATE provider_configs SET is_active = true WHERE capability = 'embedding' AND provider = 'mock';""")


def test_live_provider_settings_are_checked_before_any_call(h):
    # Every case fails in Check input, before the budget reservation and before any request leaves the stack.
    ch = h.active_channel()
    cases = [("openai", "set-at-setup", '{"output_dimension": 1024}', "set the openai embedding model"),
             ("openai", "text-embedding-ada-002", '{"output_dimension": 1024}', "text-embedding-3"),
             ("openai", "text-embedding-3-small", '{"output_dimension": 1536}', "output_dimension must be 1024"),
             ("voyage", "voyage-4", '{"output_dimension": 1024, "endpoint": "https://example.invalid/v1"}', "voyage endpoint"),
             ("voyage", "set-at-setup", '{"output_dimension": 1024}', "set the voyage embedding model")]
    before = h.q(f"SELECT count(*) AS n FROM cost_entries WHERE channel_id = {ch['id']} AND capability = 'embedding'")[0]["n"]
    try:
        for provider, model, params, message in cases:
            only_provider(h, provider, model, params)
            out = h.one(EMBED, {"channel_id": ch["id"], "texts": ["x"]})
            assert out["ok"] is False and out["error"]["code"] == "invalid_config", (provider, model, out)
            assert message in out["error"]["message"], (provider, model, out["error"])
    finally:
        restore_providers(h)
    after = h.q(f"SELECT count(*) AS n FROM cost_entries WHERE channel_id = {ch['id']} AND capability = 'embedding'")[0]["n"]
    assert after == before


def test_vectors_of_another_model_are_not_compared(h):
    # The same vector stored under another model must not count: vectors of different models are not comparable.
    ch = food_channel(h)
    [vector] = embed(h, ch["id"], FIRST)
    h.exec(f"""INSERT INTO topics (channel_id, pillar_key, title, summary, normalized_text, status, embedding, embedding_model)
               VALUES ({ch['id']}, 'cooking-chemistry', 'Golden crusts {uuid.uuid4().hex[:6]}', 's', 'golden crusts', 'used',
                       '{vector}'::vector, 'text-embedding-3-small');""")
    v = due_video(h, ch, "short")
    with h.stages(until="topic_select"):
        advance(h, v)
    out = h.q(f"SELECT outputs FROM stage_runs WHERE video_id = {v} AND stage = 'topic_select' ORDER BY id DESC LIMIT 1")[0]["outputs"]
    assert out["semantic_check"] == "checked", (out, runs(h, v))
    assert not any("meaning similarity" in r["reason"] for r in out["rejected"]), out["rejected"]
