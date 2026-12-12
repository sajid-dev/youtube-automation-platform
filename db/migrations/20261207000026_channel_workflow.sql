-- migrate:up
-- The channel workflow of a niche (Operator decision 2026-12-07, spec FR-209, FR-210): from an approved
-- niche's page the Operator creates the channel's YouTube adapter workflow (and its placeholder YouTube
-- sign-in credential) in n8n, through n8n's own API (ui-channel-adapter). Once it exists the channel name
-- is locked; "Force change name" renames anyway: the niche's name, and a registered channel's display
-- name and slug, change; a new adapter workflow is created for the new slug and published, the channel
-- uses it, and the old one is unpublished and archived. The YouTube credential is kept (no new sign-in);
-- Drive folders keep their names. The Register form takes the niche's workflow ID by itself.

ALTER TABLE niches
  ADD COLUMN adapter_workflow_id text NULL CHECK (length(adapter_workflow_id) > 0),
  ADD COLUMN adapter_credential_id text NULL CHECK (length(adapter_credential_id) > 0),
  ADD COLUMN adapter_credential_name text NULL CHECK (length(adapter_credential_name) > 0),
  ADD COLUMN adapter_workflow_slug text NULL CHECK (length(adapter_workflow_slug) > 0),
  ADD COLUMN adapter_created_at timestamptz NULL,
  ADD CONSTRAINT niches_adapter_complete CHECK ((adapter_workflow_id IS NULL) = (adapter_workflow_slug IS NULL)),
  ADD CONSTRAINT niches_adapter_credential_named CHECK ((adapter_credential_id IS NULL) = (adapter_credential_name IS NULL));

-- Niches whose channel was registered with scripts/new-channel-adapter.sh: the channel's workflow, and its
-- credential when the IDs are the script's (derived from the slug: YtAdapter + 9, YtCred + 10 hex digits,
-- credential youtube-<slug>). Otherwise a forced rename makes a new credential (a new sign-in).
UPDATE niches n
   SET adapter_workflow_id = c.adapter_workflow_id, adapter_workflow_slug = c.slug, adapter_created_at = c.created_at,
       adapter_credential_id = CASE WHEN x.scripted THEN 'YtCred' || left(x.h, 10) END,
       adapter_credential_name = CASE WHEN x.scripted THEN coalesce(c.credential_ref, 'youtube-' || c.slug) END
  FROM channels c,
       LATERAL (SELECT encode(sha256(convert_to(c.slug, 'UTF8')), 'hex') AS h) hh,
       LATERAL (SELECT hh.h, c.adapter_workflow_id = 'YtAdapter' || left(hh.h, 9) AS scripted) x
 WHERE c.niche_id = n.id AND c.status <> 'system' AND c.adapter_workflow_id IS NOT NULL;

-- Why a channel name cannot be used for a niche, as [http_status, code, message], or NULL when it can.
-- Without p_force the name can change only before the channel workflow exists and before a channel is
-- registered. With p_force (Force change name) it can change after either, but not while a video of the
-- channel is in production, and the niche's own channel does not count as taking the name.
CREATE FUNCTION niche_channel_name_problem(p_niche bigint, p_name text, p_force boolean) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  WITH x AS (SELECT btrim(coalesce(p_name, '')) AS name),
  k AS (SELECT x.name, channel_slug(x.name) AS slug, lower(drive_name(x.name)) AS folder FROM x),
  n AS (SELECT t.id, t.status::text AS status, t.adapter_workflow_id FROM niches t WHERE t.id = p_niche),
  own AS (SELECT c.id FROM channels c WHERE c.niche_id = p_niche AND c.status <> 'system')
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM n) THEN jsonb_build_array(400, 'invalid_input', format('No niche with ID %s.', p_niche))
    WHEN (SELECT status FROM n) NOT IN ('recommended', 'approved')
      THEN jsonb_build_array(409, 'not_pending', format('The niche is %s; its channel name can no longer change.', (SELECT status FROM n)))
    WHEN NOT p_force AND EXISTS (SELECT 1 FROM own)
      THEN jsonb_build_array(409, 'channel_registered', 'A channel is already registered for this niche; use Force change name to rename it (a new channel workflow is created).')
    WHEN NOT p_force AND (SELECT adapter_workflow_id FROM n) IS NOT NULL
      THEN jsonb_build_array(409, 'workflow_created', 'The channel workflow already exists, so the name is locked; use Force change name to rename it (a new channel workflow is created).')
    WHEN p_force AND (SELECT status FROM n) <> 'approved'
      THEN jsonb_build_array(409, 'not_approved', 'Only an approved niche''s channel name can be force-changed.')
    WHEN p_force AND EXISTS (SELECT 1 FROM videos v WHERE v.channel_id IN (SELECT id FROM own)
                               AND v.status IN ('planned', 'producing', 'ready_for_review', 'approved', 'publishing'))
      THEN jsonb_build_array(409, 'videos_in_progress', 'A video of this channel is in production or waiting to publish; rename it once none is.')
    WHEN length(k.name) NOT BETWEEN 1 AND 100
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name must be 1 to 100 characters.')
    WHEN k.slug = '' OR k.folder = ''
      THEN jsonb_build_array(400, 'invalid_input', 'The channel name needs at least one letter or digit.')
    WHEN EXISTS (SELECT 1 FROM channels c WHERE c.status <> 'system' AND c.id NOT IN (SELECT id FROM own)
                   AND (c.slug = k.slug OR lower(drive_name(c.display_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('A channel already uses the name or slug of "%s".', k.name))
    WHEN EXISTS (SELECT 1 FROM niches o WHERE o.id <> p_niche AND o.channel_name IS NOT NULL
                   AND (channel_slug(o.channel_name) = k.slug OR lower(drive_name(o.channel_name)) = k.folder))
      THEN jsonb_build_array(409, 'name_taken', format('Another niche already has the channel name "%s" or one with the same slug.', k.name))
  END
  FROM k
$$;

-- The two-argument form (approval, set_channel_name) is the unforced one.
CREATE OR REPLACE FUNCTION niche_channel_name_problem(p_niche bigint, p_name text) RETURNS jsonb
LANGUAGE sql STABLE AS $$ SELECT niche_channel_name_problem(p_niche, p_name, false) $$;

-- What ui-channel-adapter is to do (p_mode 'create': the first channel workflow; 'force': Force change
-- name to p_name). Returns {refuse: [status, code, message]} or {ok, mode, niche_id, channel_id,
-- channel_name, slug, workflow_name, credential_id (NULL: create one), credential_name, old_workflow_id}.
-- Nothing is changed here; record_channel_workflow() commits once n8n made and published the workflow.
CREATE FUNCTION channel_workflow_plan(p_mode text, p_niche bigint, p_name text) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  n niches%ROWTYPE;
  ch channels%ROWTYPE;
  problem jsonb;
  v_name text;
  v_slug text;
BEGIN
  SELECT * INTO n FROM niches WHERE id = p_niche;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', format('No niche with ID %s.', p_niche)));
  END IF;
  SELECT * INTO ch FROM channels WHERE niche_id = p_niche AND status <> 'system';
  IF p_mode = 'create' THEN
    IF n.status <> 'approved' THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'not_approved', 'Approve the niche before creating its channel workflow.'));
    ELSIF n.channel_name IS NULL THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'no_channel_name', 'Choose the channel name first.'));
    ELSIF n.adapter_workflow_id IS NOT NULL OR ch.adapter_workflow_id IS NOT NULL THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'workflow_created',
        format('The channel workflow already exists (%s).', coalesce(n.adapter_workflow_id, ch.adapter_workflow_id))));
    END IF;
    v_name := n.channel_name;
  ELSIF p_mode = 'force' THEN
    problem := niche_channel_name_problem(p_niche, p_name, true);
    IF problem IS NOT NULL THEN RETURN jsonb_build_object('refuse', problem); END IF;
    -- Forcing is for a locked name only: before the workflow or channel exists Change the name and
    -- Create workflow do it.
    IF n.adapter_workflow_id IS NULL AND ch.id IS NULL THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'not_locked',
        'The channel name is not locked yet; change it with Change the name, then create the channel workflow.'));
    END IF;
    IF btrim(p_name) = n.channel_name AND coalesce(n.adapter_workflow_id, ch.adapter_workflow_id) IS NOT NULL THEN
      RETURN jsonb_build_object('refuse', jsonb_build_array(409, 'name_unchanged', format('The channel name is already "%s".', n.channel_name)));
    END IF;
    v_name := btrim(p_name);
  ELSE
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'Unknown mode.'));
  END IF;
  v_slug := channel_slug(v_name);
  RETURN jsonb_build_object('ok', true, 'mode', p_mode, 'niche_id', n.id, 'channel_id', ch.id, 'channel_name', v_name,
    'slug', v_slug, 'workflow_name', 'int-youtube-adapter--' || v_slug,
    'credential_id', n.adapter_credential_id,
    -- a kept credential keeps its name (youtube-<first slug>); a new one is named for the new slug
    'credential_name', CASE WHEN n.adapter_credential_id IS NULL THEN 'youtube-' || v_slug ELSE n.adapter_credential_name END,
    'old_workflow_id', coalesce(n.adapter_workflow_id, ch.adapter_workflow_id));
END $$;

-- Commits a channel workflow made and published by ui-channel-adapter: the niche's workflow, and for
-- 'force' the new name (niche; channel display name, slug and workflow). Checks again under lock.
-- Returns {refuse} or {ok, channel_name, slug, workflow_id, old_workflow_id, event_id}.
CREATE FUNCTION record_channel_workflow(p_mode text, p_niche bigint, p_name text, p_workflow_id text,
                                        p_credential_id text, p_execution_id text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  plan jsonb;
  ev bigint;
  v_before text;
BEGIN
  PERFORM 1 FROM niches WHERE id = p_niche FOR UPDATE;
  PERFORM 1 FROM channels WHERE niche_id = p_niche AND status <> 'system' FOR UPDATE;
  plan := channel_workflow_plan(p_mode, p_niche, p_name);
  IF plan ? 'refuse' THEN RETURN plan; END IF;
  IF nullif(btrim(coalesce(p_workflow_id, '')), '') IS NULL OR nullif(btrim(coalesce(p_credential_id, '')), '') IS NULL THEN
    RETURN jsonb_build_object('refuse', jsonb_build_array(400, 'invalid_input', 'The workflow and credential IDs are required.'));
  END IF;
  SELECT channel_name INTO v_before FROM niches WHERE id = p_niche;
  UPDATE niches SET channel_name = plan ->> 'channel_name', adapter_workflow_id = p_workflow_id,
                    adapter_credential_id = p_credential_id, adapter_credential_name = plan ->> 'credential_name',
                    adapter_workflow_slug = plan ->> 'slug', adapter_created_at = now()
   WHERE id = p_niche;
  IF p_mode = 'force' AND plan ->> 'channel_id' IS NOT NULL THEN
    UPDATE channels SET display_name = plan ->> 'channel_name', slug = plan ->> 'slug', adapter_workflow_id = p_workflow_id,
                        credential_ref = plan ->> 'credential_name'
     WHERE id = (plan ->> 'channel_id')::bigint;
  END IF;
  ev := log_event('info', CASE p_mode WHEN 'create' THEN 'channel_workflow_created' ELSE 'channel_renamed' END,
          (plan ->> 'channel_id')::bigint, NULL, NULL,
          CASE p_mode WHEN 'create' THEN format('Channel workflow %s created for niche %s (%s)', p_workflow_id, p_niche, plan ->> 'channel_name')
               ELSE format('Niche %s channel renamed from %s to %s; channel workflow %s replaces %s', p_niche, v_before,
                           plan ->> 'channel_name', p_workflow_id, coalesce(plan ->> 'old_workflow_id', 'none')) END,
          jsonb_build_object('source', 'web', 'action', CASE p_mode WHEN 'create' THEN 'create_channel_workflow' ELSE 'force_channel_name' END,
                             'niche_id', p_niche, 'channel_name_before', v_before, 'channel_name', plan ->> 'channel_name',
                             'slug', plan ->> 'slug', 'workflow_id', p_workflow_id, 'old_workflow_id', plan ->> 'old_workflow_id',
                             'credential_id', p_credential_id, 'n8n_execution_id', p_execution_id));
  RETURN jsonb_build_object('ok', true, 'channel_name', plan ->> 'channel_name', 'slug', plan ->> 'slug',
    'workflow_id', p_workflow_id, 'old_workflow_id', plan ->> 'old_workflow_id', 'event_id', ev);
END $$;

-- migrate:down
DROP FUNCTION IF EXISTS record_channel_workflow(text, bigint, text, text, text, text);
DROP FUNCTION IF EXISTS channel_workflow_plan(text, bigint, text);
CREATE OR REPLACE FUNCTION niche_channel_name_problem(p_niche bigint, p_name text) RETURNS jsonb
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
DROP FUNCTION IF EXISTS niche_channel_name_problem(bigint, text, boolean);
ALTER TABLE niches DROP CONSTRAINT IF EXISTS niches_adapter_complete, DROP CONSTRAINT IF EXISTS niches_adapter_credential_named,
  DROP COLUMN IF EXISTS adapter_created_at, DROP COLUMN IF EXISTS adapter_workflow_slug, DROP COLUMN IF EXISTS adapter_credential_name,
  DROP COLUMN IF EXISTS adapter_credential_id, DROP COLUMN IF EXISTS adapter_workflow_id;
