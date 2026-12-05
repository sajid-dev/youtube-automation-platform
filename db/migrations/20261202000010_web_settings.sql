-- migrate:up
-- Web application settings (data-model.md `settings.web_base_url`, task T114).
-- web_base_url: browser address of the web application, used to build review links in notifications.
-- An http:// or https:// origin without a path or trailing slash. Not a secret; not used for access
-- control. The validator is replaced whole: the only change is the 'web_base_url' branch.

CREATE OR REPLACE FUNCTION settings_value_valid(p_key text, v jsonb) RETURNS boolean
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
    WHEN 'web_base_url' THEN
      RETURN t = 'string' AND (v #>> '{}') ~ '^https?://[^/\s]+(:[0-9]+)?$';
    ELSE
      RETURN true;
  END CASE;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;

INSERT INTO settings (key, value) VALUES ('web_base_url', '"http://localhost:3000"')
ON CONFLICT (key) DO NOTHING;

-- migrate:down
DELETE FROM settings WHERE key = 'web_base_url';

-- Validator as created by 20261202000003_config.sql.
CREATE OR REPLACE FUNCTION settings_value_valid(p_key text, v jsonb) RETURNS boolean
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
