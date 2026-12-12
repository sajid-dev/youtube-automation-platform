-- migrate:up
-- Operator admin dashboard (T131; spec FR-1712, FR-1715; constitution v1.2.0 XII): the ui-operations controls.

-- backup_requested_at: set by the request_backup control; the backup service takes a backup when it is newer
-- than its last backup (scripts/backup-loop.sh).
INSERT INTO settings (key, value) VALUES ('backup_requested_at', 'null') ON CONFLICT (key) DO NOTHING;

-- ui-operations: one control. Input {action, subject_ids?, execution_id}. Returns {refuse: [http, code, message]}
-- or {refuse: null, ...}. run_daily_plan, run_housekeeping and check_all_channels are only recorded here; the
-- workflow then runs them.
CREATE FUNCTION operator_operation(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  what    text := p ->> 'action';
  ids     bigint[];
  vid     bigint;
  r       jsonb;
  results jsonb := '[]';
  out     jsonb;
BEGIN
  IF what IN ('retry_videos', 'abandon_videos') THEN
    BEGIN
      ids := ARRAY(SELECT DISTINCT x::bigint FROM jsonb_array_elements_text(p -> 'subject_ids') x);
    EXCEPTION WHEN others THEN ids := NULL;
    END;
    IF ids IS NULL OR cardinality(ids) NOT BETWEEN 1 AND 50 THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Give 1 to 50 video IDs.'));
    END IF;
    -- Each video exactly as the single action (BR-1703); one refusal does not stop the others.
    FOREACH vid IN ARRAY ids LOOP
      r := operator_recover(jsonb_build_object('action', CASE WHEN what = 'retry_videos' THEN 'retry_video' ELSE 'abandon_video' END,
                                               'video_id', vid, 'execution_id', p ->> 'execution_id'));
      results := results || jsonb_build_object('video_id', vid, 'ok', r -> 'refuse' IS NULL OR jsonb_typeof(r -> 'refuse') = 'null',
        'status', r ->> 'status', 'code', r -> 'refuse' ->> 1, 'message', coalesce(r -> 'refuse' ->> 2, r ->> 'message'));
    END LOOP;
    RETURN jsonb_build_object('refuse', NULL, 'results', results,
                              'ok', NOT EXISTS (SELECT 1 FROM jsonb_array_elements(results) x WHERE NOT (x ->> 'ok')::boolean));
  END IF;

  IF what = 'pause_production' OR what = 'resume_production' THEN
    UPDATE settings SET value = to_jsonb(what = 'resume_production') WHERE key = 'scheduler_enabled';
    IF NOT FOUND THEN
      INSERT INTO settings (key, value) VALUES ('scheduler_enabled', to_jsonb(what = 'resume_production'));
    END IF;
    out := jsonb_build_object('scheduler_enabled', what = 'resume_production',
                              'message', CASE WHEN what = 'resume_production' THEN 'Production resumed.' ELSE 'Production paused.' END);
  ELSIF what = 'request_backup' THEN
    UPDATE settings SET value = to_jsonb(to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')) WHERE key = 'backup_requested_at';
    out := jsonb_build_object('message', 'A backup will be taken within about a minute.');
  ELSIF what = 'run_daily_plan' THEN
    out := jsonb_build_object('date', to_char(budget_today(), 'YYYY-MM-DD'), 'message', 'Today''s plan was run.');
  ELSIF what = 'run_housekeeping' THEN
    out := jsonb_build_object('message', 'Housekeeping started.');
  ELSIF what = 'check_all_channels' THEN
    out := jsonb_build_object('message', 'Authorization check started for every channel.');
  ELSE
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Unknown action.'));
  END IF;
  PERFORM log_event('info', 'operator_action', NULL, NULL, NULL, out ->> 'message',
                    jsonb_build_object('source', 'web', 'action', what, 'n8n_execution_id', p ->> 'execution_id'));
  RETURN out || jsonb_build_object('refuse', NULL, 'ok', true);
END;
$$;

-- migrate:down
DROP FUNCTION IF EXISTS operator_operation(jsonb);
DELETE FROM settings WHERE key = 'backup_requested_at';
