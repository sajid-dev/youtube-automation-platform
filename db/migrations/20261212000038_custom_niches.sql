-- migrate:up
-- Custom niches (spec 027): the Operator types a niche and main-niche-discovery researches it; an approved
-- niche gets one AI image (main-niche-image).
ALTER TABLE niches
  ADD COLUMN advice text,
  ADD COLUMN ai_recommends boolean,
  ADD COLUMN image_path text CHECK (image_path LIKE '/work/%');

-- Starts the research of a typed niche (ui-review-decision), under the same lock and 60-minute rule as
-- run_niche_discovery. Returns {start, run_key, niche, http_status, body}.
CREATE FUNCTION start_niche_research(p_name text, p_execution_id text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_name text := btrim(coalesce(p_name, ''));
  v_running text;
  v_key text;
  refuse jsonb;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('ytauto:niche_discovery'));
  IF length(v_name) NOT BETWEEN 3 AND 100 THEN
    refuse := jsonb_build_array(400, 'invalid_input', 'niche_name must be 3 to 100 characters.', false);
  ELSIF EXISTS (SELECT 1 FROM niches WHERE lower(btrim(name)) = lower(v_name)) THEN
    refuse := jsonb_build_array(409, 'name_taken', format('There is already a niche named "%s".', v_name), false);
  ELSE
    SELECT s.data ->> 'run_key' INTO v_running FROM events s
     WHERE s.type = 'niche_discovery_started' AND s.created_at > now() - interval '60 minutes'
       AND NOT EXISTS (SELECT 1 FROM events f WHERE f.type IN ('niche_discovery_completed', 'niche_discovery_failed')
                         AND f.data ->> 'run_key' = s.data ->> 'run_key')
     LIMIT 1;
    IF v_running IS NOT NULL THEN
      refuse := jsonb_build_array(409, 'discovery_running', format('Niche discovery %s is still running; wait for its notification.', v_running), true);
    END IF;
  END IF;
  IF refuse IS NOT NULL THEN
    RETURN jsonb_build_object('start', false, 'niche', v_name, 'http_status', refuse -> 0,
      'body', jsonb_build_object('ok', false, 'retryable', refuse -> 3, 'code', refuse -> 1, 'message', refuse -> 2));
  END IF;
  v_key := 'nd-' || to_char(now() AT TIME ZONE 'UTC', 'YYYYMMDD-HH24MISS') || '-' || substr(md5(random()::text), 1, 6);
  PERFORM log_event('info', 'niche_discovery_started', NULL, NULL, NULL, format('Research of the niche "%s" started', v_name),
            jsonb_build_object('run_key', v_key, 'niche', v_name, 'source', 'web', 'action', 'research_niche',
                               'n8n_execution_id', p_execution_id));
  RETURN jsonb_build_object('start', true, 'run_key', v_key, 'niche', v_name, 'http_status', 202,
    'body', jsonb_build_object('ok', true, 'run_key', v_key,
                               'message', 'Researching the niche; it appears in this list in a few minutes.'));
END $$;

-- Starts the image of an approved niche (ui-review-decision): one paid request per niche at a time and none
-- once it has an image. A request counts as running for 10 minutes unless it logged created or failed.
CREATE FUNCTION start_niche_image(p_niche bigint, p_execution_id text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  n niches;
  v_key text;
  refuse jsonb;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('ytauto:niche_image'), p_niche::int);
  SELECT * INTO n FROM niches WHERE id = p_niche;
  IF NOT FOUND THEN
    refuse := jsonb_build_array(400, 'invalid_input', format('No niche with ID %s.', p_niche), false);
  ELSIF n.status <> 'approved' THEN
    refuse := jsonb_build_array(409, 'not_approved', format('Only an approved niche gets an image; this one is %s.', n.status), false);
  ELSIF n.image_path IS NOT NULL THEN
    refuse := jsonb_build_array(409, 'image_exists', 'This niche already has an image.', false);
  ELSIF EXISTS (SELECT 1 FROM events s
     WHERE s.type = 'niche_image_started' AND (s.data ->> 'niche_id')::bigint = p_niche
       AND s.created_at > now() - interval '10 minutes'
       AND NOT EXISTS (SELECT 1 FROM events f WHERE f.type IN ('niche_image_created', 'niche_image_failed')
                         AND f.data ->> 'run_key' = s.data ->> 'run_key')) THEN
    refuse := jsonb_build_array(409, 'image_running', 'The image is already being made; it appears here shortly.', true);
  END IF;
  IF refuse IS NOT NULL THEN
    RETURN jsonb_build_object('start', false, 'niche_id', p_niche, 'http_status', refuse -> 0,
      'body', jsonb_build_object('ok', false, 'retryable', refuse -> 3, 'code', refuse -> 1, 'message', refuse -> 2));
  END IF;
  v_key := 'ni-' || p_niche || '-' || to_char(now() AT TIME ZONE 'UTC', 'YYYYMMDD-HH24MISS') || '-' || substr(md5(random()::text), 1, 6);
  PERFORM log_event('info', 'niche_image_started', NULL, NULL, NULL, format('Image requested for niche %s', p_niche),
            jsonb_build_object('run_key', v_key, 'niche_id', p_niche, 'source', 'web', 'n8n_execution_id', p_execution_id));
  RETURN jsonb_build_object('start', true, 'niche_id', p_niche, 'run_key', v_key, 'http_status', 202,
    'body', jsonb_build_object('ok', true, 'run_key', v_key, 'message', 'Making the image; it appears on this page in a minute.'));
END $$;

UPDATE settings SET value = value || '{"niche/research_one": 1, "niche/evaluate": 3, "niche/image": 1}'::jsonb
 WHERE key = 'prompt_versions';

-- migrate:down
UPDATE settings SET value = (value - 'niche/research_one' - 'niche/image') || '{"niche/evaluate": 2}'::jsonb
 WHERE key = 'prompt_versions';
DROP FUNCTION IF EXISTS start_niche_image(bigint, text);
DROP FUNCTION IF EXISTS start_niche_research(text, text);
ALTER TABLE niches DROP COLUMN image_path, DROP COLUMN ai_recommends, DROP COLUMN advice;
