-- migrate:up
-- Spec 029: the Operator reports a strike, restriction or removal on an uploaded video; an analysis is stored on
-- the video and proposes lessons that guide later videos only once approved (specs/029-violation-reports/data-model.md).

CREATE TABLE violation_reports (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  video_id        bigint NOT NULL REFERENCES videos (id),
  channel_id      bigint NOT NULL REFERENCES channels (id),
  platform        text NOT NULL DEFAULT 'youtube' CHECK (platform = 'youtube'),
  violation_type  text NOT NULL CHECK (violation_type IN ('strike', 'restriction', 'removal', 'other')),
  notice          text NOT NULL CHECK (char_length(notice) BETWEEN 10 AND 5000),
  comment         text NULL CHECK (char_length(comment) <= 1000),
  status          text NOT NULL DEFAULT 'analyzing' CHECK (status IN ('analyzing', 'ready', 'failed')),
  report          jsonb NULL,
  error           jsonb NULL,
  embedding       vector(1024) NULL,
  embedding_model text NULL,
  prompt_version  text NULL,
  model           text NULL,
  reported_by     text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  started_at      timestamptz NOT NULL DEFAULT now(),
  analyzed_at     timestamptz NULL,
  CHECK ((status = 'ready') = (report IS NOT NULL))
);
CREATE INDEX violation_reports_video ON violation_reports (video_id, id);
CREATE UNIQUE INDEX violation_reports_one_running ON violation_reports (video_id) WHERE status = 'analyzing';

CREATE TABLE violation_lessons (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  report_id  bigint NOT NULL REFERENCES violation_reports (id),
  channel_id bigint NULL REFERENCES channels (id), -- NULL: all channels
  text       text NOT NULL CHECK (char_length(text) BETWEEN 10 AND 300),
  status     text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected')),
  decided_by text NULL,
  decided_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX violation_lessons_report ON violation_lessons (report_id, id);

-- violation_cap_usd: what all calls of one analysis may cost together.
ALTER TABLE settings ADD CONSTRAINT settings_violation_values CHECK (
  CASE WHEN key <> 'violation_cap_usd' THEN true
       WHEN jsonb_typeof(value) = 'number' THEN value::numeric > 0
       ELSE false END);
INSERT INTO settings (key, value) VALUES ('violation_cap_usd', '2.00') ON CONFLICT (key) DO NOTHING;

UPDATE settings SET value = value || '{"violation/policies": 1, "violation/analyze": 1, "topic/candidates": 2,
  "script/write": 2, "storyboard/plan": 2, "thumbnail/text": 3, "metadata/write": 3, "compliance/youtube": 2}'::jsonb
 WHERE key = 'prompt_versions';

CREATE FUNCTION violation_refusal(p_status int, p_code text, p_message text) RETURNS jsonb
LANGUAGE sql IMMUTABLE AS $$ SELECT jsonb_build_object('refuse', jsonb_build_array(p_status, p_code, p_message)) $$;

-- Input {video_id, violation_type, notice, comment?}. Returns {report_id} or {refuse}.
CREATE FUNCTION violation_report_create(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v        videos;
  kind     text := p ->> 'violation_type';
  notice_  text := btrim(coalesce(p ->> 'notice', ''));
  comment_ text := nullif(btrim(coalesce(p ->> 'comment', '')), '');
  rid      bigint;
BEGIN
  SELECT * INTO v FROM videos WHERE id = (p ->> 'video_id')::bigint FOR UPDATE;
  IF NOT FOUND THEN RETURN violation_refusal(404, 'not_found', 'This video does not exist.'); END IF;
  IF kind IS NULL OR kind NOT IN ('strike', 'restriction', 'removal', 'other')
     OR char_length(notice_) NOT BETWEEN 10 AND 5000 OR coalesce(char_length(comment_), 0) > 1000 THEN
    RETURN violation_refusal(400, 'invalid_input', 'Give the violation type and the notice (10 to 5,000 characters).');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM publications x WHERE x.video_id = v.id AND x.youtube_video_id IS NOT NULL) THEN
    RETURN violation_refusal(422, 'not_uploaded', 'Only a video this app uploaded can be reported.');
  END IF;
  IF EXISTS (SELECT 1 FROM violation_reports r WHERE r.video_id = v.id AND r.status = 'analyzing') THEN
    RETURN violation_refusal(409, 'analysis_running', 'A report on this video is still being analyzed.');
  END IF;
  INSERT INTO violation_reports (video_id, channel_id, violation_type, notice, comment, reported_by)
  VALUES (v.id, v.channel_id, kind, notice_, comment_, coalesce(web_actor() ->> 'username', 'operator'))
  RETURNING id INTO rid;
  -- The analysis may fetch the files again from Drive: let housekeeping remove them after the retention period.
  UPDATE videos SET work_cleaned_at = NULL WHERE id = v.id;
  PERFORM log_event('warning', 'violation_reported', v.channel_id, v.id, NULL, format('A %s was reported', kind),
                    jsonb_build_object('report_id', rid));
  RETURN jsonb_build_object('report_id', rid);
END;
$$;

-- A failed analysis, or one still 'analyzing' after 15 minutes (its execution died), can be started again.
CREATE FUNCTION violation_report_retry(p_report bigint) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  r violation_reports;
BEGIN
  SELECT * INTO r FROM violation_reports WHERE id = p_report FOR UPDATE;
  IF NOT FOUND THEN RETURN violation_refusal(404, 'not_found', 'This report does not exist.'); END IF;
  IF r.status = 'ready' OR (r.status = 'analyzing' AND r.started_at > now() - interval '15 minutes') THEN
    RETURN violation_refusal(409, 'analysis_running', 'Only a failed or stopped analysis can be started again.');
  END IF;
  IF EXISTS (SELECT 1 FROM violation_reports x WHERE x.video_id = r.video_id AND x.id <> r.id AND x.status = 'analyzing') THEN
    RETURN violation_refusal(409, 'analysis_running', 'A report on this video is still being analyzed.');
  END IF;
  UPDATE violation_reports SET status = 'analyzing', error = NULL, started_at = now() WHERE id = r.id;
  UPDATE videos SET work_cleaned_at = NULL WHERE id = r.video_id;
  RETURN jsonb_build_object('report_id', r.id);
END;
$$;

-- Input {report_id, report, lessons, embedding?, embedding_model?, prompt_version, model}.
CREATE FUNCTION violation_record(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  r violation_reports;
BEGIN
  SELECT * INTO r FROM violation_reports WHERE id = (p ->> 'report_id')::bigint FOR UPDATE;
  IF NOT FOUND OR jsonb_typeof(p -> 'report') IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION 'invalid_input: violation_record needs a report';
  END IF;
  UPDATE violation_reports SET status = 'ready', report = p -> 'report', error = NULL, analyzed_at = now(),
         embedding = CASE WHEN jsonb_typeof(p -> 'embedding') = 'array' THEN (p ->> 'embedding')::vector END,
         embedding_model = CASE WHEN jsonb_typeof(p -> 'embedding') = 'array' THEN p ->> 'embedding_model' END,
         prompt_version = p ->> 'prompt_version', model = p ->> 'model'
   WHERE id = r.id;
  DELETE FROM violation_lessons WHERE report_id = r.id AND status = 'proposed';
  INSERT INTO violation_lessons (report_id, channel_id, text)
  SELECT r.id, r.channel_id, left(btrim(x), 300)
    FROM (SELECT x FROM jsonb_array_elements_text(coalesce(p -> 'lessons', '[]')) WITH ORDINALITY t (x, n)
           WHERE char_length(btrim(x)) >= 10 ORDER BY n LIMIT 5) l;
  PERFORM log_event('info', 'violation_analyzed', r.channel_id, r.video_id, NULL, 'The violation report is ready',
                    jsonb_build_object('report_id', r.id));
  RETURN jsonb_build_object('report_id', r.id);
END;
$$;

CREATE FUNCTION violation_fail(p_report bigint, p_error jsonb) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  r violation_reports;
BEGIN
  UPDATE violation_reports SET status = 'failed', error = p_error WHERE id = p_report AND status = 'analyzing'
  RETURNING * INTO r;
  IF FOUND THEN
    PERFORM log_event('error', 'violation_analysis_failed', r.channel_id, r.video_id, NULL,
                      format('The violation analysis failed: %s', p_error ->> 'message'), jsonb_build_object('report_id', r.id, 'error', p_error));
  END IF;
END;
$$;

-- Up to 3 earlier reports of the same channel that mean nearly the same (constitution IV: never another channel).
CREATE FUNCTION violation_similar(p_report bigint, p_embedding jsonb, p_model text) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT coalesce(jsonb_agg(jsonb_build_object('report_id', s.id, 'video_id', s.video_id, 'issue', s.issue) ORDER BY s.similarity DESC), '[]')
    FROM (SELECT o.id, o.video_id, o.report ->> 'issue' AS issue, 1 - (o.embedding <=> (p_embedding::text)::vector) AS similarity
            FROM violation_reports me
            JOIN violation_reports o ON o.channel_id = me.channel_id AND o.id < me.id AND o.status = 'ready'
                 AND o.embedding IS NOT NULL AND o.embedding_model = p_model
           WHERE me.id = p_report AND jsonb_typeof(p_embedding) = 'array'
             AND 1 - (o.embedding <=> (p_embedding::text)::vector) >= 0.75
           ORDER BY similarity DESC LIMIT 3) s
$$;

-- Input {lesson_id, decision: approve | reject, text?, scope?: channel | all}. A decision can be changed later.
CREATE FUNCTION violation_lesson_decide(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  l       violation_lessons;
  r       violation_reports;
  verdict text := p ->> 'decision';
  scope_  text := p ->> 'scope';
  text_   text := nullif(btrim(coalesce(p ->> 'text', '')), '');
BEGIN
  SELECT * INTO l FROM violation_lessons WHERE id = (p ->> 'lesson_id')::bigint FOR UPDATE;
  IF NOT FOUND THEN RETURN violation_refusal(404, 'not_found', 'This lesson does not exist.'); END IF;
  IF verdict IS NULL OR verdict NOT IN ('approve', 'reject') OR coalesce(scope_, 'channel') NOT IN ('channel', 'all')
     OR (text_ IS NOT NULL AND char_length(text_) NOT BETWEEN 10 AND 300) THEN
    RETURN violation_refusal(400, 'invalid_input', 'Approve or reject the lesson; its text has 10 to 300 characters.');
  END IF;
  SELECT * INTO r FROM violation_reports WHERE id = l.report_id;
  UPDATE violation_lessons SET
         status = CASE verdict WHEN 'approve' THEN 'approved' ELSE 'rejected' END,
         text = CASE WHEN verdict = 'approve' THEN coalesce(text_, l.text) ELSE l.text END,
         channel_id = CASE WHEN verdict <> 'approve' OR scope_ IS NULL THEN l.channel_id WHEN scope_ = 'all' THEN NULL ELSE r.channel_id END,
         decided_by = coalesce(web_actor() ->> 'username', 'operator'), decided_at = now()
   WHERE id = l.id;
  PERFORM log_event('info', 'violation_lesson_decided', r.channel_id, r.video_id, NULL,
                    format('A lesson was %s', CASE verdict WHEN 'approve' THEN 'approved' ELSE 'rejected' END),
                    jsonb_build_object('lesson_id', l.id, 'report_id', r.id, 'scope', scope_));
  RETURN jsonb_build_object('lesson_id', l.id);
END;
$$;

-- The {{lessons}} of the generation and compliance prompts.
-- shortcut: the newest 20 approved lessons; summarize or group them if a channel ever collects more.
CREATE FUNCTION violation_lessons_text(p_channel bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT coalesce(string_agg('- ' || l.text, E'\n' ORDER BY l.decided_at DESC, l.id DESC), 'none')
    FROM (SELECT id, text, decided_at FROM violation_lessons
           WHERE status = 'approved' AND (channel_id IS NULL OR channel_id = p_channel)
           ORDER BY decided_at DESC, id DESC LIMIT 20) l
$$;

-- migrate:down
DROP FUNCTION IF EXISTS violation_lessons_text(bigint);
DROP FUNCTION IF EXISTS violation_lesson_decide(jsonb);
DROP FUNCTION IF EXISTS violation_similar(bigint, jsonb, text);
DROP FUNCTION IF EXISTS violation_fail(bigint, jsonb);
DROP FUNCTION IF EXISTS violation_record(jsonb);
DROP FUNCTION IF EXISTS violation_report_retry(bigint);
DROP FUNCTION IF EXISTS violation_report_create(jsonb);
DROP FUNCTION IF EXISTS violation_refusal(int, text, text);
UPDATE settings SET value = (value - 'violation/policies' - 'violation/analyze')
  || '{"topic/candidates": 1, "script/write": 1, "storyboard/plan": 1, "thumbnail/text": 2, "metadata/write": 2,
       "compliance/youtube": 1}'::jsonb
 WHERE key = 'prompt_versions';
DELETE FROM settings WHERE key = 'violation_cap_usd';
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_violation_values;
DROP TABLE IF EXISTS violation_lessons;
DROP TABLE IF EXISTS violation_reports;
