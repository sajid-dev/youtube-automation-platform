-- migrate:up
-- Web application accounts (spec FR-1719, operator decision 2026-12-07; plan D13). Anyone who can reach the
-- web application may sign up; a new account is a viewer: it reads every page and may change nothing. The
-- Operator (the sign-in from .env, the admin) grants each account permissions task by task on the Users page
-- and may disable an account. Writes go through n8n ui-users like every other change (plan D11); the web
-- application reads this table through its read-only role to check a sign-in. Passwords never reach the
-- database or n8n: the web application hashes them with scrypt and sends only the hash.
CREATE TABLE web_users (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username      text NOT NULL CHECK (username ~ '^[a-z0-9][a-z0-9._-]{2,31}$'),
  display_name  text NOT NULL CHECK (display_name = btrim(display_name) AND char_length(display_name) BETWEEN 1 AND 64),
  password_hash text NOT NULL CHECK (password_hash ~ '^scrypt:[0-9]{1,2}:[0-9]{1,2}:[0-9]:[A-Za-z0-9_-]{16,}:[A-Za-z0-9_-]{32,}$'),
  -- The tasks this account may carry out (web/src/lib/permissions.ts). Empty: a viewer.
  permissions   text[] NOT NULL DEFAULT '{}' CHECK (permissions <@ ARRAY['discover_niches', 'decide_niches', 'channel_names',
                  'manage_channels', 'produce_videos', 'review_videos', 'edit_settings', 'run_operations']::text[]),
  status        text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX web_users_username_key ON web_users (username);

-- Sign-up (ui-users kind sign_up): {username, display_name, password_hash}. Returns {http_status, body}, body
-- being the web route's answer. The new account has no permissions.
CREATE FUNCTION web_user_sign_up(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_username text := lower(btrim(coalesce(p ->> 'username', '')));
  v_name     text := btrim(coalesce(p ->> 'display_name', ''));
  v_hash     text := coalesce(p ->> 'password_hash', '');
  v_id       bigint;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('ytauto:web_users'));
  IF v_username !~ '^[a-z0-9][a-z0-9._-]{2,31}$' OR char_length(v_name) NOT BETWEEN 1 AND 64
     OR v_hash !~ '^scrypt:[0-9]{1,2}:[0-9]{1,2}:[0-9]:[A-Za-z0-9_-]{16,}:[A-Za-z0-9_-]{32,}$' THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', 'The username, name or password is not valid.'));
  END IF;
  IF EXISTS (SELECT 1 FROM web_users WHERE username = v_username) THEN
    RETURN jsonb_build_object('http_status', 409, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'username_taken', 'message', 'That username is taken. Choose another one.'));
  END IF;
  IF (SELECT count(*) FROM web_users) >= 500 THEN
    RETURN jsonb_build_object('http_status', 409, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'too_many_users', 'message', 'This installation has 500 accounts, the most it allows.'));
  END IF;
  INSERT INTO web_users (username, display_name, password_hash) VALUES (v_username, v_name, v_hash) RETURNING id INTO v_id;
  PERFORM log_event('info', 'web_user_signed_up', NULL, NULL, NULL, format('New web account %s (viewer)', v_username),
    jsonb_build_object('user_id', v_id, 'username', v_username, 'execution_id', p ->> 'execution_id'));
  RETURN jsonb_build_object('http_status', 201, 'body', jsonb_build_object('ok', true, 'user_id', v_id,
    'username', v_username, 'display_name', v_name, 'permissions', '[]'::jsonb));
END $$;

-- The Operator's change to one account (ui-users kind update): {user_id, permissions?, status?, display_name?}.
-- Returns {http_status, body}. Records old and new values in web_user_changed (never the password hash).
CREATE FUNCTION web_user_update(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_id    bigint;
  v_old   web_users;
  v_new   web_users;
  v_perms text[];
BEGIN
  IF jsonb_typeof(p -> 'user_id') IS DISTINCT FROM 'number' THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', 'user_id must be a number.'));
  END IF;
  v_id := (p ->> 'user_id')::bigint;
  SELECT * INTO v_old FROM web_users WHERE id = v_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('http_status', 404, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'not_found', 'message', format('No account with ID %s.', v_id)));
  END IF;
  IF p ? 'permissions' THEN
    IF jsonb_typeof(p -> 'permissions') IS DISTINCT FROM 'array' THEN
      RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
        'code', 'invalid_input', 'message', 'permissions must be a list.'));
    END IF;
    SELECT coalesce(array_agg(DISTINCT x ORDER BY x), '{}') INTO v_perms FROM jsonb_array_elements_text(p -> 'permissions') x;
  END IF;
  BEGIN
    UPDATE web_users SET
      permissions  = coalesce(v_perms, permissions),
      status       = coalesce(p ->> 'status', status),
      display_name = coalesce(btrim(p ->> 'display_name'), display_name),
      updated_at   = now()
    WHERE id = v_id RETURNING * INTO v_new;
  EXCEPTION WHEN check_violation THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', 'Unknown permission or status, or the name is empty.'));
  END;
  PERFORM log_event('info', 'web_user_changed', NULL, NULL, NULL, format('Web account %s changed', v_new.username),
    jsonb_build_object('user_id', v_id, 'username', v_new.username, 'execution_id', p ->> 'execution_id',
      'old', jsonb_build_object('permissions', to_jsonb(v_old.permissions), 'status', v_old.status, 'display_name', v_old.display_name),
      'new', jsonb_build_object('permissions', to_jsonb(v_new.permissions), 'status', v_new.status, 'display_name', v_new.display_name)));
  RETURN jsonb_build_object('http_status', 200, 'body', jsonb_build_object('ok', true, 'user_id', v_id,
    'username', v_new.username, 'display_name', v_new.display_name, 'permissions', to_jsonb(v_new.permissions), 'status', v_new.status));
END $$;

-- migrate:down
DROP FUNCTION IF EXISTS web_user_update(jsonb);
DROP FUNCTION IF EXISTS web_user_sign_up(jsonb);
DROP TABLE IF EXISTS web_users;
