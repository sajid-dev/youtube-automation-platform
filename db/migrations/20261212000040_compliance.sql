-- migrate:up
-- Spec 028: every video is checked against the platform's rules before review; one that has not passed cannot be
-- approved or uploaded (specs/028-content-compliance/data-model.md).

CREATE TABLE compliance_checks (
  id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  video_id          bigint NOT NULL REFERENCES videos (id),
  channel_id        bigint NOT NULL REFERENCES channels (id),
  stage_run_id      bigint NOT NULL UNIQUE REFERENCES stage_runs (id),
  platform          text NOT NULL DEFAULT 'youtube' CHECK (platform = 'youtube'),
  verdict           text NOT NULL CHECK (verdict IN ('pass', 'fail')),
  round             smallint NOT NULL CHECK (round >= 1),
  findings          jsonb NOT NULL CHECK (jsonb_typeof(findings) = 'array'),
  video_sha256      text NOT NULL,
  metadata_sha256   text NOT NULL,
  thumbnail_sha256s text[] NOT NULL,
  prompt_version    text NOT NULL,
  model             text NOT NULL,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CHECK ((verdict = 'pass') = (findings = '[]'::jsonb))
);
CREATE INDEX compliance_checks_video ON compliance_checks (video_id, id);

-- compliance_fix_limit: rounds in which the AI fixes findings before the video fails. compliance_cap_usd: what all
-- checks of one video may cost together. compliance_blocked_domains: links to these hosts and their subdomains.
CREATE FUNCTION settings_compliance_value_valid(p_key text, v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
  CASE p_key
    WHEN 'compliance_fix_limit' THEN
      RETURN jsonb_typeof(v) = 'number' AND v::numeric = trunc(v::numeric) AND v::numeric BETWEEN 0 AND 3;
    WHEN 'compliance_cap_usd' THEN
      RETURN jsonb_typeof(v) = 'number' AND v::numeric > 0;
    WHEN 'compliance_blocked_domains' THEN
      RETURN jsonb_typeof(v) = 'array' AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v) e
        WHERE jsonb_typeof(e) <> 'string' OR (e #>> '{}') !~ '^[a-z0-9-]+(\.[a-z0-9-]+)+$');
    ELSE
      RETURN true;
  END CASE;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;
ALTER TABLE settings ADD CONSTRAINT settings_compliance_values CHECK (settings_compliance_value_valid(key, value) IS TRUE);

INSERT INTO settings (key, value) VALUES
  ('compliance_fix_limit', '2'),
  ('compliance_cap_usd', '0.10'),
  ('compliance_blocked_domains', '["pornhub.com", "xvideos.com", "xnxx.com", "xhamster.com", "redtube.com", "youporn.com",
    "onlyfans.com", "chaturbate.com", "bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "ow.ly", "cutt.ly",
    "rebrand.ly", "buff.ly"]')
ON CONFLICT (key) DO NOTHING;
UPDATE settings SET value = '{"compliance": "StageCompliance1"}'::jsonb || value WHERE key = 'stage_workflows';
UPDATE settings SET value = value || '{"compliance/youtube": 1, "metadata/write": 2, "thumbnail/text": 2}'::jsonb
 WHERE key = 'prompt_versions';

INSERT INTO provider_configs (capability, route, provider, model, params, is_active)
SELECT 'llm', 'compliance', 'anthropic', 'claude-haiku-5-5', '{"effort": "low", "max_tokens": 4000}'::jsonb, true
 WHERE NOT EXISTS (SELECT 1 FROM provider_configs WHERE capability = 'llm' AND route = 'compliance' AND channel_id IS NULL);

-- The latest check passed and the stored files are the ones it saw.
CREATE FUNCTION compliance_thumbnails(p_video bigint) RETURNS text[]
LANGUAGE sql STABLE AS $$
  SELECT coalesce(array_agg(sha256 ORDER BY sha256), '{}') FROM assets
   WHERE video_id = p_video AND asset_type = 'thumbnail' AND stored_at IS NOT NULL
$$;

CREATE FUNCTION compliance_ok(p_video bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce((SELECT c.verdict = 'pass' AND c.video_sha256 = h.video_sha256 AND c.metadata_sha256 = h.metadata_sha256
                          AND c.thumbnail_sha256s = compliance_thumbnails(p_video)
                     FROM compliance_checks c, video_review_hashes(p_video) h
                    WHERE c.video_id = p_video ORDER BY c.id DESC LIMIT 1), false)
$$;

-- What the latest check found for one stage to fix; NULL when it passed or found nothing for that stage.
CREATE FUNCTION compliance_target_stage(p_target text) RETURNS stage_name
LANGUAGE sql STABLE AS $$
  SELECT CASE p_target WHEN 'script' THEN 'script_write' WHEN 'frame' THEN 'images'
                       WHEN 'thumbnail' THEN 'thumbnail' ELSE 'metadata' END::stage_name
$$;

CREATE FUNCTION compliance_feedback(p_video bigint, p_stage text) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT string_agg(format('- %s (%s): %s Fix: %s', f ->> 'category', f ->> 'target', f ->> 'detail', f ->> 'fix'), E'\n')
    FROM (SELECT findings FROM compliance_checks WHERE video_id = p_video ORDER BY id DESC LIMIT 1) c,
         jsonb_array_elements(c.findings) f
   WHERE compliance_target_stage(f ->> 'target') = p_stage::stage_name
$$;

-- Records one run of the compliance stage and returns the stage outcome. Input {video_id, stage_run_id, findings,
-- video_sha256, metadata_sha256, thumbnail_sha256s, prompt_version, model}.
CREATE FUNCTION compliance_record(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v       videos;
  found_  jsonb := p -> 'findings';
  lim     int := (setting('compliance_fix_limit') #>> '{}')::int;
  prev    compliance_checks;
  n       int := 1;
  target  stage_name;
  outs    jsonb;
BEGIN
  SELECT * INTO v FROM videos WHERE id = (p ->> 'video_id')::bigint FOR UPDATE;
  IF NOT FOUND OR jsonb_typeof(found_) IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'invalid_input: compliance_record needs a video and a findings array';
  END IF;
  -- A round follows a failed check that still had rounds left; after a pass or the last round it starts again.
  SELECT * INTO prev FROM compliance_checks WHERE video_id = v.id ORDER BY id DESC LIMIT 1;
  IF prev.verdict = 'fail' AND prev.round <= lim THEN n := prev.round + 1; END IF;

  INSERT INTO compliance_checks (video_id, channel_id, stage_run_id, verdict, round, findings, video_sha256, metadata_sha256,
                                 thumbnail_sha256s, prompt_version, model)
  VALUES (v.id, v.channel_id, (p ->> 'stage_run_id')::bigint, CASE WHEN found_ = '[]'::jsonb THEN 'pass' ELSE 'fail' END, n,
          found_, p ->> 'video_sha256', p ->> 'metadata_sha256',
          ARRAY(SELECT x FROM jsonb_array_elements_text(p -> 'thumbnail_sha256s') x ORDER BY x),
          p ->> 'prompt_version', p ->> 'model');

  -- A flagged picture gets its replacement prompt; content_updated_at makes images and clips redo only that scene.
  UPDATE scenes s SET visual_prompt = x.prompt, content_updated_at = now()
    FROM (SELECT DISTINCT ON (scene_no) (f ->> 'scene_no')::int AS scene_no, f ->> 'replacement_prompt' AS prompt
            FROM jsonb_array_elements(found_) f
           WHERE f ->> 'target' = 'frame' AND f ->> 'scene_no' IS NOT NULL AND coalesce(f ->> 'replacement_prompt', '') <> ''
           ORDER BY scene_no) x
   WHERE s.video_id = v.id AND s.scene_no = x.scene_no;

  outs := jsonb_build_object('verdict', CASE WHEN found_ = '[]'::jsonb THEN 'pass' ELSE 'fail' END, 'findings', found_, 'round', n);
  IF found_ = '[]'::jsonb THEN
    RETURN jsonb_build_object('outcome', 'succeeded', 'error', NULL, 'outputs', outs);
  END IF;
  IF n <= lim THEN
    SELECT min(compliance_target_stage(f ->> 'target')) INTO target FROM jsonb_array_elements(found_) f;
    RETURN jsonb_build_object('outcome', 'send_back', 'error', NULL, 'outputs', outs, 'send_back_to', target,
      'feedback', jsonb_build_object('from_stage', 'compliance', 'issues', (SELECT jsonb_agg(jsonb_build_object(
         'kind', f ->> 'category', 'detail', concat_ws(' Fix: ', f ->> 'detail', f ->> 'fix'))) FROM jsonb_array_elements(found_) f)));
  END IF;
  RETURN jsonb_build_object('outcome', 'failed', 'outputs', outs, 'error', jsonb_build_object('retryable', false,
    'code', 'compliance_failed', 'message', left((SELECT string_agg(format('%s in %s: %s', f ->> 'category', f ->> 'target', f ->> 'detail'), '; ')
      FROM jsonb_array_elements(found_) f), 900), 'provider', NULL, 'http_status', NULL));
END;
$$;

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
    -- compliance_record() already bounds the compliance rounds, so they always get new attempts: the count below
    -- would stop renewing them after an Operator retry (spec 028).
    IF r.stage = 'compliance' OR (SELECT count(*) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = r.stage AND s.outputs ->> 'send_back_to' = target::text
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

CREATE OR REPLACE FUNCTION publication_check(p_video bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v videos;
  a approvals;
  h record;
  p publications;
BEGIN
  SELECT * INTO v FROM videos WHERE id = p_video;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'code', 'invalid_input', 'message', 'unknown video');
  END IF;
  SELECT * INTO p FROM publications WHERE video_id = p_video;
  SELECT * INTO a FROM approvals WHERE subject_type = 'video' AND video_id = p_video AND NOT is_void
     AND decision IN ('approve_publish_now', 'approve_publish_at', 'approve_keep_private');
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'code', 'approval_invalid', 'message', 'there is no standing approval for this video',
                              'publication', to_jsonb(p));
  END IF;
  IF v.status NOT IN ('approved', 'publishing') THEN
    RETURN jsonb_build_object('ok', false, 'code', 'not_approved', 'message', 'the video is ' || v.status, 'publication', to_jsonb(p));
  END IF;
  SELECT * INTO h FROM video_review_hashes(p_video);
  IF h.video_sha256 IS DISTINCT FROM a.video_sha256 OR h.metadata_sha256 IS DISTINCT FROM a.metadata_sha256 THEN
    RETURN jsonb_build_object('ok', false, 'code', 'approval_invalid',
                              'message', 'the video or its metadata changed after the approval', 'publication', to_jsonb(p));
  END IF;
  -- Spec 028: nothing is uploaded without a passing check of the stored files.
  IF p.youtube_video_id IS NULL AND NOT compliance_ok(p_video) THEN
    RETURN jsonb_build_object('ok', false, 'code', 'compliance_missing',
                              'message', 'the video has not passed the compliance check', 'publication', to_jsonb(p));
  END IF;
  RETURN jsonb_build_object('ok', true, 'code', NULL, 'message', NULL, 'publication', to_jsonb(p),
    'approval', jsonb_build_object('id', a.id, 'decision', a.decision, 'publish_at', a.publish_at,
                                   'contains_synthetic_media', a.contains_synthetic_media,
                                   'video_sha256', a.video_sha256, 'metadata_sha256', a.metadata_sha256));
END;
$$;

CREATE OR REPLACE FUNCTION record_video_decision(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  reviewer text := nullif(setting('operator_name') #>> '{}', '');
  tz       text := nullif(setting('timezone') #>> '{}', '');
  v        videos;
  h        record;
  d        text := p ->> 'decision';
  why      text := nullif(btrim(coalesce(p ->> 'reason', '')), '');
  at_ts    timestamptz;
  a_id     bigint;
  ev       bigint;
  new_st   video_status;
BEGIN
  IF reviewer IS NULL THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'operator_name_missing', 'Set the reviewer name in Settings first.'));
  END IF;
  IF d IS NULL OR d NOT IN ('approve_publish_now', 'approve_publish_at', 'approve_keep_private', 'reject') THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Unknown decision.'));
  END IF;
  SELECT * INTO v FROM videos WHERE id = (p ->> 'subject_id')::bigint FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'No video with ID ' || (p ->> 'subject_id') || '.'));
  END IF;
  IF v.status <> 'ready_for_review' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'not_pending', 'This video is not waiting for review; it is ' || v.status || '.'));
  END IF;
  SELECT * INTO h FROM video_review_hashes(v.id);
  IF h.video_sha256 IS NULL OR h.metadata_sha256 IS NULL
     OR h.video_sha256 IS DISTINCT FROM p ->> 'video_sha256' OR h.metadata_sha256 IS DISTINCT FROM p ->> 'metadata_sha256' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'hash_mismatch', 'This video changed since you opened it.'));
  END IF;
  IF d <> 'reject' AND NOT compliance_ok(v.id) THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'compliance_missing', 'This video has not passed the compliance check, so it cannot be approved.'));
  END IF;
  IF d = 'reject' AND (why IS NULL OR length(why) NOT BETWEEN 3 AND 500) THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'A rejection needs a reason of 3 to 500 characters.'));
  END IF;
  IF d <> 'reject' AND jsonb_typeof(p -> 'contains_synthetic_media') IS DISTINCT FROM 'boolean' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'contains_synthetic_media must be true or false.'));
  END IF;
  IF d = 'approve_publish_at' THEN
    IF tz IS NULL THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'settings_invalid', 'Set the timezone setting first.'));
    END IF;
    BEGIN
      at_ts := (p ->> 'publish_at')::timestamp AT TIME ZONE tz;
    EXCEPTION WHEN others THEN at_ts := NULL;
    END;
    IF at_ts IS NULL OR at_ts <= now() THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'publish_at must be a date and time in the future.'));
    END IF;
  END IF;

  INSERT INTO approvals (subject_type, video_id, channel_id, decision, publish_at, contains_synthetic_media, reviewer,
                         reason, video_sha256, metadata_sha256, decided_at)
  VALUES ('video', v.id, v.channel_id, d::approval_decision, at_ts, (p ->> 'contains_synthetic_media')::boolean, reviewer,
          why, h.video_sha256, h.metadata_sha256, now())
  RETURNING id INTO a_id;
  new_st := CASE WHEN d = 'reject' THEN 'rejected' ELSE 'approved' END;
  UPDATE videos SET status = new_st, current_stage = 'upload', next_attempt_at = NULL WHERE id = v.id;
  IF d = 'reject' AND v.topic_id IS NOT NULL THEN
    UPDATE topics SET rejection_reason = why WHERE id = v.topic_id;
  END IF;
  ev := log_event('info', 'operator_action', v.channel_id, v.id, NULL, format('Video %s %s', v.id, new_st),
                  jsonb_build_object('source', 'web', 'decision', d, 'subject_type', 'video', 'subject_id', v.id,
                                     'approval_id', a_id, 'reviewer', reviewer, 'reason', why, 'publish_at', at_ts,
                                     'n8n_execution_id', p ->> 'execution_id'));
  RETURN jsonb_build_object('refuse', NULL, 'approval_id', a_id, 'status', new_st, 'event_id', ev);
END;
$$;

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
    ('publishing', 'published'), ('publishing', 'failed'),
    -- Spec 028: videos not yet uploaded go back to be checked.
    ('ready_for_review', 'producing'), ('approved', 'producing'), ('publishing', 'producing')
  )
$function$;

-- Videos not yet uploaded are checked before they go on (FR-2813). Those waiting for review or approved lose their
-- approval; failed or budget-blocked ones past validation keep their status and resume at the check.
CREATE TEMP TABLE compliance_recheck ON COMMIT DROP AS
  SELECT id, status FROM videos v
   WHERE (status IN ('ready_for_review', 'approved', 'publishing')
          OR (status IN ('failed', 'budget_blocked') AND current_stage IN ('package', 'review_request', 'upload', 'publish')))
     AND NOT EXISTS (SELECT 1 FROM publications p WHERE p.video_id = v.id AND p.youtube_video_id IS NOT NULL);
UPDATE approvals SET is_void = true WHERE video_id IN (SELECT id FROM compliance_recheck) AND NOT is_void;
UPDATE stage_runs SET status = 'failed', finished_at = now(), error_code = 'interrupted',
       error_message = 'sent back to the compliance check', retryable = true
 WHERE video_id IN (SELECT id FROM compliance_recheck) AND status IN ('pending', 'running', 'waiting');
UPDATE videos v SET current_stage = 'compliance', next_attempt_at = NULL, lease_owner = NULL, lease_expires_at = NULL,
       status = CASE WHEN r.status IN ('failed', 'budget_blocked') THEN v.status ELSE 'producing' END
  FROM compliance_recheck r WHERE r.id = v.id;

-- migrate:down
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

CREATE OR REPLACE FUNCTION publication_check(p_video bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v videos;
  a approvals;
  h record;
  p publications;
BEGIN
  SELECT * INTO v FROM videos WHERE id = p_video;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'code', 'invalid_input', 'message', 'unknown video');
  END IF;
  SELECT * INTO p FROM publications WHERE video_id = p_video;
  SELECT * INTO a FROM approvals WHERE subject_type = 'video' AND video_id = p_video AND NOT is_void
     AND decision IN ('approve_publish_now', 'approve_publish_at', 'approve_keep_private');
  IF NOT FOUND THEN
    RETURN jsonb_build_object('ok', false, 'code', 'approval_invalid', 'message', 'there is no standing approval for this video',
                              'publication', to_jsonb(p));
  END IF;
  IF v.status NOT IN ('approved', 'publishing') THEN
    RETURN jsonb_build_object('ok', false, 'code', 'not_approved', 'message', 'the video is ' || v.status, 'publication', to_jsonb(p));
  END IF;
  SELECT * INTO h FROM video_review_hashes(p_video);
  IF h.video_sha256 IS DISTINCT FROM a.video_sha256 OR h.metadata_sha256 IS DISTINCT FROM a.metadata_sha256 THEN
    RETURN jsonb_build_object('ok', false, 'code', 'approval_invalid',
                              'message', 'the video or its metadata changed after the approval', 'publication', to_jsonb(p));
  END IF;
  RETURN jsonb_build_object('ok', true, 'code', NULL, 'message', NULL, 'publication', to_jsonb(p),
    'approval', jsonb_build_object('id', a.id, 'decision', a.decision, 'publish_at', a.publish_at,
                                   'contains_synthetic_media', a.contains_synthetic_media,
                                   'video_sha256', a.video_sha256, 'metadata_sha256', a.metadata_sha256));
END;
$$;

CREATE OR REPLACE FUNCTION record_video_decision(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  reviewer text := nullif(setting('operator_name') #>> '{}', '');
  tz       text := nullif(setting('timezone') #>> '{}', '');
  v        videos;
  h        record;
  d        text := p ->> 'decision';
  why      text := nullif(btrim(coalesce(p ->> 'reason', '')), '');
  at_ts    timestamptz;
  a_id     bigint;
  ev       bigint;
  new_st   video_status;
BEGIN
  IF reviewer IS NULL THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'operator_name_missing', 'Set the reviewer name in Settings first.'));
  END IF;
  IF d IS NULL OR d NOT IN ('approve_publish_now', 'approve_publish_at', 'approve_keep_private', 'reject') THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Unknown decision.'));
  END IF;
  SELECT * INTO v FROM videos WHERE id = (p ->> 'subject_id')::bigint FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'No video with ID ' || (p ->> 'subject_id') || '.'));
  END IF;
  IF v.status <> 'ready_for_review' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'not_pending', 'This video is not waiting for review; it is ' || v.status || '.'));
  END IF;
  SELECT * INTO h FROM video_review_hashes(v.id);
  IF h.video_sha256 IS NULL OR h.metadata_sha256 IS NULL
     OR h.video_sha256 IS DISTINCT FROM p ->> 'video_sha256' OR h.metadata_sha256 IS DISTINCT FROM p ->> 'metadata_sha256' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'hash_mismatch', 'This video changed since you opened it.'));
  END IF;
  IF d = 'reject' AND (why IS NULL OR length(why) NOT BETWEEN 3 AND 500) THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'A rejection needs a reason of 3 to 500 characters.'));
  END IF;
  IF d <> 'reject' AND jsonb_typeof(p -> 'contains_synthetic_media') IS DISTINCT FROM 'boolean' THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'contains_synthetic_media must be true or false.'));
  END IF;
  IF d = 'approve_publish_at' THEN
    IF tz IS NULL THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(422, 'settings_invalid', 'Set the timezone setting first.'));
    END IF;
    BEGIN
      at_ts := (p ->> 'publish_at')::timestamp AT TIME ZONE tz;
    EXCEPTION WHEN others THEN at_ts := NULL;
    END;
    IF at_ts IS NULL OR at_ts <= now() THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'publish_at must be a date and time in the future.'));
    END IF;
  END IF;

  INSERT INTO approvals (subject_type, video_id, channel_id, decision, publish_at, contains_synthetic_media, reviewer,
                         reason, video_sha256, metadata_sha256, decided_at)
  VALUES ('video', v.id, v.channel_id, d::approval_decision, at_ts, (p ->> 'contains_synthetic_media')::boolean, reviewer,
          why, h.video_sha256, h.metadata_sha256, now())
  RETURNING id INTO a_id;
  new_st := CASE WHEN d = 'reject' THEN 'rejected' ELSE 'approved' END;
  UPDATE videos SET status = new_st, current_stage = 'upload', next_attempt_at = NULL WHERE id = v.id;
  IF d = 'reject' AND v.topic_id IS NOT NULL THEN
    UPDATE topics SET rejection_reason = why WHERE id = v.topic_id;
  END IF;
  ev := log_event('info', 'operator_action', v.channel_id, v.id, NULL, format('Video %s %s', v.id, new_st),
                  jsonb_build_object('source', 'web', 'decision', d, 'subject_type', 'video', 'subject_id', v.id,
                                     'approval_id', a_id, 'reviewer', reviewer, 'reason', why, 'publish_at', at_ts,
                                     'n8n_execution_id', p ->> 'execution_id'));
  RETURN jsonb_build_object('refuse', NULL, 'approval_id', a_id, 'status', new_st, 'event_id', ev);
END;
$$;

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

DROP FUNCTION IF EXISTS compliance_record(jsonb);
DROP FUNCTION IF EXISTS compliance_feedback(bigint, text);
DROP FUNCTION IF EXISTS compliance_target_stage(text);
DROP FUNCTION IF EXISTS compliance_ok(bigint);
DROP FUNCTION IF EXISTS compliance_thumbnails(bigint);
DELETE FROM provider_configs WHERE capability = 'llm' AND route = 'compliance';
UPDATE settings SET value = value - 'compliance' WHERE key = 'stage_workflows';
UPDATE settings SET value = (value - 'compliance/youtube') || '{"metadata/write": 1, "thumbnail/text": 1}'::jsonb
 WHERE key = 'prompt_versions';
DELETE FROM settings WHERE key IN ('compliance_fix_limit', 'compliance_cap_usd', 'compliance_blocked_domains');
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_compliance_values;
DROP FUNCTION IF EXISTS settings_compliance_value_valid(text, jsonb);
DROP TABLE IF EXISTS compliance_checks;
