-- migrate:up
-- No cost cap has a maximum in code any more: each is set on the web Settings page, and one left empty is
-- 100 USD (operator request 2026-12-08). The warnings about caps below the former ranges are gone too.

-- The amount used for a cost cap the Operator has not set.
CREATE FUNCTION cap_default() RETURNS numeric LANGUAGE sql IMMUTABLE AS $$ SELECT 100::numeric $$;

-- A cost cap in USD: settings.<key> (p_format picks short or long of the per-video cap), else cap_default().
CREATE FUNCTION cap_usd(p_key text, p_format text DEFAULT NULL) RETURNS numeric LANGUAGE sql STABLE AS $$
  SELECT coalesce((CASE WHEN p_format IS NULL THEN setting(p_key) #>> '{}' ELSE setting(p_key) ->> p_format END)::numeric, cap_default())
$$;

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
      -- Either format may be left out: it then takes cap_default().
      IF t <> 'object' THEN RETURN false; END IF;
      RETURN v <> '{}'::jsonb AND (v - 'short' - 'long') = '{}'::jsonb
        AND NOT EXISTS (SELECT 1 FROM jsonb_each(v) e
                         WHERE CASE WHEN jsonb_typeof(e.value) = 'number' THEN (e.value #>> '{}')::numeric <= 0 ELSE true END);
    WHEN 'estimated_cost_usd' THEN
      RETURN t = 'object'
        AND jsonb_typeof(v -> 'short') = 'number' AND jsonb_typeof(v -> 'long') = 'number'
        AND (v ->> 'short')::numeric > 0 AND (v ->> 'long')::numeric > 0;
    WHEN 'daily_cap_usd' THEN
      RETURN t = 'number' AND v::numeric > 0;
    WHEN 'niche_discovery_cap_usd' THEN
      RETURN t = 'number' AND v::numeric > 0;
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

CREATE OR REPLACE FUNCTION public.apply_settings(p jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
AS $function$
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
        IF k IN ('daily_cap_usd', 'cap_per_video_usd', 'niche_discovery_cap_usd') THEN
          -- An empty field removes the setting: the cap is then cap_default().
          IF jsonb_typeof(val) = 'null' THEN
            before := before || jsonb_build_object(k, setting(k));
            DELETE FROM settings WHERE key = k;
            CONTINUE;
          END IF;
          IF settings_value_valid(k, val) IS NOT TRUE THEN RAISE EXCEPTION '%: a cap is an amount above 0', k; END IF;
        END IF;
        before := before || jsonb_build_object(k, setting(k));
        INSERT INTO settings (key, value) VALUES (k, val) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
        -- The open budget day takes a new cap at its next reservation (budget_lock_day, FR-1402).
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
$function$;

CREATE OR REPLACE FUNCTION public.budget_lock_day(p_date date)
 RETURNS budget_days
 LANGUAGE plpgsql
AS $function$
DECLARE
  cap numeric := cap_usd('daily_cap_usd');
  d   budget_days;
BEGIN
  INSERT INTO budget_days (budget_date, daily_cap_usd) VALUES (p_date, cap)
  ON CONFLICT (budget_date) DO NOTHING;
  SELECT * INTO d FROM budget_days WHERE budget_date = p_date FOR UPDATE;
  IF d.daily_cap_usd <> cap THEN
    UPDATE budget_days SET daily_cap_usd = cap WHERE budget_date = p_date RETURNING * INTO d;
  END IF;
  RETURN d;
END;
$function$;

CREATE OR REPLACE FUNCTION public.budget_reserve(p_channel_id bigint, p_video_id bigint, p_stage_run_id bigint, p_capability text, p_provider text, p_model text, p_units jsonb)
 RETURNS bigint
 LANGUAGE plpgsql
AS $function$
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
    video_cap := cap_usd('cap_per_video_usd', v.format::text);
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
$function$;

CREATE OR REPLACE FUNCTION public.budget_status(p_channel_id bigint, p_video_id bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE
AS $function$
DECLARE
  bdate      date := budget_today();
  cap        numeric := cap_usd('daily_cap_usd');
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
    video_cap := cap_usd('cap_per_video_usd', v.format::text);
    SELECT coalesce(sum(estimated_usd), 0) INTO video_res
      FROM cost_entries WHERE video_id = p_video_id AND status = 'reserved';
    result := result || jsonb_build_object(
      'video_cap_usd', video_cap, 'video_spent_usd', v.spent_usd, 'video_reserved_usd', video_res,
      'video_remaining_usd', greatest(video_cap - v.spent_usd - video_res, 0));
  END IF;
  RETURN result;
END;
$function$;

CREATE OR REPLACE FUNCTION public.check_channel_allocations()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE
  total numeric;
  cap   numeric := cap_usd('daily_cap_usd');
BEGIN
  SELECT coalesce(sum(channel_budget_per_day(budget_usd, budget_period)), 0) INTO total
    FROM channels WHERE status <> 'system';
  IF cap IS NOT NULL AND total > cap THEN
    RAISE EXCEPTION 'allocation_exceeds_daily_cap'
      USING DETAIL = format('channel budgets average %s a day, above the daily cap %s', round(total, 2), cap);
  END IF;
  RETURN NULL;
END;
$function$;

CREATE OR REPLACE FUNCTION public.check_daily_cap_vs_allocations()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE
  total numeric;
  cap   numeric;
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.key = 'daily_cap_usd' THEN cap := cap_default(); END IF;
  ELSIF NEW.key = 'daily_cap_usd' THEN
    cap := (NEW.value)::text::numeric;
  END IF;
  IF cap IS NOT NULL THEN
    SELECT coalesce(sum(channel_budget_per_day(budget_usd, budget_period)), 0) INTO total
      FROM channels WHERE status <> 'system';
    IF total > cap THEN
      RAISE EXCEPTION 'allocation_exceeds_daily_cap'
        USING DETAIL = format('channel budgets average %s a day, above the new daily cap %s', round(total, 2), cap);
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$function$;

CREATE OR REPLACE FUNCTION public.daily_summary(p_date date)
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE
AS $function$
DECLARE
  tz      text := setting('timezone') #>> '{}';
  target  jsonb := setting('estimated_cost_usd');
  avg7    jsonb;
  spend   jsonb;
  warn    jsonb := '[]';
  f       text;
  produced CONSTANT video_status[] := '{ready_for_review,approved,publishing,published,rejected}';
BEGIN
  -- Spend of the budget day: settled costs at their actual price, open reservations at their estimate.
  WITH d AS (SELECT ce.provider, ce.provider || '/' || ce.model AS model, c.slug, ce.video_id,
                    coalesce(ce.actual_usd, ce.estimated_usd) AS usd
               FROM cost_entries ce JOIN channels c ON c.id = ce.channel_id
              WHERE ce.budget_date = p_date AND ce.status IN ('settled', 'reserved'))
  SELECT jsonb_build_object(
    'total', (SELECT coalesce(sum(usd), 0) FROM d),
    'by_provider', (SELECT coalesce(jsonb_object_agg(provider, s), '{}') FROM (SELECT provider, sum(usd) s FROM d GROUP BY 1) x),
    'by_model', (SELECT coalesce(jsonb_object_agg(model, s), '{}') FROM (SELECT model, sum(usd) s FROM d GROUP BY 1) x),
    'by_channel', (SELECT coalesce(jsonb_object_agg(slug, s), '{}') FROM (SELECT slug, sum(usd) s FROM d GROUP BY 1) x),
    'by_video', (SELECT coalesce(jsonb_object_agg(video_id::text, s), '{}') FROM (SELECT video_id, sum(usd) s FROM d WHERE video_id IS NOT NULL GROUP BY 1) x))
    INTO spend;
  SELECT coalesce(jsonb_object_agg(format, avg_usd), '{}') INTO avg7 FROM (
    SELECT v.format::text AS format, round(avg(v.spent_usd), 4) AS avg_usd FROM videos v
     WHERE v.production_date BETWEEN p_date - 6 AND p_date AND v.status = ANY (produced) GROUP BY v.format) a;
  FOR f IN SELECT jsonb_object_keys(avg7) LOOP
    IF (avg7 ->> f)::numeric > (target ->> f)::numeric THEN
      warn := warn || to_jsonb(format('The 7-day average cost per %s video (%s USD) is above the target of %s USD.',
                                      f, avg7 ->> f, target ->> f));
    END IF;
  END LOOP;
  RETURN jsonb_build_object(
    'schema_version', 1, 'date', to_char(p_date, 'YYYY-MM-DD'), 'timezone', tz,
    'generated_at', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'planned', (SELECT count(*) FROM videos WHERE production_date = p_date),
    'produced', (SELECT count(*) FROM videos WHERE production_date = p_date AND status = ANY (produced)),
    'skipped', (SELECT coalesce(jsonb_agg(jsonb_build_object('video_id', v.id, 'channel', c.slug, 'format', v.format,
                                                            'reason', v.skip_reason) ORDER BY v.id), '[]')
                  FROM videos v JOIN channels c ON c.id = v.channel_id WHERE v.production_date = p_date AND v.status = 'skipped'),
    'failed', (SELECT coalesce(jsonb_agg(jsonb_build_object('video_id', v.id, 'channel', c.slug, 'format', v.format,
                                                           'status', v.status, 'reason', v.failure_reason) ORDER BY v.id), '[]')
                 FROM videos v JOIN channels c ON c.id = v.channel_id
                WHERE v.production_date = p_date AND v.status IN ('failed', 'quality_failed', 'budget_blocked')),
    'awaiting_review', (SELECT count(*) FROM videos WHERE production_date = p_date AND status = 'ready_for_review'),
    'published', (SELECT count(*) FROM publications WHERE status IN ('public', 'scheduled', 'private')
                     AND (published_at AT TIME ZONE tz)::date = p_date),
    -- Milestone 6: the same publications, by the state they reached (FR-1305).
    'publications', (SELECT jsonb_build_object('public', count(*) FILTER (WHERE status = 'public'),
                       'scheduled', count(*) FILTER (WHERE status = 'scheduled'),
                       'private', count(*) FILTER (WHERE status = 'private'))
                       FROM publications WHERE (published_at AT TIME ZONE tz)::date = p_date),
    -- Milestone 7: notifications the mail server has not accepted yet (FR-1603, AC-1602).
    'undelivered_notifications', (SELECT coalesce(jsonb_agg(jsonb_build_object('event_id', id, 'video_id', video_id,
                                    'kind', data ->> 'kind', 'subject', message) ORDER BY id), '[]')
                                    FROM events WHERE type = 'notification_undelivered' AND notified_at IS NULL
                                     AND (occurred_at AT TIME ZONE tz)::date <= p_date),
    'spend_usd', spend,
    'daily_cap_usd', coalesce((SELECT daily_cap_usd FROM budget_days WHERE budget_date = p_date), cap_usd('daily_cap_usd')),
    'avg_cost_7d_usd', avg7,
    'target_cost_usd', target,
    'approval_rate_7d', (SELECT CASE WHEN count(*) = 0 THEN NULL
                                     ELSE round(count(*) FILTER (WHERE decision <> 'reject')::numeric / count(*), 3) END
                           FROM approvals WHERE subject_type = 'video' AND NOT is_void
                            AND (decided_at AT TIME ZONE tz)::date BETWEEN p_date - 6 AND p_date),
    'warnings', warn);
END;
$function$;

CREATE OR REPLACE FUNCTION public.video_cost_report(p_video bigint)
 RETURNS jsonb
 LANGUAGE sql
 STABLE
AS $function$
  WITH v AS (SELECT v.*, c.slug FROM videos v JOIN channels c ON c.id = v.channel_id WHERE v.id = p_video),
  e AS (SELECT ce.id, coalesce(sr.stage::text, ce.capability) AS stage, ce.attempt, ce.provider, ce.model,
               round(ce.actual_usd, 4) AS usd, ce.is_estimated_actual AS estimated
          FROM cost_entries ce LEFT JOIN stage_runs sr ON sr.id = ce.stage_run_id
         WHERE ce.video_id = p_video AND ce.status = 'settled')
  SELECT jsonb_build_object(
    'schema_version', 1, 'video_id', v.id, 'channel', v.slug, 'format', v.format,
    'cap_usd', cap_usd('cap_per_video_usd', v.format::text),
    'total_usd', (SELECT coalesce(sum(usd), 0) FROM e),
    'ledger_usd', v.spent_usd,
    'by_stage', (SELECT coalesce(jsonb_object_agg(stage, total), '{}') FROM (SELECT stage, sum(usd) AS total FROM e GROUP BY stage) s),
    'by_provider', (SELECT coalesce(jsonb_object_agg(provider, total), '{}') FROM (SELECT provider, sum(usd) AS total FROM e GROUP BY provider) s),
    'entries', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', id, 'stage', stage, 'attempt', attempt, 'provider', provider,
                                          'model', model, 'usd', usd, 'estimated', estimated) ORDER BY id), '[]') FROM e),
    'open_reservations', (SELECT count(*) FROM cost_entries WHERE video_id = p_video AND status = 'reserved'))
  FROM v
$function$;

DROP TRIGGER settings_daily_cap_allocations ON settings;
CREATE TRIGGER settings_daily_cap_allocations BEFORE INSERT OR UPDATE OR DELETE ON settings
  FOR EACH ROW EXECUTE FUNCTION check_daily_cap_vs_allocations();

-- migrate:down
DROP TRIGGER settings_daily_cap_allocations ON settings;
CREATE TRIGGER settings_daily_cap_allocations BEFORE INSERT OR UPDATE ON settings
  FOR EACH ROW EXECUTE FUNCTION check_daily_cap_vs_allocations();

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

CREATE OR REPLACE FUNCTION public.apply_settings(p jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
AS $function$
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
$function$;

CREATE OR REPLACE FUNCTION public.budget_lock_day(p_date date)
 RETURNS budget_days
 LANGUAGE plpgsql
AS $function$
DECLARE
  cap numeric := (setting('daily_cap_usd'))::text::numeric;
  d   budget_days;
BEGIN
  IF cap IS NULL THEN
    RAISE EXCEPTION 'settings_missing' USING DETAIL = 'settings.daily_cap_usd is not set';
  END IF;
  INSERT INTO budget_days (budget_date, daily_cap_usd) VALUES (p_date, cap)
  ON CONFLICT (budget_date) DO NOTHING;
  SELECT * INTO d FROM budget_days WHERE budget_date = p_date FOR UPDATE;
  IF d.daily_cap_usd <> cap THEN
    UPDATE budget_days SET daily_cap_usd = cap WHERE budget_date = p_date RETURNING * INTO d;
  END IF;
  RETURN d;
END;
$function$;

CREATE OR REPLACE FUNCTION public.budget_reserve(p_channel_id bigint, p_video_id bigint, p_stage_run_id bigint, p_capability text, p_provider text, p_model text, p_units jsonb)
 RETURNS bigint
 LANGUAGE plpgsql
AS $function$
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
$function$;

CREATE OR REPLACE FUNCTION public.budget_status(p_channel_id bigint, p_video_id bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE
AS $function$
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
$function$;

CREATE OR REPLACE FUNCTION public.check_channel_allocations()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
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
$function$;

CREATE OR REPLACE FUNCTION public.check_daily_cap_vs_allocations()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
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
$function$;

CREATE OR REPLACE FUNCTION public.daily_summary(p_date date)
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE
AS $function$
DECLARE
  tz      text := setting('timezone') #>> '{}';
  target  jsonb := setting('estimated_cost_usd');
  avg7    jsonb;
  spend   jsonb;
  warn    jsonb := '[]';
  f       text;
  produced CONSTANT video_status[] := '{ready_for_review,approved,publishing,published,rejected}';
BEGIN
  -- Spend of the budget day: settled costs at their actual price, open reservations at their estimate.
  WITH d AS (SELECT ce.provider, ce.provider || '/' || ce.model AS model, c.slug, ce.video_id,
                    coalesce(ce.actual_usd, ce.estimated_usd) AS usd
               FROM cost_entries ce JOIN channels c ON c.id = ce.channel_id
              WHERE ce.budget_date = p_date AND ce.status IN ('settled', 'reserved'))
  SELECT jsonb_build_object(
    'total', (SELECT coalesce(sum(usd), 0) FROM d),
    'by_provider', (SELECT coalesce(jsonb_object_agg(provider, s), '{}') FROM (SELECT provider, sum(usd) s FROM d GROUP BY 1) x),
    'by_model', (SELECT coalesce(jsonb_object_agg(model, s), '{}') FROM (SELECT model, sum(usd) s FROM d GROUP BY 1) x),
    'by_channel', (SELECT coalesce(jsonb_object_agg(slug, s), '{}') FROM (SELECT slug, sum(usd) s FROM d GROUP BY 1) x),
    'by_video', (SELECT coalesce(jsonb_object_agg(video_id::text, s), '{}') FROM (SELECT video_id, sum(usd) s FROM d WHERE video_id IS NOT NULL GROUP BY 1) x))
    INTO spend;
  SELECT coalesce(jsonb_object_agg(format, avg_usd), '{}') INTO avg7 FROM (
    SELECT v.format::text AS format, round(avg(v.spent_usd), 4) AS avg_usd FROM videos v
     WHERE v.production_date BETWEEN p_date - 6 AND p_date AND v.status = ANY (produced) GROUP BY v.format) a;
  FOR f IN SELECT jsonb_object_keys(avg7) LOOP
    IF (avg7 ->> f)::numeric > (target ->> f)::numeric THEN
      warn := warn || to_jsonb(format('The 7-day average cost per %s video (%s USD) is above the target of %s USD.',
                                      f, avg7 ->> f, target ->> f));
    END IF;
  END LOOP;
  RETURN jsonb_build_object(
    'schema_version', 1, 'date', to_char(p_date, 'YYYY-MM-DD'), 'timezone', tz,
    'generated_at', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'planned', (SELECT count(*) FROM videos WHERE production_date = p_date),
    'produced', (SELECT count(*) FROM videos WHERE production_date = p_date AND status = ANY (produced)),
    'skipped', (SELECT coalesce(jsonb_agg(jsonb_build_object('video_id', v.id, 'channel', c.slug, 'format', v.format,
                                                            'reason', v.skip_reason) ORDER BY v.id), '[]')
                  FROM videos v JOIN channels c ON c.id = v.channel_id WHERE v.production_date = p_date AND v.status = 'skipped'),
    'failed', (SELECT coalesce(jsonb_agg(jsonb_build_object('video_id', v.id, 'channel', c.slug, 'format', v.format,
                                                           'status', v.status, 'reason', v.failure_reason) ORDER BY v.id), '[]')
                 FROM videos v JOIN channels c ON c.id = v.channel_id
                WHERE v.production_date = p_date AND v.status IN ('failed', 'quality_failed', 'budget_blocked')),
    'awaiting_review', (SELECT count(*) FROM videos WHERE production_date = p_date AND status = 'ready_for_review'),
    'published', (SELECT count(*) FROM publications WHERE status IN ('public', 'scheduled', 'private')
                     AND (published_at AT TIME ZONE tz)::date = p_date),
    -- Milestone 6: the same publications, by the state they reached (FR-1305).
    'publications', (SELECT jsonb_build_object('public', count(*) FILTER (WHERE status = 'public'),
                       'scheduled', count(*) FILTER (WHERE status = 'scheduled'),
                       'private', count(*) FILTER (WHERE status = 'private'))
                       FROM publications WHERE (published_at AT TIME ZONE tz)::date = p_date),
    -- Milestone 7: notifications the mail server has not accepted yet (FR-1603, AC-1602).
    'undelivered_notifications', (SELECT coalesce(jsonb_agg(jsonb_build_object('event_id', id, 'video_id', video_id,
                                    'kind', data ->> 'kind', 'subject', message) ORDER BY id), '[]')
                                    FROM events WHERE type = 'notification_undelivered' AND notified_at IS NULL
                                     AND (occurred_at AT TIME ZONE tz)::date <= p_date),
    'spend_usd', spend,
    'daily_cap_usd', coalesce((SELECT daily_cap_usd FROM budget_days WHERE budget_date = p_date), (setting('daily_cap_usd') #>> '{}')::numeric),
    'avg_cost_7d_usd', avg7,
    'target_cost_usd', target,
    'approval_rate_7d', (SELECT CASE WHEN count(*) = 0 THEN NULL
                                     ELSE round(count(*) FILTER (WHERE decision <> 'reject')::numeric / count(*), 3) END
                           FROM approvals WHERE subject_type = 'video' AND NOT is_void
                            AND (decided_at AT TIME ZONE tz)::date BETWEEN p_date - 6 AND p_date),
    'warnings', warn);
END;
$function$;

CREATE OR REPLACE FUNCTION public.video_cost_report(p_video bigint)
 RETURNS jsonb
 LANGUAGE sql
 STABLE
AS $function$
  WITH v AS (SELECT v.*, c.slug FROM videos v JOIN channels c ON c.id = v.channel_id WHERE v.id = p_video),
  e AS (SELECT ce.id, coalesce(sr.stage::text, ce.capability) AS stage, ce.attempt, ce.provider, ce.model,
               round(ce.actual_usd, 4) AS usd, ce.is_estimated_actual AS estimated
          FROM cost_entries ce LEFT JOIN stage_runs sr ON sr.id = ce.stage_run_id
         WHERE ce.video_id = p_video AND ce.status = 'settled')
  SELECT jsonb_build_object(
    'schema_version', 1, 'video_id', v.id, 'channel', v.slug, 'format', v.format,
    'cap_usd', (setting('cap_per_video_usd') ->> v.format::text)::numeric,
    'total_usd', (SELECT coalesce(sum(usd), 0) FROM e),
    'ledger_usd', v.spent_usd,
    'by_stage', (SELECT coalesce(jsonb_object_agg(stage, total), '{}') FROM (SELECT stage, sum(usd) AS total FROM e GROUP BY stage) s),
    'by_provider', (SELECT coalesce(jsonb_object_agg(provider, total), '{}') FROM (SELECT provider, sum(usd) AS total FROM e GROUP BY provider) s),
    'entries', (SELECT coalesce(jsonb_agg(jsonb_build_object('id', id, 'stage', stage, 'attempt', attempt, 'provider', provider,
                                          'model', model, 'usd', usd, 'estimated', estimated) ORDER BY id), '[]') FROM e),
    'open_reservations', (SELECT count(*) FROM cost_entries WHERE video_id = p_video AND status = 'reserved'))
  FROM v
$function$;

DROP FUNCTION cap_usd(text, text);
DROP FUNCTION cap_default();
