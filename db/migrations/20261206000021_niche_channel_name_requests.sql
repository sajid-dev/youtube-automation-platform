-- migrate:up
-- More channel names on request (spec FR-209, 2026-12-06): the Operator asks the AI for more channel
-- name suggestions for a recommended niche, or an approved one without a channel, from the web
-- application (action suggest_channel_names). main-niche-names asks cap-llm (prompt niche/channel_names)
-- and keeps only new names that are free; a niche keeps at most 10 suggestions, newest first.
ALTER TABLE niches DROP CONSTRAINT niches_channel_name_suggestions_check;
ALTER TABLE niches ADD CONSTRAINT niches_channel_name_suggestions_check CHECK (cardinality(channel_name_suggestions) <= 10);

-- Starts a name request for a niche (ui-review-decision). One request per niche at a time: one counts as
-- running for 10 minutes after its start event unless it logged suggested or failed. Returns
-- {start, niche_id, run_key, http_status, body} with body as the web action's answer.
CREATE FUNCTION start_niche_channel_names(p_niche bigint, p_execution_id text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_status text;
  v_running text;
  v_key text;
  refuse jsonb;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('ytauto:niche_names'), p_niche::int);
  SELECT status::text INTO v_status FROM niches WHERE id = p_niche;
  IF NOT FOUND THEN
    refuse := jsonb_build_array(400, 'invalid_input', format('No niche with ID %s.', p_niche), false);
  ELSIF v_status NOT IN ('recommended', 'approved') THEN
    refuse := jsonb_build_array(409, 'not_pending', format('The niche is %s; its channel name can no longer change.', v_status), false);
  ELSIF EXISTS (SELECT 1 FROM channels c WHERE c.niche_id = p_niche AND c.status <> 'system') THEN
    refuse := jsonb_build_array(409, 'channel_registered', 'A channel is already registered for this niche; its name is the channel''s display name.', false);
  ELSE
    SELECT s.data ->> 'run_key' INTO v_running FROM events s
     WHERE s.type = 'niche_channel_names_started' AND (s.data ->> 'niche_id')::bigint = p_niche
       AND s.created_at > now() - interval '10 minutes'
       AND NOT EXISTS (SELECT 1 FROM events f WHERE f.type IN ('niche_channel_names_suggested', 'niche_channel_names_failed')
                         AND f.data ->> 'run_key' = s.data ->> 'run_key')
     LIMIT 1;
    IF v_running IS NOT NULL THEN
      refuse := jsonb_build_array(409, 'names_running', 'The AI is already suggesting names for this niche; they appear here shortly.', true);
    END IF;
  END IF;
  IF refuse IS NOT NULL THEN
    RETURN jsonb_build_object('start', false, 'niche_id', p_niche, 'http_status', refuse -> 0,
      'body', jsonb_build_object('ok', false, 'retryable', refuse -> 3, 'code', refuse -> 1, 'message', refuse -> 2));
  END IF;
  v_key := 'cn-' || p_niche || '-' || to_char(now() AT TIME ZONE 'UTC', 'YYYYMMDD-HH24MISS') || '-' || substr(md5(random()::text), 1, 6);
  PERFORM log_event('info', 'niche_channel_names_started', NULL, NULL, NULL, format('More channel names requested for niche %s', p_niche),
            jsonb_build_object('run_key', v_key, 'niche_id', p_niche, 'source', 'web', 'action', 'suggest_channel_names',
                               'n8n_execution_id', p_execution_id));
  RETURN jsonb_build_object('start', true, 'niche_id', p_niche, 'run_key', v_key, 'http_status', 202,
    'body', jsonb_build_object('ok', true, 'run_key', v_key,
                               'message', 'Asking the AI for more channel names; they appear on this page in a minute.'));
END $$;

-- Keeps the new names of a request (main-niche-names): trimmed, 1-100 characters, a slug of their own (not
-- that of an earlier suggestion, the chosen name or another new name) and free (niche_channel_name_problem);
-- at most 5 per request, put before the earlier suggestions, 10 kept. Logs niche_channel_names_suggested.
CREATE FUNCTION save_niche_channel_names(p_niche bigint, p_names jsonb, p_run_key text, p_cost_usd numeric) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_old text[];
  v_chosen text;
  v_new text[] := '{}';
  v_all text[];
  v_seen text[];
  v_name text;
  ev bigint;
BEGIN
  SELECT channel_name_suggestions, channel_name INTO v_old, v_chosen FROM niches WHERE id = p_niche FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'invalid_input: no niche with ID %', p_niche;
  END IF;
  v_seen := ARRAY(SELECT channel_slug(x) FROM unnest(v_old) x) || channel_slug(v_chosen);
  FOR v_name IN SELECT btrim(e) FROM jsonb_array_elements_text(
                  CASE WHEN jsonb_typeof(p_names) = 'array' THEN p_names ELSE '[]'::jsonb END) e LOOP
    CONTINUE WHEN v_name = '' OR length(v_name) > 100 OR channel_slug(v_name) = '' OR channel_slug(v_name) = ANY(v_seen);
    CONTINUE WHEN niche_channel_name_problem(p_niche, v_name) IS NOT NULL;
    v_new := v_new || v_name;
    v_seen := v_seen || channel_slug(v_name);
    EXIT WHEN cardinality(v_new) >= 5;
  END LOOP;
  v_all := (v_new || v_old)[1:10];
  UPDATE niches SET channel_name_suggestions = v_all WHERE id = p_niche;
  ev := log_event('info', 'niche_channel_names_suggested', NULL, NULL, NULL,
          format('%s new channel names for niche %s', cardinality(v_new), p_niche),
          jsonb_build_object('run_key', p_run_key, 'niche_id', p_niche, 'added', to_jsonb(v_new), 'cost_usd', p_cost_usd));
  RETURN jsonb_build_object('ok', true, 'added', to_jsonb(v_new), 'suggestions', to_jsonb(v_all), 'event_id', ev);
END $$;

UPDATE settings SET value = value || '{"niche/channel_names": 1}'::jsonb WHERE key = 'prompt_versions';

-- migrate:down
UPDATE settings SET value = value - 'niche/channel_names' WHERE key = 'prompt_versions';
DROP FUNCTION IF EXISTS save_niche_channel_names(bigint, jsonb, text, numeric);
DROP FUNCTION IF EXISTS start_niche_channel_names(bigint, text);
UPDATE niches SET channel_name_suggestions = channel_name_suggestions[1:5] WHERE cardinality(channel_name_suggestions) > 5;
ALTER TABLE niches DROP CONSTRAINT niches_channel_name_suggestions_check;
ALTER TABLE niches ADD CONSTRAINT niches_channel_name_suggestions_check CHECK (cardinality(channel_name_suggestions) <= 5);
