-- migrate:up
-- Milestone 7 (T094, T095, T098-T100): Operator recovery, budget resume and fallback providers, configuration
-- changes from the web application, notification de-duplication and housekeeping (data-model.md).

-- attempt_floor: per stage, the last attempt number before the attempts were reset (retry, fallback, new day).
-- use_fallback: the video's capabilities use the fallback provider rows. work_cleaned_at: /work copy removed.
ALTER TABLE videos
  ADD COLUMN attempt_floor jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(attempt_floor) = 'object'),
  ADD COLUMN use_fallback boolean NOT NULL DEFAULT false,
  ADD COLUMN work_cleaned_at timestamptz NULL;

CREATE FUNCTION settings_reliability_value_valid(p_key text, v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
  IF p_key = 'min_free_disk_gb' THEN
    RETURN jsonb_typeof(v) = 'number' AND v::numeric BETWEEN 0 AND 10000;
  ELSIF p_key = 'disk_space_low' THEN
    RETURN jsonb_typeof(v) = 'boolean';
  END IF;
  RETURN true;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;
ALTER TABLE settings ADD CONSTRAINT settings_reliability_values CHECK (settings_reliability_value_valid(key, value) IS TRUE);
INSERT INTO settings (key, value) VALUES ('min_free_disk_gb', '10'), ('disk_space_low', 'false') ON CONFLICT (key) DO NOTHING;

-- ---- fallback providers (BR-1403) -------------------------------------------------------------
-- A fallback is a provider_configs row with fallback_for set (and is_active false): the Operator approved it
-- by entering it. It replaces its primary only for videos switched to fallbacks.
CREATE FUNCTION has_fallback_config(p_channel bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM provider_configs f JOIN provider_configs p ON p.id = f.fallback_for
                  WHERE p.is_active AND f.capability = p.capability AND (p.channel_id IS NULL OR p.channel_id = p_channel))
$$;

-- The provider configuration a capability call uses: the active row for its route and channel, or that row's
-- fallback when the video was switched to fallbacks. Input is the capability's input object.
CREATE FUNCTION provider_config_for(p_capability text, j jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  primary_row  provider_configs;
  fallback_row provider_configs;
BEGIN
  SELECT * INTO primary_row FROM provider_configs p
   WHERE p.capability = p_capability AND p.route IN (coalesce(j ->> 'route', 'default'), 'default')
     AND (p.channel_id IS NULL OR p.channel_id = (j ->> 'channel_id')::bigint)
     AND CASE WHEN coalesce((j ->> 'dry_run')::boolean, false) THEN p.provider = 'mock' ELSE p.is_active END
   ORDER BY (p.channel_id IS NOT NULL) DESC, (p.route = coalesce(j ->> 'route', 'default')) DESC, p.id
   LIMIT 1;
  IF NOT FOUND THEN RETURN NULL; END IF;
  IF NOT coalesce((j ->> 'dry_run')::boolean, false)
     AND EXISTS (SELECT 1 FROM videos WHERE id = (j ->> 'video_id')::bigint AND use_fallback) THEN
    SELECT * INTO fallback_row FROM provider_configs
     WHERE fallback_for = primary_row.id AND capability = p_capability ORDER BY id LIMIT 1;
    IF FOUND THEN RETURN to_jsonb(fallback_row); END IF;
  END IF;
  RETURN to_jsonb(primary_row);
END;
$$;

-- ---- Operator recovery (T098, FR-1609) ----------------------------------------------------------
-- Puts a stopped video back to work from the stage that stopped it, with fresh attempts for that stage.
CREATE FUNCTION video_restart(p_video bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  v      videos;
  st     stage_name;
  target video_status := 'producing';
  floors jsonb;
  a      approvals;
  h      record;
BEGIN
  SELECT * INTO v FROM videos WHERE id = p_video FOR UPDATE;
  st := coalesce(v.current_stage, 'topic_select');
  IF v.status = 'failed' AND st IN ('upload', 'publish') THEN
    SELECT * INTO a FROM approvals WHERE subject_type = 'video' AND video_id = v.id AND NOT is_void
       AND decision IN ('approve_publish_now', 'approve_publish_at', 'approve_keep_private');
    SELECT * INTO h FROM video_review_hashes(v.id);
    IF a.id IS NULL OR h.video_sha256 IS DISTINCT FROM a.video_sha256 OR h.metadata_sha256 IS DISTINCT FROM a.metadata_sha256 THEN
      RETURN NULL;  -- nothing approved matches the stored files any more
    END IF;
    target := 'publishing';
  END IF;
  floors := v.attempt_floor || coalesce((SELECT jsonb_object_agg(stage, last) FROM (
              SELECT stage::text AS stage, max(attempt) AS last FROM stage_runs
               WHERE video_id = v.id AND (stage = st OR (v.status = 'quality_failed' AND stage = 'render'))
               GROUP BY stage) s), '{}');
  UPDATE videos SET status = target, current_stage = st, attempt_floor = floors, use_fallback = false,
         failure_reason = NULL, next_attempt_at = NULL, lease_owner = NULL, lease_expires_at = NULL
   WHERE id = v.id;
  UPDATE publications SET last_error = NULL,
         status = CASE WHEN youtube_video_id IS NULL THEN 'queued'::publication_status ELSE 'processing'::publication_status END
   WHERE video_id = v.id AND status = 'failed';
  RETURN target::text;
END;
$$;

-- ui-review-decision actions retry_video and abandon_video. Input {action, video_id, execution_id}. Returns
-- {refuse: [http, code, message]} or {refuse: null, status, message}.
CREATE FUNCTION operator_recover(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v      videos;
  what   text := p ->> 'action';
  result text;
BEGIN
  SELECT * INTO v FROM videos WHERE id = (p ->> 'video_id')::bigint FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'No video with ID ' || (p ->> 'video_id') || '.'));
  END IF;
  IF what NOT IN ('retry_video', 'abandon_video') THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Unknown action.'));
  END IF;
  IF v.status NOT IN ('failed', 'quality_failed', 'budget_blocked') THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'invalid_video_transition',
      'Only a failed, quality-failed or budget-blocked video can be retried or abandoned; this one is ' || v.status || '.'));
  END IF;
  IF what = 'abandon_video' THEN
    UPDATE videos SET status = 'abandoned', next_attempt_at = NULL, lease_owner = NULL, lease_expires_at = NULL WHERE id = v.id;
    result := 'abandoned';
  ELSE
    result := video_restart(v.id);
    IF result IS NULL THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'approval_invalid',
        'The approved files changed since the approval, so the upload cannot be retried. Abandon this video.'));
    END IF;
  END IF;
  PERFORM log_event('info', 'operator_action', v.channel_id, v.id, v.current_stage,
                    CASE WHEN what = 'abandon_video' THEN 'Video abandoned.' ELSE format('Retry from the %s stage.', v.current_stage) END,
                    jsonb_build_object('source', 'web', 'action', what, 'status_before', v.status, 'status_after', result,
                                       'n8n_execution_id', p ->> 'execution_id'));
  RETURN jsonb_build_object('refuse', NULL, 'status', result,
                            'message', CASE WHEN what = 'abandon_video' THEN 'Video abandoned.' ELSE 'The video will be retried on the next tick.' END);
END;
$$;

-- ---- budget resume and claiming (T094, T100) ----------------------------------------------------
-- When settings.resume_budget_blocked is true, videos blocked on an earlier budget day go back to work.
CREATE FUNCTION resume_budget_blocked_videos() RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v       record;
  tz      text := setting('timezone') #>> '{}';
  resumed jsonb := '[]';
BEGIN
  IF NOT coalesce((setting('resume_budget_blocked') #>> '{}')::boolean, false) THEN RETURN resumed; END IF;
  FOR v IN SELECT x.id, x.channel_id, x.current_stage FROM videos x
            WHERE x.status = 'budget_blocked'
              AND (SELECT (max(r.finished_at) AT TIME ZONE tz)::date FROM stage_runs r
                    WHERE r.video_id = x.id AND r.status = 'budget_blocked') < budget_today()
            ORDER BY x.id FOR UPDATE SKIP LOCKED
  LOOP
    PERFORM video_restart(v.id);
    PERFORM log_event('info', 'budget_resumed', v.channel_id, v.id, v.current_stage, 'A new budget day: production resumes.', '{}');
    resumed := resumed || to_jsonb(v.id);
  END LOOP;
  RETURN resumed;
END;
$$;

-- What the production tick calls: nothing while the disk is nearly full; otherwise resume, then claim.
CREATE FUNCTION production_claim(p_owner text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  resumed jsonb;
BEGIN
  IF coalesce((setting('disk_space_low') #>> '{}')::boolean, false) THEN
    RETURN jsonb_build_object('claimed', '[]'::jsonb, 'skipped', '[]'::jsonb, 'resumed', '[]'::jsonb, 'paused', 'disk_space_low');
  END IF;
  resumed := resume_budget_blocked_videos();
  RETURN claim_videos(p_owner) || jsonb_build_object('resumed', resumed);
END;
$$;

-- ---- notifications (T099) -------------------------------------------------------------------------
-- Why a notification must not be sent now, or null. Only failure notices are de-duplicated: one per kind and
-- video (or kind and subject) per hour, and a budget block once per video (FR-1407, FR-1603).
CREATE FUNCTION notification_gate(j jsonb) RETURNS text
LANGUAGE plpgsql STABLE AS $$
DECLARE
  k   text := coalesce(j ->> 'kind', '');
  vid bigint := (j ->> 'video_id')::bigint;
BEGIN
  IF coalesce((j ->> 'resend')::boolean, false)
     OR k NOT IN ('video_failed', 'video_quality_failed', 'video_budget_blocked', 'workflow_error', 'disk_space') THEN
    RETURN NULL;
  END IF;
  IF k = 'video_budget_blocked' AND EXISTS (SELECT 1 FROM events WHERE type = 'notification_sent' AND video_id = vid
                                              AND data ->> 'kind' = k) THEN
    RETURN 'already_notified';
  END IF;
  IF EXISTS (SELECT 1 FROM events WHERE type = 'notification_sent' AND data ->> 'kind' = k
               AND occurred_at > now() - interval '1 hour'
               AND video_id IS NOT DISTINCT FROM vid AND (vid IS NOT NULL OR message = j ->> 'subject')) THEN
    RETURN 'duplicate_within_hour';
  END IF;
  RETURN NULL;
END;
$$;

-- ---- housekeeping (T100) ----------------------------------------------------------------------------
-- One pass of ops-housekeeping. Frees expired leases, records whether the disk is nearly full, and returns
-- what the workflow must do: review reminders, undelivered notifications to send again, and work folders of
-- finished videos to remove (only when every file of the video is in Drive).
CREATE FUNCTION housekeeping(p_free_bytes bigint) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  leases    int;
  was_low   boolean := coalesce((setting('disk_space_low') #>> '{}')::boolean, false);
  low       boolean;
  hours     numeric := coalesce((setting('review_reminder_hours') #>> '{}')::numeric, 24);
  keep_days int := coalesce((setting('work_retention_days') #>> '{}')::int, 7);
  base      text := coalesce(setting('web_base_url') #>> '{}', 'http://localhost:3000');
  reminders jsonb;
  resend    jsonb;
  cleanup   jsonb;
BEGIN
  UPDATE videos SET lease_owner = NULL, lease_expires_at = NULL WHERE lease_expires_at < now();
  GET DIAGNOSTICS leases = ROW_COUNT;

  low := CASE WHEN p_free_bytes IS NULL THEN was_low
              ELSE p_free_bytes < (setting('min_free_disk_gb') #>> '{}')::numeric * 1073741824 END;
  IF low <> was_low THEN
    UPDATE settings SET value = to_jsonb(low) WHERE key = 'disk_space_low';
    PERFORM log_event((CASE WHEN low THEN 'error' ELSE 'info' END)::event_level,
                      CASE WHEN low THEN 'disk_space_low' ELSE 'disk_space_recovered' END, NULL, NULL, NULL,
                      CASE WHEN low THEN 'Production stopped: the disk is nearly full.' ELSE 'Disk space recovered; production resumes.' END,
                      jsonb_build_object('free_bytes', p_free_bytes));
  END IF;

  SELECT coalesce(jsonb_agg(jsonb_build_object('video_id', v.id, 'channel_id', v.channel_id, 'kind', 'review_reminder',
           'subject', format('Still waiting for review: %s', coalesce(v.title, 'video ' || v.id)),
           'body_text', format(E'This video has been waiting for your decision.\n\n%s/review/videos/%s', base, v.id)) ORDER BY v.id), '[]')
    INTO reminders
    FROM videos v
   WHERE v.status = 'ready_for_review'
     AND coalesce((SELECT max(e.occurred_at) FROM events e WHERE e.video_id = v.id
                    AND (e.type = 'video_ready_for_review'
                         OR (e.type IN ('notification_sent', 'notification_undelivered')
                             AND e.data ->> 'kind' IN ('review_request', 'review_reminder')))),
                  v.updated_at) < now() - make_interval(secs => (hours * 3600)::int);

  SELECT coalesce(jsonb_agg(x.item ORDER BY x.id), '[]') INTO resend FROM (
    SELECT e.id, (e.data -> 'payload') || jsonb_build_object('event_id', e.id, 'resend', true) AS item
      FROM events e LEFT JOIN videos v ON v.id = e.video_id
     WHERE e.type = 'notification_undelivered' AND e.notified_at IS NULL AND e.data ? 'payload'
       AND e.occurred_at > now() - interval '7 days'
       AND (e.data ->> 'kind' NOT IN ('review_request', 'review_reminder') OR v.status = 'ready_for_review')
     ORDER BY e.id LIMIT 20) x;

  SELECT coalesce(jsonb_agg(jsonb_build_object('video_id', x.id, 'path', x.path) ORDER BY x.id), '[]') INTO cleanup FROM (
    SELECT v.id, video_work_dir(v.id) AS path FROM videos v
     WHERE v.status IN ('published', 'rejected', 'abandoned', 'skipped') AND v.work_cleaned_at IS NULL
       AND v.updated_at < now() - make_interval(days => keep_days)
       AND video_work_dir(v.id) IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM assets a WHERE a.video_id = v.id AND a.stored_at IS NULL)
     ORDER BY v.id LIMIT 20) x;

  RETURN jsonb_build_object('expired_leases', leases, 'disk_low', low, 'disk_alert', low AND NOT was_low,
                            'reminders', reminders, 'resend', resend, 'cleanup', cleanup);
END;
$$;

-- ---- configuration changes (T095, FR-1406, FR-1707) ---------------------------------------------------
-- ui-settings: all changes of one request in one transaction. Input {kind, changes, execution_id}. Returns
-- {refuse: [http, code, message]} (nothing changed) or {refuse: null, warnings: [...]}.
CREATE FUNCTION apply_settings(p jsonb) RETURNS jsonb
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

-- ---- attempts count from the last reset ------------------------------------------------------------
CREATE OR REPLACE FUNCTION stage_begin(p_video bigint, p_owner text, p_exec text) RETURNS jsonb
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
    IF att - coalesce((v.attempt_floor ->> st::text)::int, 0) > maxa THEN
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

CREATE OR REPLACE FUNCTION stage_finish(p_run bigint, p_owner text, p_out jsonb) RETURNS jsonb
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
$$;

CREATE OR REPLACE FUNCTION daily_summary(p_date date) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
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
$$;

-- migrate:down
CREATE OR REPLACE FUNCTION stage_begin(p_video bigint, p_owner text, p_exec text) RETURNS jsonb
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

CREATE OR REPLACE FUNCTION stage_finish(p_run bigint, p_owner text, p_out jsonb) RETURNS jsonb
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
$$;

CREATE OR REPLACE FUNCTION daily_summary(p_date date) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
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
$$;

DROP FUNCTION IF EXISTS apply_settings(jsonb);
DROP FUNCTION IF EXISTS housekeeping(bigint);
DROP FUNCTION IF EXISTS notification_gate(jsonb);
DROP FUNCTION IF EXISTS production_claim(text);
DROP FUNCTION IF EXISTS resume_budget_blocked_videos();
DROP FUNCTION IF EXISTS operator_recover(jsonb);
DROP FUNCTION IF EXISTS video_restart(bigint);
DROP FUNCTION IF EXISTS provider_config_for(text, jsonb);
DROP FUNCTION IF EXISTS has_fallback_config(bigint);
DELETE FROM settings WHERE key IN ('min_free_disk_gb', 'disk_space_low');
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_reliability_values;
DROP FUNCTION IF EXISTS settings_reliability_value_valid(text, jsonb);
ALTER TABLE videos DROP COLUMN IF EXISTS attempt_floor, DROP COLUMN IF EXISTS use_fallback, DROP COLUMN IF EXISTS work_cleaned_at;
