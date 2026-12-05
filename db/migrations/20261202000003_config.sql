-- migrate:up
-- Configuration tables (data-model.md "Configuration tables").

-- Validates one settings value. Unknown keys are accepted; known keys must have the documented shape.
-- Caps are limited to the approved maximums: $10 per video, $30 per day (spec FR-1402).
CREATE FUNCTION settings_value_valid(p_key text, v jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE AS $$
DECLARE
  t text := coalesce(jsonb_typeof(v), 'missing');
BEGIN
  -- Every branch must yield true/false; the CHECK uses IS TRUE so a NULL result is a rejection.
  CASE p_key
    WHEN 'timezone' THEN
      RETURN t = 'null' OR (t = 'string' AND EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = v #>> '{}'));
    WHEN 'operator_name' THEN
      RETURN t = 'null' OR (t = 'string' AND length(v #>> '{}') BETWEEN 1 AND 100);
    WHEN 'notify_email' THEN
      RETURN t = 'null' OR (t = 'string' AND (v #>> '{}') ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$');
    WHEN 'daily_start_time' THEN
      RETURN t = 'string' AND (v #>> '{}') ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$';
    WHEN 'daily_total' THEN
      RETURN t = 'number' AND (v::numeric) = trunc(v::numeric) AND (v::numeric) BETWEEN 0 AND 20;
    WHEN 'daily_mix', 'clip_limit' THEN
      RETURN t = 'object'
        AND jsonb_typeof(v -> 'short') = 'number' AND jsonb_typeof(v -> 'long') = 'number'
        AND (v ->> 'short')::numeric >= 0 AND (v ->> 'long')::numeric >= 0
        AND (v ->> 'short')::numeric = trunc((v ->> 'short')::numeric)
        AND (v ->> 'long')::numeric = trunc((v ->> 'long')::numeric);
    WHEN 'cap_per_video_usd' THEN
      RETURN t = 'object'
        AND jsonb_typeof(v -> 'short') = 'number' AND jsonb_typeof(v -> 'long') = 'number'
        AND (v ->> 'short')::numeric > 0 AND (v ->> 'short')::numeric <= 10
        AND (v ->> 'long')::numeric > 0 AND (v ->> 'long')::numeric <= 10;
    WHEN 'estimated_cost_usd' THEN
      RETURN t = 'object'
        AND jsonb_typeof(v -> 'short') = 'number' AND jsonb_typeof(v -> 'long') = 'number'
        AND (v ->> 'short')::numeric > 0 AND (v ->> 'long')::numeric > 0;
    WHEN 'daily_cap_usd' THEN
      RETURN t = 'number' AND v::numeric > 0 AND v::numeric <= 30;
    WHEN 'niche_discovery_cap_usd' THEN
      RETURN t = 'number' AND v::numeric > 0 AND v::numeric <= 30;
    WHEN 'max_parallel_videos', 'max_attempts', 'retry_base_seconds', 'lease_minutes',
         'work_retention_days' THEN
      RETURN t = 'number' AND v::numeric = trunc(v::numeric) AND v::numeric >= 1;
    WHEN 'caption_tolerance_ms' THEN
      RETURN t = 'number' AND v::numeric >= 0;
    WHEN 'review_reminder_hours' THEN
      RETURN t = 'number' AND v::numeric > 0;
    WHEN 'topic_similarity_threshold' THEN
      RETURN t = 'number' AND v::numeric > 0 AND v::numeric <= 1;
    WHEN 'resume_budget_blocked' THEN
      RETURN t = 'boolean';
    WHEN 'duration_range_s' THEN
      RETURN t = 'object'
        AND jsonb_typeof(v -> 'short') = 'array' AND jsonb_array_length(v -> 'short') = 2
        AND jsonb_typeof(v -> 'long') = 'array' AND jsonb_array_length(v -> 'long') = 2
        AND (v -> 'short' ->> 0)::numeric > 0 AND (v -> 'short' ->> 0)::numeric < (v -> 'short' ->> 1)::numeric
        AND (v -> 'long' ->> 0)::numeric > 0 AND (v -> 'long' ->> 0)::numeric < (v -> 'long' ->> 1)::numeric;
    WHEN 'stage_workflows', 'prompt_versions' THEN
      RETURN t = 'object';
    WHEN 'integration_modes' THEN
      RETURN t = 'object'
        AND (v ->> 'drive') IN ('live', 'mock', 'mock_unavailable')
        AND (v ->> 'youtube') IN ('live', 'mock')
        AND (v ->> 'notify') IN ('email', 'record_only');
    ELSE
      RETURN true;
  END CASE;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;

CREATE TABLE settings (
  key        text PRIMARY KEY,
  value      jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT settings_value_valid CHECK (settings_value_valid(key, value) IS TRUE)
);
CREATE TRIGGER settings_updated_at BEFORE UPDATE ON settings
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Typed accessor used by functions and workflows; NULL when the key is missing.
CREATE FUNCTION setting(p_key text) RETURNS jsonb
LANGUAGE sql STABLE AS $$ SELECT value FROM settings WHERE key = p_key $$;

CREATE TABLE provider_configs (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  capability   text NOT NULL CHECK (capability IN ('llm', 'web_research', 'image', 'video_clip', 'tts')),
  route        text NOT NULL DEFAULT 'default' CHECK (route ~ '^[a-z0-9_]+$'),
  channel_id   bigint NULL,  -- FK added with the channels table
  provider     text NOT NULL CHECK (provider ~ '^[a-z0-9_-]+$'),
  model        text NOT NULL CHECK (length(model) > 0),
  params       jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(params) = 'object'),
  is_active    boolean NOT NULL,
  fallback_for bigint NULL REFERENCES provider_configs (id),
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (fallback_for IS NULL OR fallback_for <> id)
);
-- One active configuration per capability, route and channel (NULL channel = global default).
CREATE UNIQUE INDEX provider_configs_one_active
  ON provider_configs (capability, route, channel_id) NULLS NOT DISTINCT
  WHERE is_active;
CREATE TRIGGER provider_configs_updated_at BEFORE UPDATE ON provider_configs
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE provider_pricing (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider       text NOT NULL,
  model          text NOT NULL,
  unit           text NOT NULL CHECK (unit IN ('input_mtok', 'output_mtok', 'cache_read_mtok',
                   'cache_write_mtok', 'web_search_1k', 'image', 'video_second', 'tts_1k_chars')),
  usd_per_unit   numeric(10,4) NOT NULL CHECK (usd_per_unit >= 0),
  effective_from date NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, model, unit, effective_from)
);

CREATE TABLE provider_quotas (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider       text NOT NULL,
  bucket         text NOT NULL,
  method         text NOT NULL,
  unit_cost      int NOT NULL CHECK (unit_cost > 0),
  daily_limit    int NOT NULL CHECK (daily_limit > 0),
  reset_timezone text NOT NULL DEFAULT 'America/Los_Angeles',
  -- false until the Operator confirms the numbers in the Google Cloud Console (channel-onboarding runbook)
  confirmed      boolean NOT NULL DEFAULT false,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, bucket, method)
);
CREATE TRIGGER provider_quotas_updated_at BEFORE UPDATE ON provider_quotas
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE quota_usage (
  provider   text NOT NULL,
  bucket     text NOT NULL,
  usage_date date NOT NULL,
  units_used int NOT NULL DEFAULT 0 CHECK (units_used >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (provider, bucket, usage_date)
);
CREATE TRIGGER quota_usage_updated_at BEFORE UPDATE ON quota_usage
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- migrate:down
DROP TABLE IF EXISTS quota_usage;
DROP TABLE IF EXISTS provider_quotas;
DROP TABLE IF EXISTS provider_pricing;
DROP TABLE IF EXISTS provider_configs;
DROP FUNCTION IF EXISTS setting(text);
DROP TABLE IF EXISTS settings;
DROP FUNCTION IF EXISTS settings_value_valid(text, jsonb);
