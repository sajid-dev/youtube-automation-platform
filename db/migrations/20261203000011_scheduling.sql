-- migrate:up
-- Milestone 3: budget wrapper entry point, daily planning, on-demand videos, tick claims and the
-- stage runner's bookkeeping (plan.md §2 "Tick and lease mechanics", §9, §11; data-model.md
-- "Scheduling functions"). Each function changes state in one transaction so n8n workflows stay thin
-- and two executions can never interleave halfway (constitution VII).

-- A date row created by an on-demand video before the daily plan ran is 'open'; the plan turns it
-- into 'planned' or 'no_eligible_channels' exactly once (BR-303, FR-307).
ALTER TABLE daily_plans DROP CONSTRAINT daily_plans_status_check;
ALTER TABLE daily_plans ADD CONSTRAINT daily_plans_status_check
  CHECK (status IN ('open', 'planned', 'no_eligible_channels'));

-- scheduler_enabled: false stops the scheduled production tick (maintenance; the test stack).
ALTER TABLE settings ADD CONSTRAINT settings_scheduler_enabled_boolean
  CHECK (key <> 'scheduler_enabled' OR jsonb_typeof(value) = 'boolean');
INSERT INTO settings (key, value) VALUES ('scheduler_enabled', 'true') ON CONFLICT (key) DO NOTHING;

-- Milestone 3 stages and prompts; keys already set by the Operator are kept.
UPDATE settings SET value = '{"topic_select": "StageTopicSelect", "research": "StageResearch001"}'::jsonb || value
 WHERE key = 'stage_workflows';
UPDATE settings SET value = '{"niche/candidates": 1, "niche/candidates_extract": 1, "niche/evaluate": 1,
                              "topic/candidates": 1, "topic/duplicate_judge": 1, "research/notes": 1,
                              "research/extract_sources": 1}'::jsonb || value
 WHERE key = 'prompt_versions';

CREATE FUNCTION log_event(p_level event_level, p_type text, p_channel bigint, p_video bigint,
                          p_stage stage_name, p_message text, p_data jsonb) RETURNS bigint
LANGUAGE sql AS $$
  INSERT INTO events (level, type, channel_id, video_id, stage, message, data)
  VALUES (p_level, p_type, coalesce(p_channel, (SELECT id FROM channels WHERE slug = '_global')), p_video,
          p_stage, coalesce(p_message, ''), coalesce(p_data, '{}'))
  RETURNING id
$$;

-- int-budget entry point: {operation: reserve|settle|release|status, ...}. Raises the stable error codes
-- of the budget functions; budget_exceeded_run when an estimate exceeds limit_usd (a run's own cap,
-- e.g. niche_discovery_cap_usd).
CREATE FUNCTION budget_call(j jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  op      text := j ->> 'operation';
  ch      bigint := (j ->> 'channel_id')::bigint;
  vid     bigint := (j ->> 'video_id')::bigint;
  entry   bigint := (j ->> 'entry_id')::bigint;
  est     numeric;
  e       cost_entries;
  actual  numeric;
  warning text;
BEGIN
  IF op = 'reserve' THEN
    IF ch IS NULL THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'channel_id is required'; END IF;
    IF j ? 'limit_usd' THEN
      est := budget_price(j ->> 'provider', j ->> 'model', j -> 'units', budget_today());
      IF est > (j ->> 'limit_usd')::numeric THEN
        RAISE EXCEPTION 'budget_exceeded_run'
          USING DETAIL = format('estimate %s exceeds the remaining run budget %s', est, j ->> 'limit_usd');
      END IF;
    END IF;
    entry := budget_reserve(ch, vid, (j ->> 'stage_run_id')::bigint, j ->> 'capability', j ->> 'provider',
                            j ->> 'model', j -> 'units');
  ELSIF op = 'settle' THEN
    SELECT * INTO e FROM cost_entries WHERE id = entry;
    IF NOT FOUND THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'unknown cost entry'; END IF;
    BEGIN
      -- Costs are settled against the model the response reports (research R6).
      IF j ->> 'model' IS NOT NULL AND j ->> 'model' <> e.model AND j -> 'units' IS NOT NULL THEN
        actual := budget_price(e.provider, j ->> 'model', j -> 'units', e.budget_date);
        PERFORM budget_settle(entry, j -> 'units', actual);
        UPDATE cost_entries SET model = j ->> 'model', is_estimated_actual = true WHERE id = entry;
      ELSE
        PERFORM budget_settle(entry, j -> 'units', (j ->> 'actual_usd')::numeric);
      END IF;
    EXCEPTION WHEN raise_exception THEN
      IF SQLERRM <> 'pricing_missing' THEN RAISE; END IF;
      -- A unit in the response has no price: keep the estimate, marked estimated (fail closed on the
      -- next reserve, which prices the same units).
      PERFORM budget_settle(entry, NULL, NULL);
      warning := 'pricing_missing for a reported unit; the estimate was recorded';
    END;
  ELSIF op = 'release' THEN
    PERFORM budget_release(entry);
  ELSIF op <> 'status' THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = 'operation must be reserve, settle, release or status';
  END IF;

  IF entry IS NOT NULL THEN
    SELECT * INTO e FROM cost_entries WHERE id = entry;
    ch := e.channel_id;
    vid := e.video_id;
  END IF;
  RETURN jsonb_build_object(
    'operation', op, 'entry_id', entry, 'status', e.status, 'estimated_usd', e.estimated_usd,
    'actual_usd', e.actual_usd, 'is_estimated_actual', e.is_estimated_actual, 'warning', warning,
    'remaining', CASE WHEN ch IS NULL THEN NULL ELSE budget_status(ch, vid) END);
END;
$$;

CREATE FUNCTION open_production_date(p_date date) RETURNS daily_plans
LANGUAGE plpgsql AS $$
DECLARE
  d daily_plans;
BEGIN
  INSERT INTO daily_plans (plan_date, status, total_slots) VALUES (p_date, 'open', 0)
  ON CONFLICT (plan_date) DO NOTHING;
  SELECT * INTO d FROM daily_plans WHERE plan_date = p_date FOR UPDATE;
  RETURN d;
END;
$$;

-- FR-301–303, BR-303: allocates the slots still open for the date (daily_total and daily_mix minus the
-- date's non-skipped videos) across active, verified channels by allocation_weight and allowed_formats;
-- long-form goes to the channel whose last long-form video is oldest when weights tie.
CREATE FUNCTION plan_day(p_date date) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  d         daily_plans;
  total     int := (setting('daily_total'))::text::int;
  mix       jsonb := setting('daily_mix');
  est       jsonb := setting('estimated_cost_usd');
  n_short   int;
  n_long    int;
  n_all     int;
  slots     video_format[] := '{}';
  f         video_format;
  ch        bigint;
  slot      int;
  vid       bigint;
  created   jsonb := '[]';
  unfilled  jsonb := '[]';
  eligible  int;
  st        text;
  note      text;
  ev        bigint;
BEGIN
  IF total IS NULL OR mix IS NULL THEN
    RAISE EXCEPTION 'settings_missing' USING DETAIL = 'daily_total and daily_mix must be set';
  END IF;
  d := open_production_date(p_date);
  IF d.status <> 'open' THEN
    RETURN jsonb_build_object('plan_date', p_date, 'status', d.status, 'already_planned', true,
                              'created', '[]'::jsonb, 'unfilled', '[]'::jsonb, 'notify', false);
  END IF;

  SELECT count(*) FILTER (WHERE format = 'short'), count(*) FILTER (WHERE format = 'long'), count(*)
    INTO n_short, n_long, n_all
    FROM videos WHERE production_date = p_date AND status <> 'skipped';
  FOR i IN 1 .. greatest((mix ->> 'long')::int - n_long, 0) LOOP slots := slots || 'long'::video_format; END LOOP;
  FOR i IN 1 .. greatest((mix ->> 'short')::int - n_short, 0) LOOP slots := slots || 'short'::video_format; END LOOP;
  slots := slots[1:greatest(total - n_all, 0)];

  SELECT count(*) INTO eligible FROM channels WHERE status = 'active' AND last_auth_ok IS TRUE;

  FOREACH f IN ARRAY slots LOOP
    SELECT c.id INTO ch
      FROM channels c
     WHERE c.status = 'active' AND c.last_auth_ok IS TRUE AND f = ANY (c.allowed_formats)
     ORDER BY ((SELECT count(*) FROM videos x WHERE x.channel_id = c.id AND x.production_date = p_date
                  AND x.status <> 'skipped') + 1) / c.allocation_weight,
              CASE WHEN f = 'long' THEN (SELECT max(x.production_date) FROM videos x WHERE x.channel_id = c.id
                                           AND x.format = 'long' AND x.status <> 'skipped'
                                           AND x.production_date < p_date) END ASC NULLS FIRST,
              (SELECT max(x.production_date) FROM videos x WHERE x.channel_id = c.id
                  AND x.format = f AND x.production_date < p_date) ASC NULLS FIRST,
              c.id
     LIMIT 1;
    IF NOT FOUND THEN
      unfilled := unfilled || to_jsonb(f::text);
      CONTINUE;
    END IF;
    SELECT coalesce(max(slot_number), 0) + 1 INTO slot FROM videos WHERE channel_id = ch AND production_date = p_date;
    INSERT INTO videos (channel_id, production_date, slot_number, format, estimated_cost_usd)
    VALUES (ch, p_date, slot, f, coalesce((est ->> f::text)::numeric, 0))
    RETURNING id INTO vid;
    created := created || jsonb_build_object('video_id', vid, 'channel_id', ch, 'format', f, 'slot_number', slot);
  END LOOP;

  IF cardinality(slots) > 0 AND eligible = 0 THEN
    st := 'no_eligible_channels';
    note := 'No active channel with a verified authorization; no video was planned.';
  ELSE
    st := 'planned';
    IF jsonb_array_length(unfilled) > 0 THEN
      note := format('No eligible channel allows %s; those slots stay empty.', unfilled);
    END IF;
  END IF;

  UPDATE daily_plans
     SET status = st, total_slots = total, mix = setting('daily_mix'), notes = note,
         allocations = coalesce((SELECT jsonb_object_agg(k, v) FROM (
                         SELECT c ->> 'channel_id' AS k,
                                jsonb_build_object('short', count(*) FILTER (WHERE c ->> 'format' = 'short'),
                                                   'long', count(*) FILTER (WHERE c ->> 'format' = 'long')) AS v
                           FROM jsonb_array_elements(created) c GROUP BY 1) a), '{}')
   WHERE plan_date = p_date;

  ev := log_event(CASE WHEN st = 'planned' THEN 'info' ELSE 'warning' END::event_level,
                    CASE WHEN st = 'planned' THEN 'daily_plan_created' ELSE 'no_eligible_channels' END,
                    NULL, NULL, NULL,
                    coalesce(note, format('%s videos planned for %s.', jsonb_array_length(created), p_date)),
                    jsonb_build_object('plan_date', p_date, 'created', created, 'unfilled', unfilled));
  RETURN jsonb_build_object('plan_date', p_date, 'status', st, 'already_planned', false, 'created', created,
                            'unfilled', unfilled, 'notes', note, 'notify', st = 'no_eligible_channels',
                            'event_id', ev);
END;
$$;

-- FR-307: an on-demand video takes a slot of the date; refused once the date has the configured number
-- of videos of that format (skipped excluded) or the daily total.
CREATE FUNCTION produce_now(p_channel bigint, p_format video_format, p_date date) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  c       channels;
  d       daily_plans;
  n_f     int;
  n_all   int;
  allowed int := (setting('daily_mix') ->> p_format::text)::int;
  total   int := (setting('daily_total'))::text::int;
  label   text := CASE p_format WHEN 'short' THEN 'Shorts' ELSE 'long-form videos' END;
  slot    int;
  vid     bigint;
  refuse  jsonb;
BEGIN
  SELECT * INTO c FROM channels WHERE id = p_channel AND status <> 'system';
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'http_status', 400, 'code', 'invalid_input',
                              'message', format('No channel with ID %s.', p_channel));
  END IF;
  IF c.status <> 'active' THEN
    RETURN jsonb_build_object('ok', false, 'http_status', 422, 'code', 'channel_not_eligible',
                              'message', format('Only an active channel can produce; this one is %s.', c.status));
  END IF;
  IF NOT p_format = ANY (c.allowed_formats) THEN
    RETURN jsonb_build_object('ok', false, 'http_status', 422, 'code', 'channel_not_eligible',
                              'message', format('This channel does not make %s.', label));
  END IF;
  d := open_production_date(p_date);
  SELECT count(*) FILTER (WHERE format = p_format), count(*) INTO n_f, n_all
    FROM videos WHERE production_date = p_date AND status <> 'skipped';
  IF n_f >= coalesce(allowed, 0) THEN
    refuse := jsonb_build_object('ok', false, 'http_status', 409, 'code', 'slot_unavailable',
      'message', format('%s already has %s of the %s %s the daily mix allows.', p_date, n_f, coalesce(allowed, 0), label));
  ELSIF n_all >= coalesce(total, 0) THEN
    refuse := jsonb_build_object('ok', false, 'http_status', 409, 'code', 'slot_unavailable',
      'message', format('%s already has %s videos, the daily total.', p_date, n_all));
  END IF;
  IF refuse IS NOT NULL THEN
    RETURN refuse;
  END IF;
  SELECT coalesce(max(slot_number), 0) + 1 INTO slot FROM videos WHERE channel_id = p_channel AND production_date = p_date;
  INSERT INTO videos (channel_id, production_date, slot_number, format, estimated_cost_usd)
  VALUES (p_channel, p_date, slot, p_format, coalesce((setting('estimated_cost_usd') ->> p_format::text)::numeric, 0))
  RETURNING id INTO vid;
  PERFORM log_event('info', 'operator_action', p_channel, vid, NULL, 'On-demand video created',
                    jsonb_build_object('source', 'web', 'action', 'produce_now', 'format', p_format,
                                       'production_date', p_date));
  RETURN jsonb_build_object('ok', true, 'http_status', 202, 'video_id', vid,
                            'message', format('A %s was added for %s; production starts on the next tick.',
                                              CASE p_format WHEN 'short' THEN 'Short' ELSE 'long-form video' END, p_date));
END;
$$;

-- Tick claims (plan.md §2): up to max_parallel_videos leases in total, SKIP LOCKED so two ticks never
-- claim one video. A planned video starts only when its format's estimated cost fits the video cap,
-- the remaining day budget and the channel allocation (BR-302); otherwise it is skipped with a reason.
CREATE FUNCTION claim_videos(p_owner text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  lease   int := (setting('lease_minutes'))::text::int;
  slots   int := (setting('max_parallel_videos'))::text::int;
  today   date := budget_today();
  v       record;
  b       jsonb;
  est     numeric;
  claimed jsonb := '[]';
  skipped jsonb := '[]';
  why     text;
BEGIN
  slots := slots - (SELECT count(*) FROM videos WHERE lease_expires_at > now());
  FOR v IN
    SELECT x.id, x.channel_id, x.status, x.format
      FROM videos x JOIN channels c ON c.id = x.channel_id
     WHERE x.status IN ('planned', 'producing', 'approved', 'publishing')
       AND x.production_date <= today
       AND (x.next_attempt_at IS NULL OR x.next_attempt_at <= now())
       AND (x.lease_expires_at IS NULL OR x.lease_expires_at < now())
       AND (x.status <> 'planned' OR c.status = 'active')
     ORDER BY x.production_date, x.id
       FOR UPDATE OF x SKIP LOCKED
  LOOP
    EXIT WHEN jsonb_array_length(claimed) >= slots;
    IF v.status = 'planned' THEN
      b := budget_status(v.channel_id, v.id);
      est := (setting('estimated_cost_usd') ->> v.format::text)::numeric;
      why := CASE
        WHEN est > (b ->> 'video_cap_usd')::numeric THEN format('the estimated cost %s USD exceeds the %s cap %s USD', est, v.format, b ->> 'video_cap_usd')
        WHEN est > (b ->> 'day_remaining_usd')::numeric THEN format('the estimated cost %s USD exceeds the %s USD left today', est, b ->> 'day_remaining_usd')
        WHEN b ->> 'channel_remaining_usd' IS NOT NULL AND est > (b ->> 'channel_remaining_usd')::numeric
          THEN format('the estimated cost %s USD exceeds the channel''s %s USD left today', est, b ->> 'channel_remaining_usd')
      END;
      IF why IS NOT NULL THEN
        UPDATE videos SET status = 'skipped', skip_reason = 'budget: ' || why WHERE id = v.id;
        PERFORM log_event('warning', 'video_skipped', v.channel_id, v.id, NULL, 'Video skipped: ' || why,
                          jsonb_build_object('reason', 'budget'));
        skipped := skipped || to_jsonb(v.id);
        CONTINUE;
      END IF;
    END IF;
    UPDATE videos SET lease_owner = p_owner, lease_expires_at = now() + make_interval(mins => lease) WHERE id = v.id;
    claimed := claimed || to_jsonb(v.id);
  END LOOP;
  RETURN jsonb_build_object('claimed', claimed, 'skipped', skipped);
END;
$$;

CREATE FUNCTION video_work_path(p_video bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT coalesce(video_work_dir(v.id), '/work/' || c.slug || '/' || to_char(v.production_date, 'YYYY-MM-DD'))
    FROM videos v JOIN channels c ON c.id = v.channel_id WHERE v.id = p_video
$$;

-- main-advance-video: picks the video's next stage and opens its stage run (plan.md §11). Returns
-- {ok: true, run_id, workflow_id, input} or {ok: false, reason} when nothing should run now.
CREATE FUNCTION stage_begin(p_video bigint, p_owner text, p_exec text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v        videos;
  r        stage_runs;
  st       stage_name;
  wf       text;
  att      int;
  maxa     int := (setting('max_attempts'))::text::int;
  fb       jsonb;
  run_id   bigint;
  ext      text;
BEGIN
  SELECT * INTO v FROM videos WHERE id = p_video FOR UPDATE;
  IF NOT FOUND THEN RETURN jsonb_build_object('ok', false, 'reason', 'unknown_video'); END IF;
  IF v.lease_owner IS DISTINCT FROM p_owner OR v.lease_expires_at < now() THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'lease_lost');
  END IF;
  IF v.status NOT IN ('planned', 'producing', 'approved', 'publishing') THEN
    RETURN jsonb_build_object('ok', false, 'reason', 'not_runnable', 'status', v.status);
  END IF;

  SELECT * INTO r FROM stage_runs WHERE video_id = p_video AND status IN ('pending', 'running', 'waiting')
   ORDER BY id DESC LIMIT 1 FOR UPDATE;
  IF FOUND AND r.status = 'waiting' THEN
    IF r.poll_after > now() THEN RETURN jsonb_build_object('ok', false, 'reason', 'waiting'); END IF;
    st := r.stage; att := r.attempt; run_id := r.id; ext := r.external_job_id; fb := r.feedback;
    UPDATE stage_runs SET status = 'pending', n8n_execution_id = p_exec WHERE id = r.id;
  ELSE
    IF FOUND THEN
      -- Left open by an execution that died (its lease expired): the work is redone, never trusted.
      UPDATE stage_runs SET status = 'failed', finished_at = now(), error_code = 'interrupted',
             error_message = 'the execution running this stage ended without a result', retryable = true
       WHERE id = r.id;
    END IF;
    st := coalesce(v.current_stage, 'topic_select');
    IF st IN ('upload', 'publish') AND v.status NOT IN ('approved', 'publishing') THEN
      RETURN jsonb_build_object('ok', false, 'reason', 'awaiting_review', 'stage', st);
    END IF;
    wf := setting('stage_workflows') ->> st::text;
    IF wf IS NULL OR wf = '' THEN
      UPDATE videos SET next_attempt_at = now() + interval '1 hour' WHERE id = p_video;
      PERFORM log_event('warning', 'stage_not_available', v.channel_id, v.id, st,
                        format('No workflow is configured for the %s stage (settings.stage_workflows); retrying in an hour.', st), '{}');
      RETURN jsonb_build_object('ok', false, 'reason', 'stage_not_available', 'stage', st);
    END IF;
    SELECT coalesce(max(attempt), 0) + 1 INTO att FROM stage_runs WHERE video_id = p_video AND stage = st;
    IF v.status = 'planned' THEN
      UPDATE videos SET status = 'producing' WHERE id = p_video;
      v.status := 'producing';
    END IF;
    IF att > maxa THEN
      UPDATE videos SET status = 'failed', failure_reason = format('%s: no attempts left (%s)', st, maxa) WHERE id = p_video;
      PERFORM log_event('error', 'video_failed', v.channel_id, v.id, st,
                        format('The %s stage used all %s attempts.', st, maxa), '{}');
      RETURN jsonb_build_object('ok', false, 'reason', 'attempts_exhausted', 'stage', st, 'notify', true);
    END IF;
    -- Feedback sent back to this stage by a later one, newer than this stage's last run.
    SELECT s.outputs -> 'feedback' INTO fb FROM stage_runs s
     WHERE s.video_id = p_video AND s.outputs ->> 'send_back_to' = st::text
       AND s.id > coalesce((SELECT max(id) FROM stage_runs WHERE video_id = p_video AND stage = st), 0)
     ORDER BY s.id DESC LIMIT 1;
    INSERT INTO stage_runs (video_id, stage, attempt, status, n8n_execution_id, feedback)
    VALUES (p_video, st, att, 'pending', p_exec, fb) RETURNING id INTO run_id;
  END IF;

  UPDATE videos SET current_stage = st, next_attempt_at = NULL WHERE id = p_video;
  wf := setting('stage_workflows') ->> st::text;
  RETURN jsonb_build_object('ok', true, 'run_id', run_id, 'workflow_id', wf, 'stage', st, 'input', jsonb_build_object(
    'video_id', v.id, 'channel_id', v.channel_id, 'stage', st, 'stage_run_id', run_id, 'attempt', att,
    'format', v.format, 'work_dir', video_work_path(v.id), 'external_job_id', ext, 'feedback', fb, 'dry_run', false));
END;
$$;

-- Applies a stage outcome (stage-workflow.schema.json output) to the run and the video, renews the
-- lease, logs the event. Returns {continue, notify, message, video_status}.
CREATE FUNCTION stage_finish(p_run bigint, p_owner text, p_out jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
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

  IF outcome = 'succeeded' THEN
    UPDATE stage_runs SET status = 'succeeded', finished_at = now(), outputs = outs WHERE id = p_run;
    SELECT s INTO nxt FROM unnest(enum_range(NULL::stage_name)) s WHERE s > r.stage ORDER BY s LIMIT 1;
    UPDATE videos SET current_stage = coalesce(nxt, r.stage) WHERE id = v.id RETURNING * INTO v;
    cont := nxt IS NOT NULL AND v.status IN ('producing', 'publishing');
    msg := format('%s succeeded (attempt %s).', r.stage, r.attempt);
    PERFORM log_event('info', 'stage_succeeded', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run));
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
    cont := true;
    msg := format('%s sent the video back to %s.', r.stage, target);
    PERFORM log_event('info', 'stage_sent_back', v.channel_id, v.id, r.stage, msg,
                      jsonb_build_object('stage_run_id', p_run, 'send_back_to', target, 'feedback', p_out -> 'feedback'));
  ELSIF outcome = 'skipped' THEN
    UPDATE stage_runs SET status = 'skipped', finished_at = now(), outputs = outs WHERE id = p_run;
    UPDATE videos SET status = 'skipped', skip_reason = coalesce(p_out ->> 'skip_reason', r.stage || ' skipped the video') WHERE id = v.id;
    msg := format('Video skipped at %s: %s', r.stage, coalesce(p_out ->> 'skip_reason', 'no reason given'));
    PERFORM log_event('warning', 'video_skipped', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run));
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
    IF coalesce((err ->> 'retryable')::boolean, false) AND r.attempt < maxa THEN
      delay := base * (2 ^ (r.attempt - 1))::int;
      UPDATE videos SET next_attempt_at = now() + make_interval(secs => delay) WHERE id = v.id;
      msg := format('%s failed (%s), attempt %s of %s; retrying in %s s.', r.stage, code, r.attempt, maxa, delay);
      PERFORM log_event('warning', 'stage_retry_scheduled', v.channel_id, v.id, r.stage, msg,
                        jsonb_build_object('stage_run_id', p_run, 'code', code));
    ELSE
      UPDATE videos SET status = 'failed', failure_reason = left(format('%s: %s: %s', r.stage, code, err ->> 'message'), 500) WHERE id = v.id;
      notify := true;
      msg := format('Video failed at %s: %s %s', r.stage, code, coalesce(err ->> 'message', ''));
      PERFORM log_event('error', 'video_failed', v.channel_id, v.id, r.stage, msg, jsonb_build_object('stage_run_id', p_run, 'code', code));
    END IF;
  END IF;

  UPDATE videos SET lease_expires_at = now() + make_interval(mins => lease)
   WHERE id = v.id AND lease_owner = p_owner RETURNING * INTO v;
  SELECT * INTO v FROM videos WHERE id = r.video_id;
  RETURN jsonb_build_object('continue', cont, 'notify', notify, 'message', msg, 'video_status', v.status,
                            'video_id', v.id, 'channel_id', v.channel_id, 'stage', r.stage);
END;
$$;

CREATE FUNCTION video_release(p_video bigint, p_owner text) RETURNS boolean
LANGUAGE sql AS $$
  WITH u AS (UPDATE videos SET lease_owner = NULL, lease_expires_at = NULL
              WHERE id = p_video AND lease_owner = p_owner RETURNING id)
  SELECT EXISTS (SELECT 1 FROM u)
$$;

-- Charges quota units for one or more API methods of a provider in one statement (int-youtube-research).
-- All or nothing: when the methods' total does not fit the bucket's daily limit nothing is charged.
-- Methods must share one bucket. Returns {ok, units, units_used, daily_limit, resets_at, code}.
CREATE FUNCTION quota_charge(p_provider text, p_methods text[]) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  b text; lim int; tz text; cost int; used int; day date;
BEGIN
  SELECT min(q.bucket), max(q.daily_limit), min(q.reset_timezone), sum(q.unit_cost), count(DISTINCT q.bucket)
    INTO b, lim, tz, cost, used
    FROM provider_quotas q WHERE q.provider = p_provider AND q.method = ANY (p_methods);
  IF b IS NULL OR (SELECT count(*) FROM provider_quotas q WHERE q.provider = p_provider AND q.method = ANY (p_methods))
                  <> cardinality(p_methods) THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = format('no quota row for %s %s', p_provider, p_methods);
  END IF;
  IF used > 1 THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = 'methods charged together must share one quota bucket';
  END IF;
  day := (now() AT TIME ZONE tz)::date;
  INSERT INTO quota_usage AS u (provider, bucket, usage_date, units_used)
  SELECT p_provider, b, day, cost WHERE cost <= lim
  ON CONFLICT (provider, bucket, usage_date) DO UPDATE SET units_used = u.units_used + EXCLUDED.units_used
   WHERE u.units_used + EXCLUDED.units_used <= lim
  RETURNING units_used INTO used;
  RETURN jsonb_build_object('ok', used IS NOT NULL, 'units', cost, 'daily_limit', lim,
    'units_used', coalesce(used, (SELECT units_used FROM quota_usage WHERE provider = p_provider AND bucket = b AND usage_date = day)),
    'resets_at', (date_trunc('day', now() AT TIME ZONE tz) + interval '1 day') AT TIME ZONE tz,
    'code', CASE WHEN used IS NULL THEN 'quota_exhausted' END);
END $$;

-- migrate:down
DROP FUNCTION IF EXISTS quota_charge(text, text[]);
DROP FUNCTION IF EXISTS video_release(bigint, text);
DROP FUNCTION IF EXISTS stage_finish(bigint, text, jsonb);
DROP FUNCTION IF EXISTS stage_begin(bigint, text, text);
DROP FUNCTION IF EXISTS video_work_path(bigint);
DROP FUNCTION IF EXISTS claim_videos(text);
DROP FUNCTION IF EXISTS produce_now(bigint, video_format, date);
DROP FUNCTION IF EXISTS plan_day(date);
DROP FUNCTION IF EXISTS open_production_date(date);
DROP FUNCTION IF EXISTS budget_call(jsonb);
DROP FUNCTION IF EXISTS log_event(event_level, text, bigint, bigint, stage_name, text, jsonb);
UPDATE settings SET value = value - 'niche/candidates' - 'niche/candidates_extract' - 'niche/evaluate'
                    - 'topic/candidates' - 'topic/duplicate_judge' - 'research/notes' - 'research/extract_sources'
 WHERE key = 'prompt_versions';
UPDATE settings SET value = value - 'topic_select' - 'research' WHERE key = 'stage_workflows';
DELETE FROM settings WHERE key = 'scheduler_enabled';
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_scheduler_enabled_boolean;
UPDATE daily_plans SET status = 'planned' WHERE status = 'open';
ALTER TABLE daily_plans DROP CONSTRAINT daily_plans_status_check;
ALTER TABLE daily_plans ADD CONSTRAINT daily_plans_status_check
  CHECK (status IN ('planned', 'no_eligible_channels'));
