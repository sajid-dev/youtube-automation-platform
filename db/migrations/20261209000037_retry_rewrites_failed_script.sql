-- migrate:up
-- Retry on a script that failed its check rewrites it (it used to check the same text again, and pay for it).
-- Send-back rounds are counted from the last new round, so earlier rewrites do not use it up.

CREATE OR REPLACE FUNCTION public.video_restart(p_video bigint)
 RETURNS text
 LANGUAGE plpgsql
AS $function$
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
  -- A script that failed its check is written again with the checker's findings: checking the same text again
  -- would only fail again. This starts a new round of rewrites (story_changes_at).
  IF v.status = 'failed' AND st = 'script_check' THEN
    UPDATE stage_runs SET outputs = outputs || jsonb_build_object('send_back_to', 'script_write', 'feedback', jsonb_build_object(
             'issues', coalesce(outputs -> 'issues', '[]'), 'unsupported_claims', coalesce(outputs -> 'unsupported_claims', '[]')))
     WHERE id = (SELECT max(id) FROM stage_runs WHERE video_id = v.id AND stage = 'script_check') AND error_code = 'script_check_failed';
    IF FOUND THEN
      st := 'script_write';
      UPDATE videos SET story_changes_at = clock_timestamp() WHERE id = v.id;
    END IF;
  END IF;
  floors := v.attempt_floor || coalesce((SELECT jsonb_object_agg(stage, last) FROM (
              SELECT stage::text AS stage, max(attempt) AS last FROM stage_runs
               WHERE video_id = v.id AND (stage = st OR (st = 'script_write' AND stage = 'script_check') OR (v.status = 'quality_failed' AND stage = 'render'))
               GROUP BY stage) s), '{}');
  UPDATE videos SET status = target, current_stage = st, attempt_floor = floors, use_fallback = false,
         failure_reason = NULL, next_attempt_at = NULL, lease_owner = NULL, lease_expires_at = NULL
   WHERE id = v.id;
  UPDATE publications SET last_error = NULL,
         status = CASE WHEN youtube_video_id IS NULL THEN 'queued'::publication_status ELSE 'processing'::publication_status END
   WHERE video_id = v.id AND status = 'failed';
  RETURN target::text;
END;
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
    IF (SELECT count(*) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = r.stage AND s.outputs ->> 'send_back_to' = target::text
         AND s.created_at > coalesce(v.story_changes_at, '-infinity'))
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

-- migrate:down
CREATE OR REPLACE FUNCTION public.video_restart(p_video bigint)
 RETURNS text
 LANGUAGE plpgsql
AS $function$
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
