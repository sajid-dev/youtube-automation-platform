-- migrate:up
-- Lower AI cost (Operator decision 2026-12-07, spec FR-111, FR-112, FR-1410):
-- * web research runs on Claude Sonnet 5.5 (search results are read as input tokens, the largest cost);
-- * extraction (notes -> JSON) has its own llm route `extract` on Claude Haiku 5.5 with low effort and a
--   smaller output reservation;
-- * a video's research reuses earlier research of its channel on a topic of similar meaning (pgvector,
--   research_memory()) and then searches less;
-- * niches carry an embedding of their name, so discovery drops candidates that mean the same as a known niche.

-- Prices (USD per unit, Anthropic list prices). Haiku 5.5 cache prices are not listed here: these calls
-- set no cache breakpoint, and a reported unit without a price is recorded at its estimate with a warning.
INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from) VALUES
  ('anthropic', 'claude-sonnet-5-5', 'input_mtok',       2.00,  DATE '2026-01-01'),
  ('anthropic', 'claude-sonnet-5-5', 'output_mtok',      10.00, DATE '2026-01-01'),
  ('anthropic', 'claude-sonnet-5-5', 'cache_read_mtok',  0.10,  DATE '2026-01-01'),
  ('anthropic', 'claude-sonnet-5-5', 'cache_write_mtok', 2.50,  DATE '2026-01-01'),
  ('anthropic', 'claude-sonnet-5-5', 'web_search_1k',    10.00, DATE '2026-01-01'),
  ('anthropic', 'claude-haiku-5-5',  'input_mtok',       0.10,  DATE '2026-01-01'),
  ('anthropic', 'claude-haiku-5-5',  'output_mtok',      0.50,  DATE '2026-01-01')
ON CONFLICT DO NOTHING;

UPDATE provider_configs SET model = 'claude-sonnet-5-5'
 WHERE capability = 'web_research' AND route = 'default' AND provider = 'anthropic' AND channel_id IS NULL
   AND model = 'claude-opus-5-5';

INSERT INTO provider_configs (capability, route, provider, model, params, is_active)
SELECT 'llm', 'extract', 'anthropic', 'claude-haiku-5-5', '{"effort": "low", "max_tokens": 8000}'::jsonb, true
 WHERE NOT EXISTS (SELECT 1 FROM provider_configs WHERE capability = 'llm' AND route = 'extract' AND channel_id IS NULL);

-- Niche name embeddings (same model rule as topics: only vectors of one model are compared).
ALTER TABLE niches ADD COLUMN embedding vector(1024) NULL, ADD COLUMN embedding_model text NULL;

-- Earlier research a video can reuse: succeeded research stage runs of the same channel (one channel per
-- niche) in the last 365 days whose topic means about the same as this video's topic (cosine similarity of
-- the topic embeddings >= 0.75, same embedding model), at most 3, most similar first. None when the topic
-- has no embedding (no active embedding provider) or the niche is flagged fast_changing.
-- Returns [{video_id, title, similarity, summary, key_facts, sources}] with the earlier run's outputs.
CREATE FUNCTION research_memory(p_video bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  WITH me AS (
    SELECT v.id, v.channel_id, t.embedding, t.embedding_model
      FROM videos v JOIN topics t ON t.id = v.topic_id
      JOIN channels c ON c.id = v.channel_id LEFT JOIN niches n ON n.id = c.niche_id
     WHERE v.id = p_video AND t.embedding IS NOT NULL AND NOT ('fast_changing' = ANY (coalesce(n.risk_flags, '{}')))),
  hits AS (
    SELECT DISTINCT ON (ov.id) ov.id AS video_id, ot.title, 1 - (ot.embedding <=> me.embedding) AS similarity, sr.outputs
      FROM me JOIN videos ov ON ov.channel_id = me.channel_id AND ov.id <> me.id
      JOIN topics ot ON ot.id = ov.topic_id AND ot.embedding IS NOT NULL AND ot.embedding_model = me.embedding_model
      JOIN stage_runs sr ON sr.video_id = ov.id AND sr.stage = 'research' AND sr.status = 'succeeded'
     WHERE sr.finished_at > now() - interval '365 days' AND 1 - (ot.embedding <=> me.embedding) >= 0.75
     ORDER BY ov.id, sr.finished_at DESC),
  top AS (SELECT * FROM hits ORDER BY similarity DESC, video_id DESC LIMIT 3)
  SELECT coalesce(jsonb_agg(jsonb_build_object('video_id', video_id, 'title', title, 'similarity', round(similarity::numeric, 3),
           'summary', outputs ->> 'summary', 'key_facts', coalesce(outputs -> 'key_facts', '[]'),
           'sources', coalesce(outputs -> 'sources', '[]')) ORDER BY similarity DESC, video_id DESC), '[]')
    FROM top;
$$;

UPDATE settings SET value = value || '{"research/notes": 2}'::jsonb WHERE key = 'prompt_versions';

-- migrate:down
UPDATE settings SET value = value || '{"research/notes": 1}'::jsonb WHERE key = 'prompt_versions';
DROP FUNCTION IF EXISTS research_memory(bigint);
ALTER TABLE niches DROP COLUMN IF EXISTS embedding, DROP COLUMN IF EXISTS embedding_model;
DELETE FROM provider_configs WHERE capability = 'llm' AND route = 'extract' AND provider = 'anthropic' AND channel_id IS NULL;
UPDATE provider_configs SET model = 'claude-opus-5-5'
 WHERE capability = 'web_research' AND route = 'default' AND provider = 'anthropic' AND channel_id IS NULL
   AND model = 'claude-sonnet-5-5';
DELETE FROM provider_pricing WHERE provider = 'anthropic' AND model IN ('claude-sonnet-5-5', 'claude-haiku-5-5')
   AND effective_from = DATE '2026-01-01';
