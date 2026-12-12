-- migrate:up
-- Milestone 5: rendering, validation, packaging, review request and the daily summary (plan.md §8-§10;
-- data-model.md "settings", "channel_files"; contracts/artifacts.md). Wires the four stage workflows, adds
-- their settings, a record of the Drive files that live outside video folders (manifests and daily summaries,
-- replaced in place: FR-1106), the functions that build cost_report.json, manifest.json and the daily
-- summary from the database (the record is the source of truth: BR-1101), and two outcomes in stage_finish:
-- review_request success makes the video ready_for_review, and a quality_failed error marks it quality_failed.

CREATE FUNCTION settings_render_value_valid(p_key text, v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  t text := coalesce(jsonb_typeof(v), 'missing');
BEGIN
  CASE p_key
    WHEN 'render_quality' THEN
      RETURN t = 'object' AND (v ->> 'crf')::int BETWEEN 14 AND 32 AND (v ->> 'crf')::numeric = trunc((v ->> 'crf')::numeric)
        AND v ->> 'preset' IN ('veryfast', 'faster', 'fast', 'medium');
    WHEN 'render_poll_seconds' THEN
      RETURN t = 'number' AND v::numeric = trunc(v::numeric) AND v::numeric BETWEEN 5 AND 3600;
    WHEN 'quality_thresholds' THEN
      RETURN t = 'object' AND (v ->> 'av_tolerance_ms')::numeric BETWEEN 0 AND 5000
        AND (v ->> 'min_loudness_lufs')::numeric BETWEEN -70 AND 0
        AND (v ->> 'max_silence_ms')::numeric BETWEEN 0 AND 600000;
    ELSE
      RETURN true;
  END CASE;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;
ALTER TABLE settings ADD CONSTRAINT settings_render_values CHECK (settings_render_value_valid(key, value) IS TRUE);

-- render_quality: x264 CRF and preset of render jobs (renderer contract RenderSpec.quality).
-- render_poll_seconds: how long a waiting render stage waits between job polls.
-- quality_thresholds: validation limits (FR-1006); caption timing, duration range and clip limit use the
-- existing caption_tolerance_ms, duration_range_s and clip_limit settings.
INSERT INTO settings (key, value) VALUES
  ('render_quality',      '{"crf": 20, "preset": "medium"}'),
  ('render_poll_seconds', '20'),
  ('quality_thresholds',  '{"av_tolerance_ms": 500, "min_loudness_lufs": -40, "max_silence_ms": 4000}')
ON CONFLICT (key) DO NOTHING;

UPDATE settings SET value = '{"render": "StageRender00001", "validate": "StageValidate001", "package": "StagePackage0001",
                              "review_request": "StageReviewReq01"}'::jsonb || value
 WHERE key = 'stage_workflows';

-- Drive files outside video folders: channel manifests (Daily-Production/<date>/manifest.json), content
-- calendars and the global daily summaries. One row per path keeps the Drive file ID, so storing the file
-- again replaces it in place.
CREATE TABLE channel_files (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  channel_id    bigint NOT NULL REFERENCES channels (id),
  path          text NOT NULL UNIQUE CHECK (path ~ '^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)+$' AND path !~ '(^|/)\.\.?(/|$)'),
  drive_file_id text NULL UNIQUE,
  sha256        text NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  bytes         bigint NULL CHECK (bytes >= 0),
  stored_at     timestamptz NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (stored_at IS NULL OR (drive_file_id IS NOT NULL AND sha256 IS NOT NULL AND bytes IS NOT NULL))
);
CREATE INDEX channel_files_channel ON channel_files (channel_id);
CREATE TRIGGER channel_files_updated_at BEFORE UPDATE ON channel_files
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Files every finished video folder holds (FR-1101): the fixed deliverables, per-scene images, audio and
-- alignments, clips of clip scenes, the render spec, and for Shorts the burn-in captions and vertical thumbnail.
CREATE FUNCTION video_required_files(p_video bigint) RETURNS TABLE (asset_type text, relative_path text)
LANGUAGE sql STABLE AS $$
  SELECT x.t, x.p FROM (VALUES ('script', 'script.md'), ('research_sources', 'research_sources.json'),
         ('storyboard', 'storyboard.json'), ('metadata', 'metadata.json'), ('voiceover', 'voiceover.mp3'),
         ('captions_srt', 'captions.srt'), ('captions_vtt', 'captions.vtt'), ('captions_json', 'captions.json'),
         ('thumbnail', 'thumbnail.png'), ('final_video', 'final_video.mp4'), ('quality_report', 'quality_report.json'),
         ('cost_report', 'cost_report.json'), ('intermediate', 'intermediate/render_spec.json')) x (t, p)
  UNION ALL
  SELECT x.t, x.p FROM videos v, (VALUES ('captions_ass', 'intermediate/captions.ass'), ('thumbnail', 'thumbnail-9x16.png')) x (t, p)
   WHERE v.id = p_video AND v.format = 'short'
  UNION ALL
  SELECT x.t, replace(x.p, 'NN', lpad(s.scene_no::text, 2, '0'))
    FROM scenes s, (VALUES ('image', 'images/scene-NN.png'), ('scene_audio', 'audio/scene-NN.mp3'),
                           ('alignment', 'audio/scene-NN.alignment.json')) x (t, p)
   WHERE s.video_id = p_video
  UNION ALL
  SELECT 'clip', 'video_clips/scene-' || lpad(s.scene_no::text, 2, '0') || '.mp4'
    FROM scenes s WHERE s.video_id = p_video AND s.visual_type = 'clip'
$$;

-- Required files not stored in Drive (no recorded Drive ID), except the ones named (AC-1101).
CREATE FUNCTION video_missing_files(p_video bigint, p_except text[] DEFAULT '{}') RETURNS text[]
LANGUAGE sql STABLE AS $$
  SELECT coalesce(array_agg(r.relative_path ORDER BY r.relative_path), '{}')
    FROM video_required_files(p_video) r
   WHERE r.relative_path <> ALL (p_except)
     AND NOT EXISTS (SELECT 1 FROM assets a WHERE a.video_id = p_video AND a.asset_type = r.asset_type
                        AND a.relative_path = r.relative_path AND a.stored_at IS NOT NULL AND a.drive_file_id IS NOT NULL)
$$;

-- cost_report.json (contracts/artifacts.md): settled cost entries of the video. ledger_usd is videos.spent_usd,
-- maintained by budget_settle; the two must agree to the cent (AC-1402). Open reservations are listed apart.
CREATE FUNCTION video_cost_report(p_video bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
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
$$;

-- manifest.json for one channel and production date (contracts/artifacts.md, FR-1104).
CREATE FUNCTION channel_manifest(p_channel bigint, p_date date) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object('schema_version', 1, 'channel', c.slug, 'date', to_char(p_date, 'YYYY-MM-DD'),
    'generated_at', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'videos', (SELECT coalesce(jsonb_agg(jsonb_build_object(
                 'video_id', v.id, 'sequence_no', v.sequence_no, 'slot_number', v.slot_number, 'format', v.format,
                 'title', coalesce(v.title, t.title), 'status', v.status, 'drive_folder_id', v.drive_folder_id,
                 'youtube_url', p.youtube_url, 'publication_status', p.status, 'cost_usd', v.spent_usd,
                 'reason', coalesce(v.failure_reason, v.skip_reason),
                 'updated_at', to_char(v.updated_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'))
               ORDER BY v.sequence_no NULLS LAST, v.slot_number), '[]')
                 FROM videos v LEFT JOIN topics t ON t.id = v.topic_id LEFT JOIN publications p ON p.video_id = v.id
                WHERE v.channel_id = p_channel AND v.production_date = p_date))
    FROM channels c WHERE c.id = p_channel
$$;

-- Daily-Summaries/<date>.json (contracts/artifacts.md, FR-1104, FR-1408, FR-1409, SC-012).
CREATE FUNCTION daily_summary(p_date date) RETURNS jsonb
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

-- stage_finish (Milestone 3) with the two Milestone 5 outcomes marked below.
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
-- migrate:down
DROP FUNCTION IF EXISTS daily_summary(date);
DROP FUNCTION IF EXISTS channel_manifest(bigint, date);
DROP FUNCTION IF EXISTS video_cost_report(bigint);
DROP FUNCTION IF EXISTS video_missing_files(bigint, text[]);
DROP FUNCTION IF EXISTS video_required_files(bigint);
DROP TABLE IF EXISTS channel_files;
UPDATE settings SET value = value - 'render' - 'validate' - 'package' - 'review_request' WHERE key = 'stage_workflows';
DELETE FROM settings WHERE key IN ('render_quality', 'render_poll_seconds', 'quality_thresholds');
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_render_values;
DROP FUNCTION IF EXISTS settings_render_value_valid(text, jsonb);
-- stage_finish as Milestone 3 defined it.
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
