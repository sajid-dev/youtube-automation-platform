-- migrate:up
-- Channel budgets per day, month or year (Operator decision 2026-12-07, spec FR-1406, FR-1411):
-- channels.daily_budget_usd becomes budget_usd with budget_period (day, month or year; default day, so
-- existing budgets keep their meaning). The period is the calendar day, month or year of the budget day
-- (settings.timezone). budget_reserve() refuses a call when the channel's charges since the start of its
-- period plus the estimate exceed its budget; the daily cap and the per-video caps are unchanged and
-- still apply. For FR-1406 each budget counts as its average per day (a month as 30 days, a year as 365):
-- together they may not exceed the daily cap.

CREATE TYPE budget_period AS ENUM ('day', 'month', 'year');

ALTER TABLE channels RENAME COLUMN daily_budget_usd TO budget_usd;
ALTER TABLE channels RENAME CONSTRAINT channels_daily_budget_usd_check TO channels_budget_usd_check;
ALTER TABLE channels ADD COLUMN budget_period budget_period NOT NULL DEFAULT 'day',
  ADD CONSTRAINT channels_budget_period_needs_amount CHECK (budget_usd IS NOT NULL OR budget_period = 'day');

-- A channel's period charges are summed per channel over a date range.
CREATE INDEX cost_entries_channel_day ON cost_entries (channel_id, budget_date);

-- First day of the budget period that contains p_date.
CREATE FUNCTION channel_budget_start(p_period budget_period, p_date date) RETURNS date
LANGUAGE sql IMMUTABLE AS $$
  SELECT date_trunc(p_period::text, p_date)::date;
$$;

-- A budget as its average per day, for the FR-1406 comparison with the daily cap.
CREATE FUNCTION channel_budget_per_day(p_amount numeric, p_period budget_period) RETURNS numeric
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE p_period WHEN 'day' THEN p_amount WHEN 'month' THEN p_amount / 30 WHEN 'year' THEN p_amount / 365 END;
$$;

-- FR-1406: the channel budgets, each as its average per day, together never exceed the daily cap.
CREATE OR REPLACE FUNCTION check_channel_allocations() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  total numeric;
  cap   numeric := (setting('daily_cap_usd'))::text::numeric;
BEGIN
  SELECT coalesce(sum(channel_budget_per_day(budget_usd, budget_period)), 0) INTO total
    FROM channels WHERE status <> 'system';
  IF cap IS NOT NULL AND total > cap THEN
    RAISE EXCEPTION 'allocation_exceeds_daily_cap'
      USING DETAIL = format('channel budgets average %s a day, above the daily cap %s', round(total, 2), cap);
  END IF;
  RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION check_daily_cap_vs_allocations() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  total numeric;
BEGIN
  IF NEW.key = 'daily_cap_usd' THEN
    SELECT coalesce(sum(channel_budget_per_day(budget_usd, budget_period)), 0) INTO total
      FROM channels WHERE status <> 'system';
    IF total > (NEW.value)::text::numeric THEN
      RAISE EXCEPTION 'allocation_exceeds_daily_cap'
        USING DETAIL = format('channel budgets average %s a day, above the new daily cap %s', round(total, 2), NEW.value);
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

DROP TRIGGER channels_allocation_cap ON channels;
CREATE CONSTRAINT TRIGGER channels_allocation_cap
  AFTER INSERT OR UPDATE OF budget_usd, budget_period, status ON channels
  FOR EACH ROW EXECUTE FUNCTION check_channel_allocations();

CREATE OR REPLACE FUNCTION budget_reserve(p_channel_id bigint, p_video_id bigint, p_stage_run_id bigint,
                               p_capability text, p_provider text, p_model text, p_units jsonb)
RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  bdate        date := budget_today();
  est          numeric;
  d            budget_days;
  v            videos;
  video_cap    numeric;
  video_open   numeric;
  ch_alloc     numeric;
  ch_charged   numeric;
  ch_period    budget_period;
  ch_start     date;
  v_attempt    smallint := 1;
  entry_id     bigint;
BEGIN
  est := budget_price(p_provider, p_model, p_units, bdate);
  d := budget_lock_day(bdate);

  IF p_video_id IS NOT NULL THEN
    SELECT * INTO v FROM videos WHERE id = p_video_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = format('video %s does not exist', p_video_id);
    END IF;
    video_cap := (setting('cap_per_video_usd') ->> v.format::text)::numeric;
    IF video_cap IS NULL THEN
      RAISE EXCEPTION 'settings_missing' USING DETAIL = 'settings.cap_per_video_usd is not set';
    END IF;
    SELECT coalesce(sum(estimated_usd), 0) INTO video_open
      FROM cost_entries WHERE video_id = p_video_id AND status = 'reserved';
    IF v.spent_usd + video_open + est > video_cap THEN
      RAISE EXCEPTION 'budget_exceeded_video'
        USING DETAIL = format('video %s: spent %s + reserved %s + estimate %s > cap %s',
                              p_video_id, v.spent_usd, video_open, est, video_cap);
    END IF;
  END IF;

  IF d.spent_usd + d.reserved_usd + est > d.daily_cap_usd THEN
    RAISE EXCEPTION 'budget_exceeded_day'
      USING DETAIL = format('%s: spent %s + reserved %s + estimate %s > cap %s',
                            bdate, d.spent_usd, d.reserved_usd, est, d.daily_cap_usd);
  END IF;

  -- The channel budget covers its period (calendar day, month or year in the configured time zone).
  SELECT budget_usd, budget_period INTO ch_alloc, ch_period FROM channels WHERE id = p_channel_id;
  IF ch_alloc IS NOT NULL THEN
    ch_start := channel_budget_start(ch_period, bdate);
    SELECT coalesce(sum(CASE WHEN status = 'reserved' THEN estimated_usd ELSE actual_usd END), 0)
      INTO ch_charged
      FROM cost_entries WHERE channel_id = p_channel_id AND budget_date BETWEEN ch_start AND bdate;
    IF ch_charged + est > ch_alloc THEN
      RAISE EXCEPTION 'budget_exceeded_channel'
        USING DETAIL = format('channel %s: charged %s since %s + estimate %s > %s budget %s',
                              p_channel_id, ch_charged, ch_start, est, ch_period, ch_alloc);
    END IF;
  END IF;

  IF p_stage_run_id IS NOT NULL THEN
    SELECT attempt INTO v_attempt FROM stage_runs WHERE id = p_stage_run_id AND video_id IS NOT DISTINCT FROM p_video_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = 'stage run does not belong to the video';
    END IF;
  END IF;

  INSERT INTO cost_entries (budget_date, channel_id, video_id, stage_run_id, capability, provider,
                            model, attempt, units_estimated, estimated_usd, status)
  VALUES (bdate, p_channel_id, p_video_id, p_stage_run_id, p_capability, p_provider, p_model,
          v_attempt, p_units, est, 'reserved')
  RETURNING id INTO entry_id;

  UPDATE budget_days SET reserved_usd = reserved_usd + est WHERE budget_date = bdate;
  RETURN entry_id;
END;
$$;

CREATE OR REPLACE FUNCTION budget_status(p_channel_id bigint, p_video_id bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  bdate      date := budget_today();
  cap        numeric := (setting('daily_cap_usd'))::text::numeric;
  day_spent  numeric := 0;
  day_res    numeric := 0;
  v          videos;
  video_cap  numeric;
  video_res  numeric;
  ch_alloc   numeric;
  ch_charged numeric;
  ch_today   numeric;
  ch_period  budget_period;
  ch_start   date;
  result     jsonb;
BEGIN
  SELECT spent_usd, reserved_usd INTO day_spent, day_res FROM budget_days WHERE budget_date = bdate;
  day_spent := coalesce(day_spent, 0);
  day_res := coalesce(day_res, 0);
  result := jsonb_build_object(
    'budget_date', bdate, 'daily_cap_usd', cap, 'day_spent_usd', day_spent,
    'day_reserved_usd', day_res, 'day_remaining_usd', greatest(cap - day_spent - day_res, 0));

  -- Channel amounts over the channel's budget period (a channel without a budget: today).
  SELECT budget_usd, budget_period INTO ch_alloc, ch_period FROM channels WHERE id = p_channel_id;
  ch_period := coalesce(ch_period, 'day');
  ch_start := channel_budget_start(ch_period, bdate);
  SELECT coalesce(sum(CASE WHEN status = 'reserved' THEN estimated_usd ELSE actual_usd END), 0),
         coalesce(sum(CASE WHEN status = 'reserved' THEN estimated_usd ELSE actual_usd END)
                    FILTER (WHERE budget_date = bdate), 0)
    INTO ch_charged, ch_today
    FROM cost_entries WHERE channel_id = p_channel_id AND budget_date BETWEEN ch_start AND bdate;
  result := result || jsonb_build_object(
    'channel_allocation_usd', ch_alloc, 'channel_budget_period', ch_period, 'channel_period_start', ch_start,
    'channel_charged_usd', ch_charged, 'channel_charged_today_usd', ch_today,
    'channel_remaining_usd', CASE WHEN ch_alloc IS NULL THEN NULL ELSE greatest(ch_alloc - ch_charged, 0) END);

  IF p_video_id IS NOT NULL THEN
    SELECT * INTO v FROM videos WHERE id = p_video_id;
    video_cap := (setting('cap_per_video_usd') ->> v.format::text)::numeric;
    SELECT coalesce(sum(estimated_usd), 0) INTO video_res
      FROM cost_entries WHERE video_id = p_video_id AND status = 'reserved';
    result := result || jsonb_build_object(
      'video_cap_usd', video_cap, 'video_spent_usd', v.spent_usd, 'video_reserved_usd', video_res,
      'video_remaining_usd', greatest(video_cap - v.spent_usd - video_res, 0));
  END IF;
  RETURN result;
END;
$$;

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

CREATE OR REPLACE FUNCTION budget_status(p_channel_id bigint, p_video_id bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  bdate      date := budget_today();
  cap        numeric := (setting('daily_cap_usd'))::text::numeric;
  day_spent  numeric := 0;
  day_res    numeric := 0;
  v          videos;
  video_cap  numeric;
  video_res  numeric;
  ch_alloc   numeric;
  ch_charged numeric;
  result     jsonb;
BEGIN
  SELECT spent_usd, reserved_usd INTO day_spent, day_res FROM budget_days WHERE budget_date = bdate;
  day_spent := coalesce(day_spent, 0);
  day_res := coalesce(day_res, 0);
  result := jsonb_build_object(
    'budget_date', bdate, 'daily_cap_usd', cap, 'day_spent_usd', day_spent,
    'day_reserved_usd', day_res, 'day_remaining_usd', greatest(cap - day_spent - day_res, 0));

  SELECT daily_budget_usd INTO ch_alloc FROM channels WHERE id = p_channel_id;
  SELECT coalesce(sum(CASE WHEN status = 'reserved' THEN estimated_usd ELSE actual_usd END), 0)
    INTO ch_charged FROM cost_entries WHERE budget_date = bdate AND channel_id = p_channel_id;
  result := result || jsonb_build_object(
    'channel_allocation_usd', ch_alloc, 'channel_charged_usd', ch_charged,
    'channel_remaining_usd', CASE WHEN ch_alloc IS NULL THEN NULL ELSE greatest(ch_alloc - ch_charged, 0) END);

  IF p_video_id IS NOT NULL THEN
    SELECT * INTO v FROM videos WHERE id = p_video_id;
    video_cap := (setting('cap_per_video_usd') ->> v.format::text)::numeric;
    SELECT coalesce(sum(estimated_usd), 0) INTO video_res
      FROM cost_entries WHERE video_id = p_video_id AND status = 'reserved';
    result := result || jsonb_build_object(
      'video_cap_usd', video_cap, 'video_spent_usd', v.spent_usd, 'video_reserved_usd', video_res,
      'video_remaining_usd', greatest(video_cap - v.spent_usd - video_res, 0));
  END IF;
  RETURN result;
END;
$$;

CREATE OR REPLACE FUNCTION budget_reserve(p_channel_id bigint, p_video_id bigint, p_stage_run_id bigint,
                               p_capability text, p_provider text, p_model text, p_units jsonb)
RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  bdate        date := budget_today();
  est          numeric;
  d            budget_days;
  v            videos;
  video_cap    numeric;
  video_open   numeric;
  ch_alloc     numeric;
  ch_charged   numeric;
  v_attempt    smallint := 1;
  entry_id     bigint;
BEGIN
  est := budget_price(p_provider, p_model, p_units, bdate);
  d := budget_lock_day(bdate);

  IF p_video_id IS NOT NULL THEN
    SELECT * INTO v FROM videos WHERE id = p_video_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = format('video %s does not exist', p_video_id);
    END IF;
    video_cap := (setting('cap_per_video_usd') ->> v.format::text)::numeric;
    IF video_cap IS NULL THEN
      RAISE EXCEPTION 'settings_missing' USING DETAIL = 'settings.cap_per_video_usd is not set';
    END IF;
    SELECT coalesce(sum(estimated_usd), 0) INTO video_open
      FROM cost_entries WHERE video_id = p_video_id AND status = 'reserved';
    IF v.spent_usd + video_open + est > video_cap THEN
      RAISE EXCEPTION 'budget_exceeded_video'
        USING DETAIL = format('video %s: spent %s + reserved %s + estimate %s > cap %s',
                              p_video_id, v.spent_usd, video_open, est, video_cap);
    END IF;
  END IF;

  IF d.spent_usd + d.reserved_usd + est > d.daily_cap_usd THEN
    RAISE EXCEPTION 'budget_exceeded_day'
      USING DETAIL = format('%s: spent %s + reserved %s + estimate %s > cap %s',
                            bdate, d.spent_usd, d.reserved_usd, est, d.daily_cap_usd);
  END IF;

  SELECT daily_budget_usd INTO ch_alloc FROM channels WHERE id = p_channel_id;
  IF ch_alloc IS NOT NULL THEN
    SELECT coalesce(sum(CASE WHEN status = 'reserved' THEN estimated_usd ELSE actual_usd END), 0)
      INTO ch_charged
      FROM cost_entries WHERE budget_date = bdate AND channel_id = p_channel_id;
    IF ch_charged + est > ch_alloc THEN
      RAISE EXCEPTION 'budget_exceeded_channel'
        USING DETAIL = format('channel %s: charged %s + estimate %s > allocation %s',
                              p_channel_id, ch_charged, est, ch_alloc);
    END IF;
  END IF;

  IF p_stage_run_id IS NOT NULL THEN
    SELECT attempt INTO v_attempt FROM stage_runs WHERE id = p_stage_run_id AND video_id IS NOT DISTINCT FROM p_video_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = 'stage run does not belong to the video';
    END IF;
  END IF;

  INSERT INTO cost_entries (budget_date, channel_id, video_id, stage_run_id, capability, provider,
                            model, attempt, units_estimated, estimated_usd, status)
  VALUES (bdate, p_channel_id, p_video_id, p_stage_run_id, p_capability, p_provider, p_model,
          v_attempt, p_units, est, 'reserved')
  RETURNING id INTO entry_id;

  UPDATE budget_days SET reserved_usd = reserved_usd + est WHERE budget_date = bdate;
  RETURN entry_id;
END;
$$;

CREATE OR REPLACE FUNCTION check_channel_allocations() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  total numeric;
  cap   numeric := (setting('daily_cap_usd'))::text::numeric;
BEGIN
  SELECT coalesce(sum(daily_budget_usd), 0) INTO total
    FROM channels WHERE status <> 'system';
  IF cap IS NOT NULL AND total > cap THEN
    RAISE EXCEPTION 'allocation_exceeds_daily_cap'
      USING DETAIL = format('channel allocations %s exceed the daily cap %s', total, cap);
  END IF;
  RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION check_daily_cap_vs_allocations() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  total numeric;
BEGIN
  IF NEW.key = 'daily_cap_usd' THEN
    SELECT coalesce(sum(daily_budget_usd), 0) INTO total FROM channels WHERE status <> 'system';
    IF total > (NEW.value)::text::numeric THEN
      RAISE EXCEPTION 'allocation_exceeds_daily_cap'
        USING DETAIL = format('channel allocations %s exceed the new daily cap %s', total, NEW.value);
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

DROP TRIGGER channels_allocation_cap ON channels;
DROP FUNCTION IF EXISTS channel_budget_per_day(numeric, budget_period);
DROP FUNCTION IF EXISTS channel_budget_start(budget_period, date);
DROP INDEX IF EXISTS cost_entries_channel_day;
UPDATE channels SET budget_usd = NULL WHERE budget_period <> 'day';
ALTER TABLE channels DROP CONSTRAINT channels_budget_period_needs_amount, DROP COLUMN budget_period;
ALTER TABLE channels RENAME CONSTRAINT channels_budget_usd_check TO channels_daily_budget_usd_check;
ALTER TABLE channels RENAME COLUMN budget_usd TO daily_budget_usd;
DROP TYPE budget_period;
CREATE CONSTRAINT TRIGGER channels_allocation_cap
  AFTER INSERT OR UPDATE OF daily_budget_usd, status ON channels
  FOR EACH ROW EXECUTE FUNCTION check_channel_allocations();
