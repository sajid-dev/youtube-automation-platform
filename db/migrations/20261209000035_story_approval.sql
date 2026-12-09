-- migrate:up
-- Story approval (operator request 2026-12-09; spec FR-1722-FR-1727): topic, research, script, script check and
-- storyboard are the story. Production stops after the storyboard (status story_review) until the Operator
-- approves it; images, voice and video are made only from an approved story. Stories are created from the web
-- Stories page; the daily plan creates videos only while settings.daily_plan_enabled is true (default false).
ALTER TABLE videos ADD COLUMN IF NOT EXISTS story_approved_at timestamptz, ADD COLUMN IF NOT EXISTS story_changes_at timestamptz;
INSERT INTO settings (key, value) VALUES ('daily_plan_enabled', 'false') ON CONFLICT (key) DO NOTHING;

CREATE OR REPLACE FUNCTION public.video_transition_allowed(from_s video_status, to_s video_status)
 RETURNS boolean
 LANGUAGE sql
 IMMUTABLE
AS $function$
  SELECT from_s = to_s OR (from_s, to_s) IN (
    ('planned', 'producing'), ('planned', 'skipped'),
    ('producing', 'budget_blocked'), ('producing', 'quality_failed'), ('producing', 'failed'),
    ('producing', 'skipped'), ('producing', 'ready_for_review'),
    ('producing', 'story_review'), ('story_review', 'producing'), ('story_review', 'abandoned'),
    ('budget_blocked', 'producing'), ('budget_blocked', 'abandoned'),
    ('failed', 'producing'), ('failed', 'abandoned'), ('failed', 'publishing'),
    ('quality_failed', 'producing'), ('quality_failed', 'abandoned'),
    ('ready_for_review', 'approved'), ('ready_for_review', 'rejected'),
    ('approved', 'publishing'), ('approved', 'ready_for_review'), ('approved', 'failed'),
    ('publishing', 'published'), ('publishing', 'failed')
  )
$function$;

CREATE OR REPLACE FUNCTION public.stage_finish(p_run bigint, p_owner text, p_out jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
AS $function$
DECLARE
  r       stage_runs;
  v       videos;
  outcome text := p_out ->> 'outcome';
  err     jsonb := p_out -> 'error';
  outs    jsonb := coalesce(p_out -> 'outputs', '{}');
  maxa    int := (setting('max_attempts'))::text::int;
  base    int := (setting('retry_base_seconds'))::text::int;
  lease   int := (setting('lease_minutes'))::text::int;
  nxt     stage_name;
  target  stage_name;
  cont    boolean := false;
  notify  boolean := false;
  msg     text;
  code    text;
  delay   int;
  used    int;
BEGIN
  SELECT * INTO r FROM stage_runs WHERE id = p_run FOR UPDATE;
  IF NOT FOUND OR r.status NOT IN ('pending', 'running') THEN
    RETURN jsonb_build_object('continue', false, 'notify', false, 'message', 'stage run is not open');
  END IF;
  SELECT * INTO v FROM videos WHERE id = r.video_id FOR UPDATE;
  IF outcome IS NULL OR outcome NOT IN ('succeeded', 'waiting', 'failed', 'skipped', 'budget_blocked', 'send_back') THEN
    outcome := 'failed';
    err := jsonb_build_object('retryable', false, 'code', 'invalid_output',
                              'message', 'the stage returned no valid outcome');
  END IF;
  IF outcome = 'waiting' AND coalesce(p_out ->> 'external_job_id', '') = '' THEN
    outcome := 'failed';
    err := jsonb_build_object('retryable', false, 'code', 'invalid_output', 'message', 'waiting without external_job_id');
  END IF;
  IF outcome = 'send_back' THEN
    BEGIN
      target := (p_out ->> 'send_back_to')::stage_name;
    EXCEPTION WHEN others THEN target := NULL;
    END;
    IF target IS NULL OR target >= r.stage THEN
      outcome := 'failed';
      err := jsonb_build_object('retryable', false, 'code', 'invalid_output', 'message', 'send_back_to must name an earlier stage');
    END IF;
  END IF;
  code := coalesce(err ->> 'code', 'stage_failed');
  used := r.attempt - coalesce((v.attempt_floor ->> r.stage::text)::int, 0);

  IF outcome = 'succeeded' THEN
    UPDATE stage_runs SET status = 'succeeded', finished_at = now(), outputs = outs WHERE id = p_run;
    SELECT s INTO nxt FROM unnest(enum_range(NULL::stage_name)) s WHERE s > r.stage ORDER BY s LIMIT 1;
    UPDATE videos SET current_stage = coalesce(nxt, r.stage) WHERE id = v.id RETURNING * INTO v;
    cont := nxt IS NOT NULL AND v.status IN ('producing', 'publishing');
    msg := format('%s succeeded (attempt %s).', r.stage, r.attempt);
    PERFORM log_event('info', 'stage_succeeded', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run));
    -- Milestone 5: the review request completes production; the video waits for the Operator (FR-1202).
    -- Story approval (FR-1722): nothing is made from a storyboard until the Operator approves the story. This
    -- holds for every new storyboard, so a script rewritten later is approved again.
    IF r.stage = 'storyboard' AND v.status = 'producing' THEN
      UPDATE videos SET status = 'story_review', story_approved_at = NULL WHERE id = v.id RETURNING * INTO v;
      cont := false;
      PERFORM log_event('info', 'story_ready_for_approval', v.channel_id, v.id, r.stage,
                        'The story is ready for approval.', jsonb_build_object('stage_run_id', p_run));
    END IF;
    IF r.stage = 'review_request' AND v.status = 'producing' THEN
      UPDATE videos SET status = 'ready_for_review' WHERE id = v.id RETURNING * INTO v;
      cont := false;
      PERFORM log_event('info', 'video_ready_for_review', v.channel_id, v.id, r.stage,
                        'The video is ready for review.', jsonb_build_object('stage_run_id', p_run));
    END IF;
  ELSIF outcome = 'waiting' THEN
    delay := greatest(coalesce((p_out ->> 'poll_after_seconds')::int, 60), 10);
    UPDATE stage_runs SET status = 'waiting', external_job_id = p_out ->> 'external_job_id',
           poll_after = now() + make_interval(secs => delay), outputs = outs WHERE id = p_run;
    UPDATE videos SET next_attempt_at = now() + make_interval(secs => delay) WHERE id = v.id;
    msg := format('%s is waiting for job %s.', r.stage, p_out ->> 'external_job_id');
  ELSIF outcome = 'send_back' THEN
    UPDATE stage_runs SET status = 'succeeded', finished_at = now(),
           outputs = outs || jsonb_build_object('send_back_to', target, 'feedback', p_out -> 'feedback') WHERE id = p_run;
    UPDATE videos SET current_stage = target WHERE id = v.id;
    -- A send-back is a new round, not a failed attempt: the stages from the target to this one get max_attempts
    -- afresh. Only for as many rounds from this stage as script_rewrite_limit (at least 1); past that the runs
    -- count again, so a stage that keeps sending work back still stops.
    IF (SELECT count(*) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = r.stage AND s.outputs ->> 'send_back_to' = target::text)
       <= greatest(coalesce((setting('script_rewrite_limit') #>> '{}')::int, 1), 1) THEN
      UPDATE videos SET attempt_floor = attempt_floor || coalesce((SELECT jsonb_object_agg(f.stage, f.last) FROM (
               SELECT s.stage::text AS stage, max(s.attempt) AS last FROM stage_runs s
                WHERE s.video_id = v.id AND s.stage BETWEEN target AND r.stage GROUP BY s.stage) f), '{}')
       WHERE id = v.id;
    END IF;
    cont := true;
    msg := format('%s sent the video back to %s.', r.stage, target);
    PERFORM log_event('info', 'stage_sent_back', v.channel_id, v.id, r.stage, msg,
                      jsonb_build_object('stage_run_id', p_run, 'send_back_to', target, 'feedback', p_out -> 'feedback'));
  ELSIF outcome = 'skipped' THEN
    UPDATE stage_runs SET status = 'skipped', finished_at = now(), outputs = outs WHERE id = p_run;
    UPDATE videos SET status = 'skipped', skip_reason = coalesce(p_out ->> 'skip_reason', r.stage || ' skipped the video') WHERE id = v.id;
    msg := format('Video skipped at %s: %s', r.stage, coalesce(p_out ->> 'skip_reason', 'no reason given'));
    PERFORM log_event('warning', 'video_skipped', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run));
  ELSIF outcome = 'budget_blocked' AND code IN ('budget_exceeded_video', 'budget_exceeded_day', 'budget_exceeded_channel')
        AND NOT v.use_fallback AND has_fallback_config(v.channel_id) THEN
    -- Milestone 7: the pre-approved fallback providers are tried once before the video is blocked (BR-1403).
    UPDATE stage_runs SET status = 'budget_blocked', finished_at = now(), error_code = code,
           error_message = err ->> 'message', retryable = true, outputs = outs WHERE id = p_run;
    UPDATE videos SET use_fallback = true,
           attempt_floor = attempt_floor || jsonb_build_object(r.stage::text, r.attempt) WHERE id = v.id;
    cont := true;
    msg := format('%s did not fit the budget (%s); retrying with the fallback providers.', r.stage, code);
    PERFORM log_event('warning', 'budget_fallback', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run, 'code', code));
  ELSIF outcome = 'budget_blocked' THEN
    UPDATE stage_runs SET status = 'budget_blocked', finished_at = now(), error_code = code,
           error_message = err ->> 'message', retryable = false, outputs = outs WHERE id = p_run;
    UPDATE videos SET status = 'budget_blocked', failure_reason = format('%s: %s', r.stage, code) WHERE id = v.id;
    notify := true;
    msg := format('Video budget-blocked at %s: %s %s', r.stage, code, coalesce(err ->> 'message', ''));
    PERFORM log_event('warning', 'video_budget_blocked', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run, 'code', code));
  ELSE
    UPDATE stage_runs SET status = 'failed', finished_at = now(), error_code = code,
           error_message = left(err ->> 'message', 1000), retryable = coalesce((err ->> 'retryable')::boolean, false),
           outputs = outs WHERE id = p_run;
    IF coalesce((err ->> 'retryable')::boolean, false) AND used < maxa THEN
      delay := base * (2 ^ greatest(used - 1, 0))::int;
      UPDATE videos SET next_attempt_at = now() + make_interval(secs => delay) WHERE id = v.id;
      msg := format('%s failed (%s), attempt %s of %s; retrying in %s s.', r.stage, code, used, maxa, delay);
      PERFORM log_event('warning', 'stage_retry_scheduled', v.channel_id, v.id, r.stage, msg,
                        jsonb_build_object('stage_run_id', p_run, 'code', code));
    ELSE
      -- Milestone 5: a failed quality check marks the video quality_failed, not failed (FR-1005, BR-1001).
      UPDATE videos SET status = CASE WHEN code = 'quality_failed' THEN 'quality_failed'::video_status ELSE 'failed'::video_status END,
             failure_reason = left(format('%s: %s: %s', r.stage, code, err ->> 'message'), 500) WHERE id = v.id;
      notify := true;
      msg := format('Video %s at %s: %s %s', CASE WHEN code = 'quality_failed' THEN 'failed its quality checks' ELSE 'failed' END,
                    r.stage, code, coalesce(err ->> 'message', ''));
      PERFORM log_event('error', CASE WHEN code = 'quality_failed' THEN 'video_quality_failed' ELSE 'video_failed' END,
                        v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run, 'code', code));
    END IF;
  END IF;

  UPDATE videos SET lease_expires_at = now() + make_interval(mins => lease)
   WHERE id = v.id AND lease_owner = p_owner RETURNING * INTO v;
  SELECT * INTO v FROM videos WHERE id = r.video_id;
  RETURN jsonb_build_object('continue', cont, 'notify', notify, 'message', msg, 'video_status', v.status,
                            'video_id', v.id, 'channel_id', v.channel_id, 'stage', r.stage);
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
    'semantic_similarity_threshold', 'daily_plan_enabled'];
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
        IF k = 'daily_plan_enabled' AND jsonb_typeof(val) <> 'boolean' THEN
          RAISE EXCEPTION 'daily_plan_enabled must be true or false';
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

CREATE OR REPLACE FUNCTION public.niche_channel_name_problem(p_niche bigint, p_name text, p_force boolean)
 RETURNS jsonb
 LANGUAGE sql
 STABLE
AS $function$
  WITH x AS (SELECT btrim(coalesce(p_name, '')) AS name),
  k AS (SELECT x.name, channel_slug(x.name) AS slug, lower(drive_name(x.name)) AS folder FROM x),
  n AS (SELECT t.id, t.status::text AS status, t.adapter_workflow_id FROM niches t WHERE t.id = p_niche),
  own AS (SELECT c.id FROM channels c WHERE c.niche_id = p_niche AND c.status <> 'system')
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM n) THEN jsonb_build_array(400, 'invalid_input', format('No niche with ID %s.', p_niche))
    WHEN (SELECT status FROM n) NOT IN ('recommended', 'approved')
      THEN jsonb_build_array(409, 'not_pending', format('The niche is %s; its channel name can no longer change.', (SELECT status FROM n)))
    WHEN NOT p_force AND EXISTS (SELECT 1 FROM own)
      THEN jsonb_build_array(409, 'channel_registered', 'A channel is already registered for this niche; use Force change name to rename it (a new channel workflow is created).')
    WHEN NOT p_force AND (SELECT adapter_workflow_id FROM n) IS NOT NULL
      THEN jsonb_build_array(409, 'workflow_created', 'The channel workflow already exists, so the name is locked; use Force change name to rename it (a new channel workflow is created).')
    WHEN p_force AND (SELECT status FROM n) <> 'approved'
      THEN jsonb_build_array(409, 'not_approved', 'Only an approved niche''s channel name can be force-changed.')
    WHEN p_force AND EXISTS (SELECT 1 FROM videos v WHERE v.channel_id IN (SELECT id FROM own)
                               AND v.status IN ('planned', 'producing', 'story_review', 'ready_for_review', 'approved', 'publishing'))
      THEN jsonb_build_array(409, 'videos_in_progress', 'A video of this channel is in production or waiting to publish; rename it once none is.')
    WHEN length(k.name) NOT BETWEEN 1 AND 100
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name must be 1 to 100 characters.')
    WHEN k.slug = '' OR k.folder = ''
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name needs at least one letter or digit.')
    WHEN EXISTS (SELECT 1 FROM channels c WHERE c.status <> 'system' AND c.id NOT IN (SELECT id FROM own)
                   AND (c.slug = k.slug OR lower(drive_name(c.display_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('A channel already uses the name or slug of "%s".', k.name))
    WHEN EXISTS (SELECT 1 FROM niches o WHERE o.id <> p_niche AND o.channel_name IS NOT NULL
                   AND (channel_slug(o.channel_name) = k.slug OR lower(drive_name(o.channel_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('Another niche already has the channel name "%s" or one with the same slug.', k.name))
  END
  FROM k
$function$;

-- Everything the Stories page does (FR-1722-FR-1726), as one call of the ui-stories workflow:
-- create_stories {channel_id, short, long}, approve_story {video_id}, request_story_changes {video_id, notes},
-- reject_story {video_id, reason}. Answers {refuse: [http, code, message] | null, message, video_ids}.
CREATE FUNCTION story_action(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  action  text := p ->> 'action';
  note    text := btrim(coalesce(p ->> 'notes', p ->> 'reason', ''));
  v       videos;
  c       channels;
  n_short int;
  n_long  int;
  f       video_format;
  slot    int;
  vid     bigint;
  today   date := budget_today();
  ids     jsonb := '[]';
BEGIN
  IF action = 'create_stories' THEN
    SELECT * INTO c FROM channels WHERE id = (p ->> 'channel_id')::bigint AND status <> 'system' FOR UPDATE;
    IF NOT FOUND THEN RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'No such channel.')); END IF;
    n_short := coalesce((p ->> 'short')::int, 0);
    n_long := coalesce((p ->> 'long')::int, 0);
    IF n_short < 0 OR n_long < 0 OR n_short + n_long NOT BETWEEN 1 AND 10 THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Ask for 1 to 10 stories at a time.'));
    END IF;
    IF c.status <> 'active' OR c.last_auth_ok IS NOT TRUE THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'channel_not_eligible', 'Only an active channel with a verified authorization can get stories.'));
    END IF;
    IF (n_short > 0 AND NOT 'short' = ANY (c.allowed_formats)) OR (n_long > 0 AND NOT 'long' = ANY (c.allowed_formats)) THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'channel_not_eligible', 'This channel does not make that format.'));
    END IF;
    PERFORM open_production_date(today);
    SELECT coalesce(max(slot_number), 0) INTO slot FROM videos WHERE channel_id = c.id AND production_date = today;
    IF slot + n_short + n_long > 20 THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'slot_unavailable',
        format('A channel can start 20 videos a day; %s more today.', greatest(20 - slot, 0))));
    END IF;
    FOR i IN 1 .. n_short + n_long LOOP
      f := CASE WHEN i <= n_short THEN 'short' ELSE 'long' END;
      slot := slot + 1;
      INSERT INTO videos (channel_id, production_date, slot_number, format, estimated_cost_usd)
      VALUES (c.id, today, slot, f, coalesce((setting('estimated_cost_usd') ->> f::text)::numeric, 0)) RETURNING id INTO vid;
      ids := ids || to_jsonb(vid);
    END LOOP;
    PERFORM log_event('info', 'operator_action', c.id, NULL, NULL, format('%s stories requested', n_short + n_long),
                      jsonb_build_object('source', 'web', 'action', action, 'short', n_short, 'long', n_long, 'video_ids', ids));
    RETURN jsonb_build_object('refuse', NULL, 'video_ids', ids,
      'message', format('%s stories requested; writing starts within two minutes.', n_short + n_long));
  END IF;

  IF action NOT IN ('approve_story', 'request_story_changes', 'reject_story') THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Unknown action.'));
  END IF;
  SELECT * INTO v FROM videos WHERE id = (p ->> 'video_id')::bigint FOR UPDATE;
  IF NOT FOUND THEN RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'No such story.')); END IF;
  IF v.status <> 'story_review' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'not_waiting',
      format('This story is not waiting for approval; it is %s.', replace(v.status::text, '_', ' '))));
  END IF;
  IF action <> 'approve_story' AND length(note) NOT BETWEEN 3 AND 2000 THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Say why, in 3 to 2000 characters.'));
  END IF;

  IF action = 'approve_story' THEN
    UPDATE videos SET status = 'producing', story_approved_at = now(), next_attempt_at = NULL WHERE id = v.id;
    PERFORM log_event('info', 'story_approved', v.channel_id, v.id, 'storyboard', 'Story approved', jsonb_build_object('source', 'web'));
    RETURN jsonb_build_object('refuse', NULL, 'message', 'Story approved; the video is made from it now.');
  END IF;

  IF action = 'reject_story' THEN
    UPDATE videos SET status = 'abandoned', skip_reason = left('Story rejected: ' || note, 500), next_attempt_at = NULL WHERE id = v.id;
    PERFORM log_event('info', 'story_rejected', v.channel_id, v.id, 'storyboard', 'Story rejected',
                      jsonb_build_object('source', 'web', 'reason', note));
    RETURN jsonb_build_object('refuse', NULL, 'message', 'Story rejected; no video is made from it.');
  END IF;

  -- Changes: back to the script writer with the notes, as a send-back from the storyboard. The three story
  -- stages get fresh attempts, and the script check counts its rewrites from here (story_changes_at).
  UPDATE stage_runs SET outputs = outputs || jsonb_build_object('send_back_to', 'script_write', 'feedback',
           jsonb_build_object('issues', jsonb_build_array(jsonb_build_object('kind', 'requested by the editor', 'detail', note))))
   WHERE id = (SELECT max(id) FROM stage_runs WHERE video_id = v.id AND stage = 'storyboard' AND status = 'succeeded');
  UPDATE videos SET status = 'producing', current_stage = 'script_write', story_changes_at = clock_timestamp(), next_attempt_at = NULL,
         attempt_floor = attempt_floor || coalesce((SELECT jsonb_object_agg(a.stage, a.last) FROM (
           SELECT s.stage::text AS stage, max(s.attempt) AS last FROM stage_runs s
            WHERE s.video_id = v.id AND s.stage BETWEEN 'script_write' AND 'storyboard' GROUP BY s.stage) a), '{}')
   WHERE id = v.id;
  PERFORM log_event('info', 'story_changes_requested', v.channel_id, v.id, 'storyboard', 'Story changes requested',
                    jsonb_build_object('source', 'web', 'notes', note));
  RETURN jsonb_build_object('refuse', NULL, 'message', 'Sent back with your notes; a new script and storyboard are written.');
END;
$$;

-- migrate:down
-- Videos waiting for approval go back to production.
UPDATE videos SET status = 'producing' WHERE status = 'story_review';
DROP FUNCTION story_action(jsonb);
CREATE OR REPLACE FUNCTION public.video_transition_allowed(from_s video_status, to_s video_status)
 RETURNS boolean
 LANGUAGE sql
 IMMUTABLE
AS $function$
  SELECT from_s = to_s OR (from_s, to_s) IN (
    ('planned', 'producing'), ('planned', 'skipped'),
    ('producing', 'budget_blocked'), ('producing', 'quality_failed'), ('producing', 'failed'),
    ('producing', 'skipped'), ('producing', 'ready_for_review'),
    ('budget_blocked', 'producing'), ('budget_blocked', 'abandoned'),
    ('failed', 'producing'), ('failed', 'abandoned'), ('failed', 'publishing'),
    ('quality_failed', 'producing'), ('quality_failed', 'abandoned'),
    ('ready_for_review', 'approved'), ('ready_for_review', 'rejected'),
    ('approved', 'publishing'), ('approved', 'ready_for_review'), ('approved', 'failed'),
    ('publishing', 'published'), ('publishing', 'failed')
  )
$function$;

CREATE OR REPLACE FUNCTION public.stage_finish(p_run bigint, p_owner text, p_out jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
AS $function$
DECLARE
  r       stage_runs;
  v       videos;
  outcome text := p_out ->> 'outcome';
  err     jsonb := p_out -> 'error';
  outs    jsonb := coalesce(p_out -> 'outputs', '{}');
  maxa    int := (setting('max_attempts'))::text::int;
  base    int := (setting('retry_base_seconds'))::text::int;
  lease   int := (setting('lease_minutes'))::text::int;
  nxt     stage_name;
  target  stage_name;
  cont    boolean := false;
  notify  boolean := false;
  msg     text;
  code    text;
  delay   int;
  used    int;
BEGIN
  SELECT * INTO r FROM stage_runs WHERE id = p_run FOR UPDATE;
  IF NOT FOUND OR r.status NOT IN ('pending', 'running') THEN
    RETURN jsonb_build_object('continue', false, 'notify', false, 'message', 'stage run is not open');
  END IF;
  SELECT * INTO v FROM videos WHERE id = r.video_id FOR UPDATE;
  IF outcome IS NULL OR outcome NOT IN ('succeeded', 'waiting', 'failed', 'skipped', 'budget_blocked', 'send_back') THEN
    outcome := 'failed';
    err := jsonb_build_object('retryable', false, 'code', 'invalid_output',
                              'message', 'the stage returned no valid outcome');
  END IF;
  IF outcome = 'waiting' AND coalesce(p_out ->> 'external_job_id', '') = '' THEN
    outcome := 'failed';
    err := jsonb_build_object('retryable', false, 'code', 'invalid_output', 'message', 'waiting without external_job_id');
  END IF;
  IF outcome = 'send_back' THEN
    BEGIN
      target := (p_out ->> 'send_back_to')::stage_name;
    EXCEPTION WHEN others THEN target := NULL;
    END;
    IF target IS NULL OR target >= r.stage THEN
      outcome := 'failed';
      err := jsonb_build_object('retryable', false, 'code', 'invalid_output', 'message', 'send_back_to must name an earlier stage');
    END IF;
  END IF;
  code := coalesce(err ->> 'code', 'stage_failed');
  used := r.attempt - coalesce((v.attempt_floor ->> r.stage::text)::int, 0);

  IF outcome = 'succeeded' THEN
    UPDATE stage_runs SET status = 'succeeded', finished_at = now(), outputs = outs WHERE id = p_run;
    SELECT s INTO nxt FROM unnest(enum_range(NULL::stage_name)) s WHERE s > r.stage ORDER BY s LIMIT 1;
    UPDATE videos SET current_stage = coalesce(nxt, r.stage) WHERE id = v.id RETURNING * INTO v;
    cont := nxt IS NOT NULL AND v.status IN ('producing', 'publishing');
    msg := format('%s succeeded (attempt %s).', r.stage, r.attempt);
    PERFORM log_event('info', 'stage_succeeded', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run));
    -- Milestone 5: the review request completes production; the video waits for the Operator (FR-1202).
    IF r.stage = 'review_request' AND v.status = 'producing' THEN
      UPDATE videos SET status = 'ready_for_review' WHERE id = v.id RETURNING * INTO v;
      cont := false;
      PERFORM log_event('info', 'video_ready_for_review', v.channel_id, v.id, r.stage,
                        'The video is ready for review.', jsonb_build_object('stage_run_id', p_run));
    END IF;
  ELSIF outcome = 'waiting' THEN
    delay := greatest(coalesce((p_out ->> 'poll_after_seconds')::int, 60), 10);
    UPDATE stage_runs SET status = 'waiting', external_job_id = p_out ->> 'external_job_id',
           poll_after = now() + make_interval(secs => delay), outputs = outs WHERE id = p_run;
    UPDATE videos SET next_attempt_at = now() + make_interval(secs => delay) WHERE id = v.id;
    msg := format('%s is waiting for job %s.', r.stage, p_out ->> 'external_job_id');
  ELSIF outcome = 'send_back' THEN
    UPDATE stage_runs SET status = 'succeeded', finished_at = now(),
           outputs = outs || jsonb_build_object('send_back_to', target, 'feedback', p_out -> 'feedback') WHERE id = p_run;
    UPDATE videos SET current_stage = target WHERE id = v.id;
    -- A send-back is a new round, not a failed attempt: the stages from the target to this one get max_attempts
    -- afresh. Only for as many rounds from this stage as script_rewrite_limit (at least 1); past that the runs
    -- count again, so a stage that keeps sending work back still stops.
    IF (SELECT count(*) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = r.stage AND s.outputs ->> 'send_back_to' = target::text)
       <= greatest(coalesce((setting('script_rewrite_limit') #>> '{}')::int, 1), 1) THEN
      UPDATE videos SET attempt_floor = attempt_floor || coalesce((SELECT jsonb_object_agg(f.stage, f.last) FROM (
               SELECT s.stage::text AS stage, max(s.attempt) AS last FROM stage_runs s
                WHERE s.video_id = v.id AND s.stage BETWEEN target AND r.stage GROUP BY s.stage) f), '{}')
       WHERE id = v.id;
    END IF;
    cont := true;
    msg := format('%s sent the video back to %s.', r.stage, target);
    PERFORM log_event('info', 'stage_sent_back', v.channel_id, v.id, r.stage, msg,
                      jsonb_build_object('stage_run_id', p_run, 'send_back_to', target, 'feedback', p_out -> 'feedback'));
  ELSIF outcome = 'skipped' THEN
    UPDATE stage_runs SET status = 'skipped', finished_at = now(), outputs = outs WHERE id = p_run;
    UPDATE videos SET status = 'skipped', skip_reason = coalesce(p_out ->> 'skip_reason', r.stage || ' skipped the video') WHERE id = v.id;
    msg := format('Video skipped at %s: %s', r.stage, coalesce(p_out ->> 'skip_reason', 'no reason given'));
    PERFORM log_event('warning', 'video_skipped', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run));
  ELSIF outcome = 'budget_blocked' AND code IN ('budget_exceeded_video', 'budget_exceeded_day', 'budget_exceeded_channel')
        AND NOT v.use_fallback AND has_fallback_config(v.channel_id) THEN
    -- Milestone 7: the pre-approved fallback providers are tried once before the video is blocked (BR-1403).
    UPDATE stage_runs SET status = 'budget_blocked', finished_at = now(), error_code = code,
           error_message = err ->> 'message', retryable = true, outputs = outs WHERE id = p_run;
    UPDATE videos SET use_fallback = true,
           attempt_floor = attempt_floor || jsonb_build_object(r.stage::text, r.attempt) WHERE id = v.id;
    cont := true;
    msg := format('%s did not fit the budget (%s); retrying with the fallback providers.', r.stage, code);
    PERFORM log_event('warning', 'budget_fallback', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run, 'code', code));
  ELSIF outcome = 'budget_blocked' THEN
    UPDATE stage_runs SET status = 'budget_blocked', finished_at = now(), error_code = code,
           error_message = err ->> 'message', retryable = false, outputs = outs WHERE id = p_run;
    UPDATE videos SET status = 'budget_blocked', failure_reason = format('%s: %s', r.stage, code) WHERE id = v.id;
    notify := true;
    msg := format('Video budget-blocked at %s: %s %s', r.stage, code, coalesce(err ->> 'message', ''));
    PERFORM log_event('warning', 'video_budget_blocked', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run, 'code', code));
  ELSE
    UPDATE stage_runs SET status = 'failed', finished_at = now(), error_code = code,
           error_message = left(err ->> 'message', 1000), retryable = coalesce((err ->> 'retryable')::boolean, false),
           outputs = outs WHERE id = p_run;
    IF coalesce((err ->> 'retryable')::boolean, false) AND used < maxa THEN
      delay := base * (2 ^ greatest(used - 1, 0))::int;
      UPDATE videos SET next_attempt_at = now() + make_interval(secs => delay) WHERE id = v.id;
      msg := format('%s failed (%s), attempt %s of %s; retrying in %s s.', r.stage, code, used, maxa, delay);
      PERFORM log_event('warning', 'stage_retry_scheduled', v.channel_id, v.id, r.stage, msg,
                        jsonb_build_object('stage_run_id', p_run, 'code', code));
    ELSE
      -- Milestone 5: a failed quality check marks the video quality_failed, not failed (FR-1005, BR-1001).
      UPDATE videos SET status = CASE WHEN code = 'quality_failed' THEN 'quality_failed'::video_status ELSE 'failed'::video_status END,
             failure_reason = left(format('%s: %s: %s', r.stage, code, err ->> 'message'), 500) WHERE id = v.id;
      notify := true;
      msg := format('Video %s at %s: %s %s', CASE WHEN code = 'quality_failed' THEN 'failed its quality checks' ELSE 'failed' END,
                    r.stage, code, coalesce(err ->> 'message', ''));
      PERFORM log_event('error', CASE WHEN code = 'quality_failed' THEN 'video_quality_failed' ELSE 'video_failed' END,
                        v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run, 'code', code));
    END IF;
  END IF;

  UPDATE videos SET lease_expires_at = now() + make_interval(mins => lease)
   WHERE id = v.id AND lease_owner = p_owner RETURNING * INTO v;
  SELECT * INTO v FROM videos WHERE id = r.video_id;
  RETURN jsonb_build_object('continue', cont, 'notify', notify, 'message', msg, 'video_status', v.status,
                            'video_id', v.id, 'channel_id', v.channel_id, 'stage', r.stage);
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

CREATE OR REPLACE FUNCTION public.niche_channel_name_problem(p_niche bigint, p_name text, p_force boolean)
 RETURNS jsonb
 LANGUAGE sql
 STABLE
AS $function$
  WITH x AS (SELECT btrim(coalesce(p_name, '')) AS name),
  k AS (SELECT x.name, channel_slug(x.name) AS slug, lower(drive_name(x.name)) AS folder FROM x),
  n AS (SELECT t.id, t.status::text AS status, t.adapter_workflow_id FROM niches t WHERE t.id = p_niche),
  own AS (SELECT c.id FROM channels c WHERE c.niche_id = p_niche AND c.status <> 'system')
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM n) THEN jsonb_build_array(400, 'invalid_input', format('No niche with ID %s.', p_niche))
    WHEN (SELECT status FROM n) NOT IN ('recommended', 'approved')
      THEN jsonb_build_array(409, 'not_pending', format('The niche is %s; its channel name can no longer change.', (SELECT status FROM n)))
    WHEN NOT p_force AND EXISTS (SELECT 1 FROM own)
      THEN jsonb_build_array(409, 'channel_registered', 'A channel is already registered for this niche; use Force change name to rename it (a new channel workflow is created).')
    WHEN NOT p_force AND (SELECT adapter_workflow_id FROM n) IS NOT NULL
      THEN jsonb_build_array(409, 'workflow_created', 'The channel workflow already exists, so the name is locked; use Force change name to rename it (a new channel workflow is created).')
    WHEN p_force AND (SELECT status FROM n) <> 'approved'
      THEN jsonb_build_array(409, 'not_approved', 'Only an approved niche''s channel name can be force-changed.')
    WHEN p_force AND EXISTS (SELECT 1 FROM videos v WHERE v.channel_id IN (SELECT id FROM own)
                               AND v.status IN ('planned', 'producing', 'ready_for_review', 'approved', 'publishing'))
      THEN jsonb_build_array(409, 'videos_in_progress', 'A video of this channel is in production or waiting to publish; rename it once none is.')
    WHEN length(k.name) NOT BETWEEN 1 AND 100
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name must be 1 to 100 characters.')
    WHEN k.slug = '' OR k.folder = ''
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name needs at least one letter or digit.')
    WHEN EXISTS (SELECT 1 FROM channels c WHERE c.status <> 'system' AND c.id NOT IN (SELECT id FROM own)
                   AND (c.slug = k.slug OR lower(drive_name(c.display_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('A channel already uses the name or slug of "%s".', k.name))
    WHEN EXISTS (SELECT 1 FROM niches o WHERE o.id <> p_niche AND o.channel_name IS NOT NULL
                   AND (channel_slug(o.channel_name) = k.slug OR lower(drive_name(o.channel_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('Another niche already has the channel name "%s" or one with the same slug.', k.name))
  END
  FROM k
$function$;

ALTER TABLE videos DROP COLUMN story_approved_at, DROP COLUMN story_changes_at;
DELETE FROM settings WHERE key = 'daily_plan_enabled';
