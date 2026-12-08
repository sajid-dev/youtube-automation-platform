-- migrate:up
-- The daily cap has no maximum: the Operator sets it in the web application (operator request 2026-12-08;
-- constitution 1.3.0 VII). It must still be above 0, and the channel budgets still cannot exceed it.

CREATE OR REPLACE FUNCTION public.settings_value_valid(p_key text, v jsonb)
 RETURNS boolean
 LANGUAGE plpgsql
 STABLE
AS $function$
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
      RETURN t = 'number' AND v::numeric > 0;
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
$function$;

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
  n_off    integer;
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
        IF k = 'daily_cap_usd' AND (jsonb_typeof(val) <> 'number' OR val::text::numeric <= 0) THEN
          RAISE EXCEPTION 'the daily cap must be above 0';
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
      SELECT jsonb_build_object('channel_id', id, 'budget_usd', budget_usd, 'budget_period', budget_period) INTO before
        FROM channels WHERE id = (c ->> 'channel_id')::bigint AND status <> 'system';
      IF before IS NULL THEN RAISE EXCEPTION 'unknown channel'; END IF;
      IF coalesce(c ->> 'budget_period', 'day') NOT IN ('day', 'month', 'year') THEN
        RAISE EXCEPTION 'the budget period must be day, month or year';
      END IF;
      -- No budget: the period goes back to day (channels_budget_period_needs_amount).
      UPDATE channels SET budget_usd = (c ->> 'budget_usd')::numeric,
             budget_period = CASE WHEN c ->> 'budget_usd' IS NULL THEN 'day' ELSE coalesce(c ->> 'budget_period', 'day') END::budget_period
       WHERE id = (c ->> 'channel_id')::bigint;
    ELSIF kind = 'channel_voice' THEN
      SELECT jsonb_build_object('channel_id', id, 'voice_id', voice ->> 'voice_id') INTO before
        FROM channels WHERE id = (c ->> 'channel_id')::bigint AND status <> 'system';
      IF before IS NULL THEN RAISE EXCEPTION 'unknown channel'; END IF;
      -- Letters and digits only, so an API key (sk_...) pasted here by mistake is refused.
      IF c ->> 'voice_id' IS NOT NULL AND c ->> 'voice_id' !~ '^[A-Za-z0-9]{1,64}$' THEN
        RAISE EXCEPTION 'a voice ID is 1 to 64 letters and digits';
      END IF;
      -- Only the voice ID changes; the channel's other voice settings stay.
      UPDATE channels SET voice = CASE WHEN c ->> 'voice_id' IS NULL THEN voice - 'voice_id'
                                       ELSE voice || jsonb_build_object('voice_id', c ->> 'voice_id') END
       WHERE id = (c ->> 'channel_id')::bigint;
    ELSIF kind = 'provider_config' THEN
      IF c ->> 'fallback_for' IS NOT NULL THEN
        SELECT * INTO base_cfg FROM provider_configs WHERE id = (c ->> 'fallback_for')::bigint;
        IF NOT FOUND OR base_cfg.capability <> c ->> 'capability' THEN RAISE EXCEPTION 'fallback_for must name a configuration of the same capability'; END IF;
        IF (c ->> 'is_active')::boolean THEN RAISE EXCEPTION 'a fallback configuration is not active itself; save it with is_active false'; END IF;
      END IF;
      -- Turning one configuration on turns off the one it replaces (same capability, route and channel), so
      -- switching provider, e.g. images from fal.ai to ElevenLabs, is one save (FR-1405).
      IF (c ->> 'is_active')::boolean THEN
        UPDATE provider_configs SET is_active = false
         WHERE is_active AND capability = c ->> 'capability' AND route = c ->> 'route'
           AND channel_id IS NOT DISTINCT FROM (c ->> 'channel_id')::bigint
           AND id IS DISTINCT FROM (c ->> 'id')::bigint;
        GET DIAGNOSTICS n_off = ROW_COUNT;
        IF n_off > 0 THEN
          warnings := warnings || to_jsonb('The configuration that was active for this capability, route and channel is now off.'::text);
        END IF;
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
      WHEN SQLERRM = 'allocation_exceeds_daily_cap' THEN 'The channel budgets, each as its average per day (a month as 30 days, a year as 365), would exceed the daily cap.'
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
CREATE OR REPLACE FUNCTION public.settings_value_valid(p_key text, v jsonb)
 RETURNS boolean
 LANGUAGE plpgsql
 STABLE
AS $function$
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
$function$;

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
  n_off    integer;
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
      SELECT jsonb_build_object('channel_id', id, 'budget_usd', budget_usd, 'budget_period', budget_period) INTO before
        FROM channels WHERE id = (c ->> 'channel_id')::bigint AND status <> 'system';
      IF before IS NULL THEN RAISE EXCEPTION 'unknown channel'; END IF;
      IF coalesce(c ->> 'budget_period', 'day') NOT IN ('day', 'month', 'year') THEN
        RAISE EXCEPTION 'the budget period must be day, month or year';
      END IF;
      -- No budget: the period goes back to day (channels_budget_period_needs_amount).
      UPDATE channels SET budget_usd = (c ->> 'budget_usd')::numeric,
             budget_period = CASE WHEN c ->> 'budget_usd' IS NULL THEN 'day' ELSE coalesce(c ->> 'budget_period', 'day') END::budget_period
       WHERE id = (c ->> 'channel_id')::bigint;
    ELSIF kind = 'channel_voice' THEN
      SELECT jsonb_build_object('channel_id', id, 'voice_id', voice ->> 'voice_id') INTO before
        FROM channels WHERE id = (c ->> 'channel_id')::bigint AND status <> 'system';
      IF before IS NULL THEN RAISE EXCEPTION 'unknown channel'; END IF;
      -- Letters and digits only, so an API key (sk_...) pasted here by mistake is refused.
      IF c ->> 'voice_id' IS NOT NULL AND c ->> 'voice_id' !~ '^[A-Za-z0-9]{1,64}$' THEN
        RAISE EXCEPTION 'a voice ID is 1 to 64 letters and digits';
      END IF;
      -- Only the voice ID changes; the channel's other voice settings stay.
      UPDATE channels SET voice = CASE WHEN c ->> 'voice_id' IS NULL THEN voice - 'voice_id'
                                       ELSE voice || jsonb_build_object('voice_id', c ->> 'voice_id') END
       WHERE id = (c ->> 'channel_id')::bigint;
    ELSIF kind = 'provider_config' THEN
      IF c ->> 'fallback_for' IS NOT NULL THEN
        SELECT * INTO base_cfg FROM provider_configs WHERE id = (c ->> 'fallback_for')::bigint;
        IF NOT FOUND OR base_cfg.capability <> c ->> 'capability' THEN RAISE EXCEPTION 'fallback_for must name a configuration of the same capability'; END IF;
        IF (c ->> 'is_active')::boolean THEN RAISE EXCEPTION 'a fallback configuration is not active itself; save it with is_active false'; END IF;
      END IF;
      -- Turning one configuration on turns off the one it replaces (same capability, route and channel), so
      -- switching provider, e.g. images from fal.ai to ElevenLabs, is one save (FR-1405).
      IF (c ->> 'is_active')::boolean THEN
        UPDATE provider_configs SET is_active = false
         WHERE is_active AND capability = c ->> 'capability' AND route = c ->> 'route'
           AND channel_id IS NOT DISTINCT FROM (c ->> 'channel_id')::bigint
           AND id IS DISTINCT FROM (c ->> 'id')::bigint;
        GET DIAGNOSTICS n_off = ROW_COUNT;
        IF n_off > 0 THEN
          warnings := warnings || to_jsonb('The configuration that was active for this capability, route and channel is now off.'::text);
        END IF;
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
      WHEN SQLERRM = 'allocation_exceeds_daily_cap' THEN 'The channel budgets, each as its average per day (a month as 30 days, a year as 365), would exceed the daily cap.'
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
