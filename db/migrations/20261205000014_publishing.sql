-- migrate:up
-- Milestone 6 (T089-T092): video decisions, the approval re-check, the publication record with its status
-- history, and the settings of the upload and publish stages (data-model.md, plan.md sections 5 and 10).

CREATE FUNCTION settings_publish_value_valid(p_key text, v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
  IF p_key = 'publish_poll_seconds' THEN
    RETURN jsonb_typeof(v) = 'number' AND v::numeric = trunc(v::numeric) AND v::numeric BETWEEN 10 AND 3600;
  END IF;
  RETURN true;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;
ALTER TABLE settings ADD CONSTRAINT settings_publish_values CHECK (settings_publish_value_valid(key, value) IS TRUE);

-- publish_poll_seconds: how long a waiting publish stage waits before asking YouTube about processing again.
INSERT INTO settings (key, value) VALUES ('publish_poll_seconds', '120') ON CONFLICT (key) DO NOTHING;
UPDATE settings SET value = '{"upload": "StageUpload00001", "publish": "StagePublish0001"}'::jsonb || value
 WHERE key = 'stage_workflows';

-- An approved video whose upload cannot even start (wrong channel, no attempts left) must be able to fail.
CREATE OR REPLACE FUNCTION video_transition_allowed(from_s video_status, to_s video_status) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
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
$$;

-- The stored hashes of the two files an approval covers (constitution V).
CREATE FUNCTION video_review_hashes(p_video bigint) RETURNS TABLE (video_sha256 text, metadata_sha256 text)
LANGUAGE sql STABLE AS $$
  SELECT (SELECT sha256 FROM assets WHERE video_id = p_video AND asset_type = 'final_video'
             AND relative_path = 'final_video.mp4' AND stored_at IS NOT NULL),
         (SELECT sha256 FROM assets WHERE video_id = p_video AND asset_type = 'metadata'
             AND relative_path = 'metadata.json' AND stored_at IS NOT NULL)
$$;

-- ui-review-decision records a video decision (T089, FR-1201, FR-1203, FR-1204, FR-1206, BR-1201): the shown
-- hashes must still be the stored ones; approval row, video status and event change in one transaction.
-- Input {subject_id, decision, publish_at (local, YYYY-MM-DDTHH:MM), contains_synthetic_media, reason,
-- video_sha256, metadata_sha256, execution_id}. Returns {refuse: [http, code, message]} or
-- {refuse: null, approval_id, status, event_id}.
CREATE FUNCTION record_video_decision(p jsonb) RETURNS jsonb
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

-- The approval re-check made before an upload and before any privacy change (BR-1302, AC-1201): a standing
-- approval exists and both stored hashes still equal the approved ones.
CREATE FUNCTION publication_check(p_video bigint) RETURNS jsonb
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

-- Records the upload intent before anything is sent to YouTube (FR-1304, FR-1604, research R5). The earliest
-- intent without a video ID is kept and returned as prior_intent_at: the stage must then look for that upload
-- before sending the file again. The video becomes publishing.
CREATE FUNCTION publication_begin_upload(p_video bigint) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v     videos;
  chk   jsonb;
  prior timestamptz;
  p     publications;
BEGIN
  SELECT * INTO v FROM videos WHERE id = p_video FOR UPDATE;
  chk := publication_check(p_video);
  IF NOT (chk ->> 'ok')::boolean THEN RETURN chk; END IF;
  SELECT upload_intent_at INTO prior FROM publications WHERE video_id = p_video AND youtube_video_id IS NULL;
  INSERT INTO publications AS x (video_id, channel_id, status, upload_intent_at, attempts)
  VALUES (p_video, v.channel_id, 'uploading', now(), 1)
  ON CONFLICT (video_id) DO UPDATE
     SET attempts = x.attempts + 1, last_error = NULL,
         upload_intent_at = coalesce(x.upload_intent_at, now()),
         status = CASE WHEN x.youtube_video_id IS NULL THEN 'uploading'::publication_status
                       WHEN x.status = 'failed' THEN 'processing'::publication_status ELSE x.status END
  RETURNING * INTO p;
  IF v.status = 'approved' THEN UPDATE videos SET status = 'publishing' WHERE id = p_video; END IF;
  RETURN chk || jsonb_build_object('publication', to_jsonb(p), 'prior_intent_at', prior);
END;
$$;

-- Stores the YouTube video ID and URL as soon as they are known (FR-1304). A second, different ID for the same
-- video is refused: one upload per video.
CREATE FUNCTION publication_uploaded(p_video bigint, p_youtube_id text, p_adopted boolean) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v videos;
  p publications;
BEGIN
  IF coalesce(p_youtube_id, '') !~ '^[A-Za-z0-9_-]{5,64}$' THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'bad YouTube video ID'; END IF;
  SELECT * INTO v FROM videos WHERE id = p_video;
  SELECT * INTO p FROM publications WHERE video_id = p_video FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'no upload intent is recorded'; END IF;
  IF p.youtube_video_id IS NOT NULL AND p.youtube_video_id <> p_youtube_id THEN
    RAISE EXCEPTION 'duplicate_upload' USING DETAIL = format('video %s is already uploaded as %s', p_video, p.youtube_video_id);
  END IF;
  UPDATE publications SET youtube_video_id = p_youtube_id, privacy = 'private', status = 'processing',
         youtube_url = CASE WHEN v.format = 'short' THEN 'https://www.youtube.com/shorts/' ELSE 'https://www.youtube.com/watch?v=' END || p_youtube_id
   WHERE video_id = p_video RETURNING * INTO p;
  PERFORM log_event('info', 'youtube_uploaded', v.channel_id, v.id, 'upload',
                    CASE WHEN p_adopted THEN 'An earlier upload was found on YouTube and adopted.' ELSE 'Uploaded to YouTube as private.' END,
                    jsonb_build_object('youtube_video_id', p_youtube_id, 'adopted', p_adopted));
  RETURN to_jsonb(p);
END;
$$;

-- Applies the outcome of the publish stage after YouTube accepted it: publication public, scheduled or
-- private, and the video published (FR-1303, FR-1307).
CREATE FUNCTION publication_complete(p_video bigint, p_status text, p_publish_at timestamptz) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  p publications;
BEGIN
  IF p_status NOT IN ('public', 'scheduled', 'private') THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'unknown publication status'; END IF;
  UPDATE publications SET status = p_status::publication_status,
         privacy = CASE WHEN p_status = 'public' THEN 'public' ELSE 'private' END,
         publish_at = CASE WHEN p_status = 'scheduled' THEN p_publish_at END,
         processed_at = coalesce(processed_at, now()), published_at = coalesce(published_at, now()), last_error = NULL
   WHERE video_id = p_video AND youtube_video_id IS NOT NULL RETURNING * INTO p;
  IF NOT FOUND THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'the video has not been uploaded'; END IF;
  UPDATE videos SET status = 'published' WHERE id = p_video AND status <> 'published';
  RETURN to_jsonb(p);
END;
$$;

-- FR-1305: every publication status change is an event with its time.
CREATE FUNCTION log_publication_status() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.status = OLD.status THEN RETURN NULL; END IF;
  PERFORM log_event((CASE WHEN NEW.status = 'failed' THEN 'error' ELSE 'info' END)::event_level, 'publication_status',
                    NEW.channel_id, NEW.video_id, NULL, format('Publication is %s.', NEW.status),
                    jsonb_build_object('status', NEW.status, 'previous', CASE WHEN TG_OP = 'UPDATE' THEN OLD.status END,
                                       'youtube_video_id', NEW.youtube_video_id, 'publish_at', NEW.publish_at));
  RETURN NULL;
END;
$$;
CREATE TRIGGER publications_status_log AFTER INSERT OR UPDATE OF status ON publications
  FOR EACH ROW EXECUTE FUNCTION log_publication_status();

-- A video that ends in failed during upload or publishing leaves its publication failed, with the reason.
CREATE FUNCTION fail_publication_with_video() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  UPDATE publications SET status = 'failed', last_error = NEW.failure_reason
   WHERE video_id = NEW.id AND status IN ('queued', 'uploading', 'processing');
  RETURN NULL;
END;
$$;
CREATE TRIGGER videos_fail_publication AFTER UPDATE OF status ON videos
  FOR EACH ROW WHEN (NEW.status = 'failed' AND OLD.status IS DISTINCT FROM 'failed')
  EXECUTE FUNCTION fail_publication_with_video();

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

-- migrate:down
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

DROP TRIGGER IF EXISTS videos_fail_publication ON videos;
DROP FUNCTION IF EXISTS fail_publication_with_video();
DROP TRIGGER IF EXISTS publications_status_log ON publications;
DROP FUNCTION IF EXISTS log_publication_status();
DROP FUNCTION IF EXISTS publication_complete(bigint, text, timestamptz);
DROP FUNCTION IF EXISTS publication_uploaded(bigint, text, boolean);
DROP FUNCTION IF EXISTS publication_begin_upload(bigint);
DROP FUNCTION IF EXISTS publication_check(bigint);
DROP FUNCTION IF EXISTS record_video_decision(jsonb);
DROP FUNCTION IF EXISTS video_review_hashes(bigint);
CREATE OR REPLACE FUNCTION video_transition_allowed(from_s video_status, to_s video_status) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT from_s = to_s OR (from_s, to_s) IN (
    ('planned', 'producing'), ('planned', 'skipped'),
    ('producing', 'budget_blocked'), ('producing', 'quality_failed'), ('producing', 'failed'),
    ('producing', 'skipped'), ('producing', 'ready_for_review'),
    ('budget_blocked', 'producing'), ('budget_blocked', 'abandoned'),
    ('failed', 'producing'), ('failed', 'abandoned'), ('failed', 'publishing'),
    ('quality_failed', 'producing'), ('quality_failed', 'abandoned'),
    ('ready_for_review', 'approved'), ('ready_for_review', 'rejected'),
    ('approved', 'publishing'), ('approved', 'ready_for_review'),
    ('publishing', 'published'), ('publishing', 'failed')
  )
$$;
UPDATE settings SET value = value - 'upload' - 'publish' WHERE key = 'stage_workflows';
DELETE FROM settings WHERE key = 'publish_poll_seconds';
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_publish_values;
DROP FUNCTION IF EXISTS settings_publish_value_valid(text, jsonb);
