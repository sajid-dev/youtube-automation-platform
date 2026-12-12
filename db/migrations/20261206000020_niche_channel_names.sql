-- migrate:up
-- Channel names per niche (spec FR-209, 2026-12-06): niche discovery suggests 3 to 5 channel names
-- (prompt niche/evaluate.v2); the Operator picks one of them or types another when approving the niche
-- and may change it until a channel is registered for the niche. Channel onboarding uses the chosen
-- name as the channel's display name and derives the slug from it when the form leaves them empty.
ALTER TABLE niches
  ADD COLUMN channel_name_suggestions text[] NOT NULL DEFAULT '{}'
    CHECK (cardinality(channel_name_suggestions) <= 5),
  ADD COLUMN channel_name text NULL CHECK (length(channel_name) BETWEEN 1 AND 100);

-- Channel slug from a name: lowercase letters and digits, every other run of characters one dash
-- (channels_slug_format), at most 50 characters. '' when the name has no letter or digit.
CREATE FUNCTION channel_slug(t text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT trim(BOTH '-' FROM left(trim(BOTH '-' FROM regexp_replace(lower(coalesce(t, '')), '[^a-z0-9]+', '-', 'g')), 50))
$$;

-- Why a channel name cannot be used for a niche, as [http_status, code, message], or NULL when it can.
-- The name must give a slug and a Drive folder name, and neither may belong to a channel or to another
-- niche's chosen name; the niche must be recommended or approved and have no channel yet.
CREATE FUNCTION niche_channel_name_problem(p_niche bigint, p_name text) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  WITH x AS (SELECT btrim(coalesce(p_name, '')) AS name),
  k AS (SELECT x.name, channel_slug(x.name) AS slug, lower(drive_name(x.name)) AS folder FROM x),
  n AS (SELECT t.id, t.status::text AS status FROM niches t WHERE t.id = p_niche)
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM n) THEN jsonb_build_array(400, 'invalid_input', format('No niche with ID %s.', p_niche))
    WHEN (SELECT status FROM n) NOT IN ('recommended', 'approved')
      THEN jsonb_build_array(409, 'not_pending', format('The niche is %s; its channel name can no longer change.', (SELECT status FROM n)))
    WHEN EXISTS (SELECT 1 FROM channels c WHERE c.niche_id = p_niche AND c.status <> 'system')
      THEN jsonb_build_array(409, 'channel_registered', 'A channel is already registered for this niche; its name is the channel''s display name.')
    WHEN length(k.name) NOT BETWEEN 1 AND 100
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name must be 1 to 100 characters.')
    WHEN k.slug = '' OR k.folder = ''
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name needs at least one letter or digit.')
    WHEN EXISTS (SELECT 1 FROM channels c WHERE c.status <> 'system'
                   AND (c.slug = k.slug OR lower(drive_name(c.display_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('A channel already uses the name or slug of "%s".', k.name))
    WHEN EXISTS (SELECT 1 FROM niches o WHERE o.id <> p_niche AND o.channel_name IS NOT NULL
                   AND (channel_slug(o.channel_name) = k.slug OR lower(drive_name(o.channel_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('Another niche already has the channel name "%s" or one with the same slug.', k.name))
  END
  FROM k
$$;

-- Changes the chosen channel name of a niche (web action set_channel_name). Returns
-- {refuse: [status, code, message]} or {ok, channel_name, channel_slug, event_id}.
CREATE FUNCTION set_niche_channel_name(p_niche bigint, p_name text, p_execution_id text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  problem jsonb;
  v_before text;
  v_name text := btrim(coalesce(p_name, ''));
  ev bigint;
BEGIN
  PERFORM 1 FROM niches WHERE id = p_niche FOR UPDATE;
  problem := niche_channel_name_problem(p_niche, v_name);
  IF problem IS NOT NULL THEN
    RETURN jsonb_build_object('refuse', problem);
  END IF;
  SELECT channel_name INTO v_before FROM niches WHERE id = p_niche;
  UPDATE niches SET channel_name = v_name WHERE id = p_niche;
  ev := log_event('info', 'operator_action', NULL, NULL, NULL, format('Niche %s channel name set to %s', p_niche, v_name),
          jsonb_build_object('source', 'web', 'action', 'set_channel_name', 'niche_id', p_niche,
                             'channel_name_before', v_before, 'channel_name', v_name, 'n8n_execution_id', p_execution_id));
  RETURN jsonb_build_object('ok', true, 'channel_name', v_name, 'channel_slug', channel_slug(v_name), 'event_id', ev);
END $$;

-- Niche discovery uses the evaluation prompt that also suggests channel names.
UPDATE settings SET value = value || '{"niche/evaluate": 2}'::jsonb WHERE key = 'prompt_versions';

-- migrate:down
UPDATE settings SET value = value || '{"niche/evaluate": 1}'::jsonb WHERE key = 'prompt_versions';
DROP FUNCTION IF EXISTS set_niche_channel_name(bigint, text, text);
DROP FUNCTION IF EXISTS niche_channel_name_problem(bigint, text);
DROP FUNCTION IF EXISTS channel_slug(text);
ALTER TABLE niches DROP COLUMN IF EXISTS channel_name, DROP COLUMN IF EXISTS channel_name_suggestions;
