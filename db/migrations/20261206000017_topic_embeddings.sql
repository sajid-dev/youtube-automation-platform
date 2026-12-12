-- migrate:up
-- Topic embeddings with pgvector (research R10 update, 2026-12-06): every topic can carry an embedding of its
-- title and summary; topic selection also rejects candidates that mean the same as a recent topic.
-- pgvector is not a trusted extension: the database superuser creates it (db/init on a new volume,
-- scripts/setup-extensions.sh on an existing one) before this migration runs.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
    RAISE EXCEPTION 'pgvector_missing'
      USING HINT = 'Run scripts/setup-extensions.sh (as the database superuser), then start the stack again.';
  END IF;
END;
$$;

-- The embedding capability and its unit (USD per million input tokens).
ALTER TABLE provider_configs DROP CONSTRAINT provider_configs_capability_check;
ALTER TABLE provider_configs ADD CONSTRAINT provider_configs_capability_check
  CHECK (capability IN ('llm', 'web_research', 'image', 'video_clip', 'tts', 'embedding'));
ALTER TABLE provider_pricing DROP CONSTRAINT provider_pricing_unit_check;
ALTER TABLE provider_pricing ADD CONSTRAINT provider_pricing_unit_check
  CHECK (unit IN ('input_mtok', 'output_mtok', 'cache_read_mtok', 'cache_write_mtok', 'web_search_1k', 'image',
                  'video_second', 'tts_1k_chars', 'embed_mtok'));

-- Embeddings are 1024-dimensional (the provider is asked for that size); the model is kept so a later model
-- change can tell old vectors apart.
ALTER TABLE topics ADD COLUMN embedding vector(1024) NULL, ADD COLUMN embedding_model text NULL;
CREATE INDEX topics_embedding_hnsw ON topics USING hnsw (embedding vector_cosine_ops) WHERE embedding IS NOT NULL;

-- Mock provider (inactive in production, activated by the test seed) and the first live provider, Voyage AI,
-- inactive until the Operator enters its key and model (docs/runbooks/provider-keys.md).
INSERT INTO provider_configs (capability, route, provider, model, params, is_active)
SELECT 'embedding', 'default', v.provider, v.model, v.params::jsonb, false
  FROM (VALUES ('mock', 'mock', '{}'), ('voyage', 'set-at-setup', '{"output_dimension": 1024}')) AS v (provider, model, params)
 WHERE NOT EXISTS (SELECT 1 FROM provider_configs p WHERE p.capability = 'embedding' AND p.provider = v.provider AND p.channel_id IS NULL);
INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
VALUES ('mock', 'mock', 'embed_mtok', 0, DATE '2026-01-01') ON CONFLICT DO NOTHING;

-- semantic_similarity_threshold: cosine similarity from which a candidate counts as the same topic; candidates
-- up to 0.08 below it are judged by the language model like near-identical titles.
CREATE FUNCTION settings_embedding_value_valid(p_key text, v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $f$
BEGIN
  IF p_key = 'semantic_similarity_threshold' THEN
    RETURN jsonb_typeof(v) = 'number' AND v::numeric BETWEEN 0.5 AND 0.99;
  END IF;
  RETURN true;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$f$;
ALTER TABLE settings ADD CONSTRAINT settings_embedding_values CHECK (settings_embedding_value_valid(key, value) IS TRUE);
INSERT INTO settings (key, value) VALUES ('semantic_similarity_threshold', '0.88') ON CONFLICT (key) DO NOTHING;

CREATE OR REPLACE FUNCTION apply_settings(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  editable CONSTANT text[] := ARRAY['timezone', 'operator_name', 'notify_email', 'daily_start_time', 'daily_total', 'daily_mix',
    'cap_per_video_usd', 'daily_cap_usd', 'estimated_cost_usd', 'max_parallel_videos', 'max_attempts', 'retry_base_seconds',
    'lease_minutes', 'duration_range_s', 'clip_limit', 'caption_tolerance_ms', 'topic_similarity_threshold',
    'review_reminder_hours', 'resume_budget_blocked', 'niche_discovery_cap_usd', 'work_retention_days', 'script_rewrite_limit',
    'image_regenerate_limit', 'voice_speed_range', 'clip_duration_s', 'clip_poll_seconds', 'render_quality',
    'render_poll_seconds', 'quality_thresholds', 'publish_poll_seconds', 'scheduler_enabled', 'web_base_url', 'min_free_disk_gb',
    'semantic_similarity_threshold'];
  kind     text := p ->> 'kind';
  c        jsonb := p -> 'changes';
  warnings jsonb := '[]';
  before   jsonb := '{}';
  k        text;
  val      jsonb;
  cfg      provider_configs;
  base_cfg provider_configs;
  why      text;
BEGIN
  IF jsonb_typeof(c) IS DISTINCT FROM 'object' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'changes must be an object.'));
  END IF;
  -- "max_tokens" is a model parameter; a token name matches only as a whole word at the end of a key.
  IF c::text ~* '"([a-z0-9_-]*(api[_-]?key|secret|password|credential)[a-z0-9_-]*|([a-z0-9_-]*[_-])?token)"\s*:' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Keys and tokens are entered only in n8n credentials.'));
  END IF;
  BEGIN
    IF kind = 'settings' THEN
      FOR k, val IN SELECT * FROM jsonb_each(c) LOOP
        IF NOT k = ANY (editable) THEN RAISE EXCEPTION '% cannot be changed here', k; END IF;
        IF k = 'timezone' AND NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = val #>> '{}') THEN
          RAISE EXCEPTION 'timezone: % is not a known timezone', val #>> '{}';
        END IF;
        IF k = 'operator_name' AND (jsonb_typeof(val) <> 'string' OR length(btrim(val #>> '{}')) NOT BETWEEN 1 AND 100) THEN
          RAISE EXCEPTION 'operator_name must be 1 to 100 characters';
        END IF;
        IF k = 'notify_email' AND (jsonb_typeof(val) <> 'string' OR val #>> '{}' !~ '^[^@\s]+@[^@\s]+$') THEN
          RAISE EXCEPTION 'notify_email must be one email address';
        END IF;
        IF k = 'daily_cap_usd' AND (jsonb_typeof(val) <> 'number' OR val::text::numeric <= 0 OR val::text::numeric > 30) THEN
          RAISE EXCEPTION 'the daily cap must be above 0 and at most 30 USD';
        END IF;
        IF k = 'cap_per_video_usd' AND NOT ((val ->> 'short')::numeric > 0 AND (val ->> 'short')::numeric <= 10
                                        AND (val ->> 'long')::numeric > 0 AND (val ->> 'long')::numeric <= 10) THEN
          RAISE EXCEPTION 'per-video caps must be above 0 and at most 10 USD';
        END IF;
        before := before || jsonb_build_object(k, setting(k));
        INSERT INTO settings (key, value) VALUES (k, val) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
        -- The open budget day takes a new cap at its next reservation (budget_lock_day, FR-1402).
        IF k = 'daily_cap_usd' AND val::text::numeric < 15 THEN
          warnings := warnings || to_jsonb('A daily cap below 15 USD is meant for test runs.'::text);
        END IF;
        IF k = 'cap_per_video_usd' AND ((val ->> 'short')::numeric < 5 OR (val ->> 'long')::numeric < 5) THEN
          warnings := warnings || to_jsonb('A per-video cap below 5 USD is meant for test runs.'::text);
        END IF;
      END LOOP;
    ELSIF kind = 'channel_allocation' THEN
      SELECT jsonb_build_object('channel_id', id, 'daily_budget_usd', daily_budget_usd) INTO before
        FROM channels WHERE id = (c ->> 'channel_id')::bigint AND status <> 'system';
      IF before IS NULL THEN RAISE EXCEPTION 'unknown channel'; END IF;
      UPDATE channels SET daily_budget_usd = (c ->> 'daily_budget_usd')::numeric WHERE id = (c ->> 'channel_id')::bigint;
    ELSIF kind = 'provider_config' THEN
      IF c ->> 'fallback_for' IS NOT NULL THEN
        SELECT * INTO base_cfg FROM provider_configs WHERE id = (c ->> 'fallback_for')::bigint;
        IF NOT FOUND OR base_cfg.capability <> c ->> 'capability' THEN RAISE EXCEPTION 'fallback_for must name a configuration of the same capability'; END IF;
        IF (c ->> 'is_active')::boolean THEN RAISE EXCEPTION 'a fallback configuration is not active itself; save it with is_active false'; END IF;
      END IF;
      IF c ->> 'id' IS NULL THEN
        INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active, fallback_for)
        VALUES (c ->> 'capability', c ->> 'route', (c ->> 'channel_id')::bigint, c ->> 'provider', c ->> 'model',
                coalesce(c -> 'params', '{}'), (c ->> 'is_active')::boolean, (c ->> 'fallback_for')::bigint);
      ELSE
        SELECT * INTO cfg FROM provider_configs WHERE id = (c ->> 'id')::bigint FOR UPDATE;
        IF NOT FOUND THEN RAISE EXCEPTION 'unknown provider configuration'; END IF;
        before := to_jsonb(cfg);
        UPDATE provider_configs SET capability = c ->> 'capability', route = c ->> 'route', channel_id = (c ->> 'channel_id')::bigint,
               provider = c ->> 'provider', model = c ->> 'model', params = coalesce(c -> 'params', '{}'),
               is_active = (c ->> 'is_active')::boolean, fallback_for = (c ->> 'fallback_for')::bigint
         WHERE id = cfg.id;
      END IF;
    ELSIF kind = 'provider_pricing' THEN
      INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
      VALUES (c ->> 'provider', c ->> 'model', c ->> 'unit', (c ->> 'usd_per_unit')::numeric, (c ->> 'effective_from')::date);
    ELSIF kind = 'provider_quota' THEN
      SELECT to_jsonb(q) INTO before FROM provider_quotas q
       WHERE provider = c ->> 'provider' AND bucket = c ->> 'bucket' AND method = c ->> 'method';
      INSERT INTO provider_quotas (provider, bucket, method, unit_cost, daily_limit, confirmed)
      VALUES (c ->> 'provider', c ->> 'bucket', c ->> 'method', (c ->> 'unit_cost')::int, (c ->> 'daily_limit')::int, (c ->> 'confirmed')::boolean)
      ON CONFLICT (provider, bucket, method) DO UPDATE
         SET unit_cost = EXCLUDED.unit_cost, daily_limit = EXCLUDED.daily_limit, confirmed = EXCLUDED.confirmed;
    ELSE
      RAISE EXCEPTION 'unknown kind of change';
    END IF;
  EXCEPTION WHEN others THEN
    -- The block is a subtransaction: every change of this request is undone.
    why := CASE
      WHEN SQLERRM = 'allocation_exceeds_daily_cap' THEN 'The channel allocations would exceed the daily cap.'
      WHEN SQLERRM LIKE '%provider_configs_one_active%' THEN 'Another configuration is already active for this capability, route and channel; deactivate it first.'
      WHEN SQLERRM LIKE '%provider_pricing%duplicate%' OR SQLERRM LIKE '%duplicate key%provider_pricing%' THEN 'A price for this provider, model, unit and date exists; prices are added with a new date.'
      ELSE SQLERRM END;
    RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'settings_invalid', left(why, 300)));
  END;
  PERFORM log_event('info', 'settings_changed', NULL, NULL, NULL, 'Settings changed: ' || kind,
                    jsonb_build_object('source', 'web', 'kind', kind, 'old', before, 'new', c, 'n8n_execution_id', p ->> 'execution_id'));
  RETURN jsonb_build_object('refuse', NULL, 'warnings', warnings);
END;
$$;

-- migrate:down
CREATE OR REPLACE FUNCTION apply_settings(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  editable CONSTANT text[] := ARRAY['timezone', 'operator_name', 'notify_email', 'daily_start_time', 'daily_total', 'daily_mix',
    'cap_per_video_usd', 'daily_cap_usd', 'estimated_cost_usd', 'max_parallel_videos', 'max_attempts', 'retry_base_seconds',
    'lease_minutes', 'duration_range_s', 'clip_limit', 'caption_tolerance_ms', 'topic_similarity_threshold',
    'review_reminder_hours', 'resume_budget_blocked', 'niche_discovery_cap_usd', 'work_retention_days', 'script_rewrite_limit',
    'image_regenerate_limit', 'voice_speed_range', 'clip_duration_s', 'clip_poll_seconds', 'render_quality',
    'render_poll_seconds', 'quality_thresholds', 'publish_poll_seconds', 'scheduler_enabled', 'web_base_url', 'min_free_disk_gb'];
  kind     text := p ->> 'kind';
  c        jsonb := p -> 'changes';
  warnings jsonb := '[]';
  before   jsonb := '{}';
  k        text;
  val      jsonb;
  cfg      provider_configs;
  base_cfg provider_configs;
  why      text;
BEGIN
  IF jsonb_typeof(c) IS DISTINCT FROM 'object' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'changes must be an object.'));
  END IF;
  -- "max_tokens" is a model parameter; a token name matches only as a whole word at the end of a key.
  IF c::text ~* '"([a-z0-9_-]*(api[_-]?key|secret|password|credential)[a-z0-9_-]*|([a-z0-9_-]*[_-])?token)"\s*:' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Keys and tokens are entered only in n8n credentials.'));
  END IF;
  BEGIN
    IF kind = 'settings' THEN
      FOR k, val IN SELECT * FROM jsonb_each(c) LOOP
        IF NOT k = ANY (editable) THEN RAISE EXCEPTION '% cannot be changed here', k; END IF;
        IF k = 'timezone' AND NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = val #>> '{}') THEN
          RAISE EXCEPTION 'timezone: % is not a known timezone', val #>> '{}';
        END IF;
        IF k = 'operator_name' AND (jsonb_typeof(val) <> 'string' OR length(btrim(val #>> '{}')) NOT BETWEEN 1 AND 100) THEN
          RAISE EXCEPTION 'operator_name must be 1 to 100 characters';
        END IF;
        IF k = 'notify_email' AND (jsonb_typeof(val) <> 'string' OR val #>> '{}' !~ '^[^@\s]+@[^@\s]+$') THEN
          RAISE EXCEPTION 'notify_email must be one email address';
        END IF;
        IF k = 'daily_cap_usd' AND (jsonb_typeof(val) <> 'number' OR val::text::numeric <= 0 OR val::text::numeric > 30) THEN
          RAISE EXCEPTION 'the daily cap must be above 0 and at most 30 USD';
        END IF;
        IF k = 'cap_per_video_usd' AND NOT ((val ->> 'short')::numeric > 0 AND (val ->> 'short')::numeric <= 10
                                        AND (val ->> 'long')::numeric > 0 AND (val ->> 'long')::numeric <= 10) THEN
          RAISE EXCEPTION 'per-video caps must be above 0 and at most 10 USD';
        END IF;
        before := before || jsonb_build_object(k, setting(k));
        INSERT INTO settings (key, value) VALUES (k, val) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
        -- The open budget day takes a new cap at its next reservation (budget_lock_day, FR-1402).
        IF k = 'daily_cap_usd' AND val::text::numeric < 15 THEN
          warnings := warnings || to_jsonb('A daily cap below 15 USD is meant for test runs.'::text);
        END IF;
        IF k = 'cap_per_video_usd' AND ((val ->> 'short')::numeric < 5 OR (val ->> 'long')::numeric < 5) THEN
          warnings := warnings || to_jsonb('A per-video cap below 5 USD is meant for test runs.'::text);
        END IF;
      END LOOP;
    ELSIF kind = 'channel_allocation' THEN
      SELECT jsonb_build_object('channel_id', id, 'daily_budget_usd', daily_budget_usd) INTO before
        FROM channels WHERE id = (c ->> 'channel_id')::bigint AND status <> 'system';
      IF before IS NULL THEN RAISE EXCEPTION 'unknown channel'; END IF;
      UPDATE channels SET daily_budget_usd = (c ->> 'daily_budget_usd')::numeric WHERE id = (c ->> 'channel_id')::bigint;
    ELSIF kind = 'provider_config' THEN
      IF c ->> 'fallback_for' IS NOT NULL THEN
        SELECT * INTO base_cfg FROM provider_configs WHERE id = (c ->> 'fallback_for')::bigint;
        IF NOT FOUND OR base_cfg.capability <> c ->> 'capability' THEN RAISE EXCEPTION 'fallback_for must name a configuration of the same capability'; END IF;
        IF (c ->> 'is_active')::boolean THEN RAISE EXCEPTION 'a fallback configuration is not active itself; save it with is_active false'; END IF;
      END IF;
      IF c ->> 'id' IS NULL THEN
        INSERT INTO provider_configs (capability, route, channel_id, provider, model, params, is_active, fallback_for)
        VALUES (c ->> 'capability', c ->> 'route', (c ->> 'channel_id')::bigint, c ->> 'provider', c ->> 'model',
                coalesce(c -> 'params', '{}'), (c ->> 'is_active')::boolean, (c ->> 'fallback_for')::bigint);
      ELSE
        SELECT * INTO cfg FROM provider_configs WHERE id = (c ->> 'id')::bigint FOR UPDATE;
        IF NOT FOUND THEN RAISE EXCEPTION 'unknown provider configuration'; END IF;
        before := to_jsonb(cfg);
        UPDATE provider_configs SET capability = c ->> 'capability', route = c ->> 'route', channel_id = (c ->> 'channel_id')::bigint,
               provider = c ->> 'provider', model = c ->> 'model', params = coalesce(c -> 'params', '{}'),
               is_active = (c ->> 'is_active')::boolean, fallback_for = (c ->> 'fallback_for')::bigint
         WHERE id = cfg.id;
      END IF;
    ELSIF kind = 'provider_pricing' THEN
      INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
      VALUES (c ->> 'provider', c ->> 'model', c ->> 'unit', (c ->> 'usd_per_unit')::numeric, (c ->> 'effective_from')::date);
    ELSIF kind = 'provider_quota' THEN
      SELECT to_jsonb(q) INTO before FROM provider_quotas q
       WHERE provider = c ->> 'provider' AND bucket = c ->> 'bucket' AND method = c ->> 'method';
      INSERT INTO provider_quotas (provider, bucket, method, unit_cost, daily_limit, confirmed)
      VALUES (c ->> 'provider', c ->> 'bucket', c ->> 'method', (c ->> 'unit_cost')::int, (c ->> 'daily_limit')::int, (c ->> 'confirmed')::boolean)
      ON CONFLICT (provider, bucket, method) DO UPDATE
         SET unit_cost = EXCLUDED.unit_cost, daily_limit = EXCLUDED.daily_limit, confirmed = EXCLUDED.confirmed;
    ELSE
      RAISE EXCEPTION 'unknown kind of change';
    END IF;
  EXCEPTION WHEN others THEN
    -- The block is a subtransaction: every change of this request is undone.
    why := CASE
      WHEN SQLERRM = 'allocation_exceeds_daily_cap' THEN 'The channel allocations would exceed the daily cap.'
      WHEN SQLERRM LIKE '%provider_configs_one_active%' THEN 'Another configuration is already active for this capability, route and channel; deactivate it first.'
      WHEN SQLERRM LIKE '%provider_pricing%duplicate%' OR SQLERRM LIKE '%duplicate key%provider_pricing%' THEN 'A price for this provider, model, unit and date exists; prices are added with a new date.'
      ELSE SQLERRM END;
    RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'settings_invalid', left(why, 300)));
  END;
  PERFORM log_event('info', 'settings_changed', NULL, NULL, NULL, 'Settings changed: ' || kind,
                    jsonb_build_object('source', 'web', 'kind', kind, 'old', before, 'new', c, 'n8n_execution_id', p ->> 'execution_id'));
  RETURN jsonb_build_object('refuse', NULL, 'warnings', warnings);
END;
$$;
DELETE FROM settings WHERE key = 'semantic_similarity_threshold';
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_embedding_values;
DROP FUNCTION IF EXISTS settings_embedding_value_valid(text, jsonb);
DELETE FROM provider_pricing WHERE unit = 'embed_mtok';
DELETE FROM provider_configs WHERE capability = 'embedding';
DROP INDEX IF EXISTS topics_embedding_hnsw;
ALTER TABLE topics DROP COLUMN IF EXISTS embedding, DROP COLUMN IF EXISTS embedding_model;
ALTER TABLE provider_pricing DROP CONSTRAINT provider_pricing_unit_check;
ALTER TABLE provider_pricing ADD CONSTRAINT provider_pricing_unit_check
  CHECK (unit IN ('input_mtok', 'output_mtok', 'cache_read_mtok', 'cache_write_mtok', 'web_search_1k', 'image',
                  'video_second', 'tts_1k_chars'));
ALTER TABLE provider_configs DROP CONSTRAINT provider_configs_capability_check;
ALTER TABLE provider_configs ADD CONSTRAINT provider_configs_capability_check
  CHECK (capability IN ('llm', 'web_research', 'image', 'video_clip', 'tts'));
-- The vector extension stays: it belongs to the database superuser.
