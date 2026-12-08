-- migrate:up
-- 1. Who did it (FR-1720, operator request 2026-12-07). Every change made from the web application records the
--    signed-in account that made it: the Operator (the sign-in from .env) or a web_users account. The web
--    application takes the account from its server-side session (never from the browser) and sends it to the
--    n8n ui- webhooks in the X-Ytauto-Actor header (base64 of a JSON object). Each ui- workflow's database
--    statement starts with web_actor_set(<header>), which keeps the account for that one transaction only
--    (set_config(..., is_local)). While it is set:
--      - every new events row gets data.actor = {kind, username, display_name, user_id};
--      - every new approvals row gets decided_by (username) and decided_by_name.
--    Events written by n8n on its own (schedules, pipeline stages, runs started by a web action) carry no actor.
--    Sign-up has no session yet: web_user_signed_up gets the account it creates as its actor.
-- 2. Profiles (FR-1721): each signed-in account keeps its own name, date of birth, phone and postal address in
--    web_profiles, changed on the Profile page through n8n ui-users (kind profile, web_profile_update). The
--    username cannot be changed there. The Operator has no web_users row; its profile row has account
--    'operator', and its display_name is the name shown for the Operator in the logs.

-- ---------------------------------------------------------------------------------------------- the actor
-- p_actor: base64 of {"kind": "operator" | "user", "username", "display_name", "user_id"}; NULL or '' sets
-- nothing (a request that did not come from the web application). Returns no rows, so a workflow statement
-- "SELECT * FROM web_actor_set($n);" adds nothing to the n8n node's output. Raises invalid_actor on a value
-- that is not such an object: the change is then refused rather than recorded without its author.
CREATE FUNCTION web_actor_set(p_actor text) RETURNS SETOF integer
LANGUAGE plpgsql AS $$
DECLARE
  a      jsonb;
  v_kind text;
  v_user text;
  v_name text;
  v_id   bigint;
BEGIN
  IF p_actor IS NULL OR btrim(p_actor) = '' THEN
    RETURN;
  END IF;
  BEGIN
    a := convert_from(decode(btrim(p_actor), 'base64'), 'UTF8')::jsonb;
  EXCEPTION WHEN OTHERS THEN
    RAISE EXCEPTION 'invalid_actor' USING DETAIL = 'X-Ytauto-Actor is not base64 of a JSON object';
  END;
  IF jsonb_typeof(a) IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION 'invalid_actor' USING DETAIL = 'the actor must be a JSON object';
  END IF;
  v_kind := a ->> 'kind';
  v_user := btrim(coalesce(a ->> 'username', ''));
  v_name := btrim(coalesce(nullif(btrim(a ->> 'display_name'), ''), v_user));
  IF v_kind NOT IN ('operator', 'user') OR char_length(v_user) NOT BETWEEN 1 AND 64 OR v_user ~ '[[:cntrl:]]'
     OR char_length(v_name) > 128 OR v_name ~ '[[:cntrl:]]' THEN
    RAISE EXCEPTION 'invalid_actor' USING DETAIL = 'kind, username or display_name is not valid';
  END IF;
  IF v_kind = 'user' THEN
    IF jsonb_typeof(a -> 'user_id') IS DISTINCT FROM 'number' THEN
      RAISE EXCEPTION 'invalid_actor' USING DETAIL = 'a user actor needs user_id';
    END IF;
    v_id := (a ->> 'user_id')::bigint;
  END IF;
  PERFORM set_config('ytauto.actor', jsonb_build_object('kind', v_kind, 'username', v_user, 'display_name', v_name,
    'user_id', v_id)::text, true);
  RETURN;
END $$;

-- The account set by web_actor_set() in this transaction, or NULL.
CREATE FUNCTION web_actor() RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('ytauto.actor', true), '')::jsonb
$$;

CREATE FUNCTION events_web_actor() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  a jsonb := web_actor();
BEGIN
  IF a IS NULL AND NEW.type = 'web_user_signed_up' THEN
    SELECT jsonb_build_object('kind', 'user', 'username', u.username, 'display_name', u.display_name, 'user_id', u.id)
      INTO a FROM web_users u WHERE u.id = (NEW.data ->> 'user_id')::bigint;
  END IF;
  IF a IS NOT NULL AND NOT (NEW.data ? 'actor') THEN
    NEW.data := NEW.data || jsonb_build_object('actor', a);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER events_web_actor BEFORE INSERT ON events FOR EACH ROW EXECUTE FUNCTION events_web_actor();
-- The Events page filters on the account.
CREATE INDEX events_actor_time ON events ((data #>> '{actor,username}'), occurred_at) WHERE data ? 'actor';

ALTER TABLE approvals
  ADD COLUMN decided_by      text NULL CHECK (char_length(decided_by) BETWEEN 1 AND 64),
  ADD COLUMN decided_by_name text NULL CHECK (char_length(decided_by_name) BETWEEN 1 AND 128);
COMMENT ON COLUMN approvals.decided_by IS 'Username of the web account that made the decision (FR-1720); NULL before 2026-12-07 or outside the web application';

CREATE FUNCTION approvals_web_actor() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  a jsonb := web_actor();
BEGIN
  IF a IS NOT NULL AND NEW.decided_by IS NULL THEN
    NEW.decided_by := a ->> 'username';
    NEW.decided_by_name := a ->> 'display_name';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER approvals_web_actor BEFORE INSERT ON approvals FOR EACH ROW EXECUTE FUNCTION approvals_web_actor();

-- ---------------------------------------------------------------------------------------------- profiles
-- Free-text fields: trimmed, no control characters, NULL when empty.
CREATE FUNCTION profile_text_ok(v text, max_len int) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT v IS NULL OR (v = btrim(v) AND char_length(v) BETWEEN 1 AND max_len AND v !~ '[[:cntrl:]]')
$$;

CREATE TABLE web_profiles (
  -- 'operator' (the sign-in from .env) or 'user:<web_users.id>', as in the web session.
  account       text PRIMARY KEY CHECK (account ~ '^(operator|user:[1-9][0-9]{0,17})$'),
  user_id       bigint NULL UNIQUE REFERENCES web_users (id) ON DELETE CASCADE,
  -- The Operator's name in the logs. An account's display name stays in web_users.display_name.
  display_name  text NULL CHECK (profile_text_ok(display_name, 64)),
  first_name    text NULL CHECK (profile_text_ok(first_name, 64)),
  last_name     text NULL CHECK (profile_text_ok(last_name, 64)),
  date_of_birth date NULL CHECK (date_of_birth >= DATE '1900-01-01'),
  phone         text NULL CHECK (phone ~ '^\+?[0-9][0-9 ()-]{4,22}[0-9]$'),
  address_line1 text NULL CHECK (profile_text_ok(address_line1, 100)),
  address_line2 text NULL CHECK (profile_text_ok(address_line2, 100)),
  city          text NULL CHECK (profile_text_ok(city, 64)),
  region        text NULL CHECK (profile_text_ok(region, 64)),
  postal_code   text NULL CHECK (postal_code ~ '^[A-Za-z0-9][A-Za-z0-9 -]{0,10}[A-Za-z0-9]$'),
  country       text NULL CHECK (country ~ '^[A-Z]{2}$'),  -- ISO 3166-1 alpha-2
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT web_profiles_account_user CHECK (
    (account = 'operator' AND user_id IS NULL) OR (user_id IS NOT NULL AND account = 'user:' || user_id)),
  CONSTRAINT web_profiles_operator_only_name CHECK (display_name IS NULL OR account = 'operator')
);

-- A change to one account's own profile (ui-users kind profile): {account, display_name, first_name, last_name,
-- date_of_birth, phone, address_line1, address_line2, city, region, postal_code, country, execution_id}. The web
-- application takes `account` from the session. Every field is replaced; a missing or empty one is cleared,
-- except an account's display_name, which is required. Returns {http_status, body}. The event names the fields
-- that changed, never their values (personal data stays out of the log).
CREATE FUNCTION web_profile_update(p jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_account text := coalesce(p ->> 'account', '');
  v_user    web_users;
  v_old     jsonb;
  v_new     jsonb;
  v_dob     date;
  v_changed text[];
  f         text;
  FIELDS    CONSTANT text[] := ARRAY['first_name', 'last_name', 'date_of_birth', 'phone', 'address_line1', 'address_line2',
                                     'city', 'region', 'postal_code', 'country'];
  bad       jsonb;
BEGIN
  IF v_account !~ '^(operator|user:[1-9][0-9]{0,17})$' THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', 'Unknown account.'));
  END IF;
  -- Only text values (or null) are accepted.
  SELECT jsonb_agg(k) INTO bad FROM unnest(FIELDS || 'display_name'::text) k
   WHERE p ? k AND jsonb_typeof(p -> k) NOT IN ('string', 'null');
  IF bad IS NOT NULL THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', format('%s must be text.', bad ->> 0)));
  END IF;
  IF v_account <> 'operator' THEN
    SELECT * INTO v_user FROM web_users WHERE id = substr(v_account, 6)::bigint FOR UPDATE;
    IF NOT FOUND OR v_user.status <> 'active' THEN
      RETURN jsonb_build_object('http_status', 404, 'body', jsonb_build_object('ok', false, 'retryable', false,
        'code', 'not_found', 'message', 'This account no longer exists or is disabled.'));
    END IF;
    IF char_length(btrim(coalesce(p ->> 'display_name', ''))) NOT BETWEEN 1 AND 64
       OR btrim(p ->> 'display_name') ~ '[[:cntrl:]]' THEN
      RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
        'code', 'invalid_input', 'message', 'Display name must be 1 to 64 characters.'));
    END IF;
  END IF;
  BEGIN
    v_dob := nullif(btrim(p ->> 'date_of_birth'), '')::date;
  EXCEPTION WHEN OTHERS THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', 'Date of birth must be a date (YYYY-MM-DD).'));
  END;
  IF v_dob IS NOT NULL AND (v_dob < DATE '1900-01-01' OR v_dob > current_date) THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', 'Date of birth must be between 1900-01-01 and today.'));
  END IF;

  PERFORM pg_advisory_xact_lock(hashtext('ytauto:web_profiles:' || v_account));
  SELECT to_jsonb(w) - 'created_at' - 'updated_at' INTO v_old FROM web_profiles w WHERE account = v_account;
  IF v_account <> 'operator' THEN
    v_old := coalesce(v_old, '{}') || jsonb_build_object('display_name', v_user.display_name);
  END IF;
  BEGIN
    INSERT INTO web_profiles AS w (account, user_id, display_name, first_name, last_name, date_of_birth, phone,
                                   address_line1, address_line2, city, region, postal_code, country)
    VALUES (v_account, CASE WHEN v_account = 'operator' THEN NULL ELSE v_user.id END,
            CASE WHEN v_account = 'operator' THEN nullif(btrim(p ->> 'display_name'), '') END,
            nullif(btrim(p ->> 'first_name'), ''), nullif(btrim(p ->> 'last_name'), ''), v_dob,
            nullif(btrim(p ->> 'phone'), ''), nullif(btrim(p ->> 'address_line1'), ''),
            nullif(btrim(p ->> 'address_line2'), ''), nullif(btrim(p ->> 'city'), ''), nullif(btrim(p ->> 'region'), ''),
            nullif(btrim(p ->> 'postal_code'), ''), upper(nullif(btrim(p ->> 'country'), '')))
    ON CONFLICT (account) DO UPDATE SET
      display_name = EXCLUDED.display_name, first_name = EXCLUDED.first_name, last_name = EXCLUDED.last_name,
      date_of_birth = EXCLUDED.date_of_birth, phone = EXCLUDED.phone, address_line1 = EXCLUDED.address_line1,
      address_line2 = EXCLUDED.address_line2, city = EXCLUDED.city, region = EXCLUDED.region,
      postal_code = EXCLUDED.postal_code, country = EXCLUDED.country, updated_at = now();
    IF v_account <> 'operator' THEN
      UPDATE web_users SET display_name = btrim(p ->> 'display_name'), updated_at = now() WHERE id = v_user.id;
    END IF;
  EXCEPTION WHEN check_violation THEN
    RETURN jsonb_build_object('http_status', 400, 'body', jsonb_build_object('ok', false, 'retryable', false,
      'code', 'invalid_input', 'message', 'A field is not valid: names and address lines up to 64 or 100 characters, '
        || 'a phone number of digits, spaces, dashes or brackets, a postal code of letters and digits, '
        || 'a two-letter country code.'));
  END;

  SELECT to_jsonb(w) - 'created_at' - 'updated_at' INTO v_new FROM web_profiles w WHERE account = v_account;
  IF v_account <> 'operator' THEN
    v_new := v_new || jsonb_build_object('display_name', btrim(p ->> 'display_name'));
  END IF;
  SELECT coalesce(array_agg(k ORDER BY k), '{}') INTO v_changed FROM unnest(FIELDS || 'display_name'::text) k
   WHERE coalesce(v_old, '{}') -> k IS DISTINCT FROM v_new -> k
     AND NOT (coalesce(v_old, '{}') -> k IS NULL AND v_new -> k = 'null'::jsonb);
  IF cardinality(v_changed) > 0 THEN
    PERFORM log_event('info', 'web_profile_changed', NULL, NULL, NULL,
      format('Profile of %s changed: %s', CASE WHEN v_account = 'operator' THEN 'the Operator' ELSE v_user.username END,
             array_to_string(v_changed, ', ')),
      jsonb_build_object('account', v_account, 'user_id', v_user.id, 'fields', to_jsonb(v_changed),
        'execution_id', p ->> 'execution_id'));
  END IF;
  RETURN jsonb_build_object('http_status', 200, 'body', jsonb_build_object('ok', true, 'changed', to_jsonb(v_changed),
    'profile', v_new - 'account' - 'user_id'));
END $$;

-- migrate:down
DROP FUNCTION IF EXISTS web_profile_update(jsonb);
DROP TABLE IF EXISTS web_profiles;
DROP FUNCTION IF EXISTS profile_text_ok(text, int);
DROP TRIGGER IF EXISTS approvals_web_actor ON approvals;
DROP FUNCTION IF EXISTS approvals_web_actor();
ALTER TABLE approvals DROP COLUMN IF EXISTS decided_by_name, DROP COLUMN IF EXISTS decided_by;
DROP INDEX IF EXISTS events_actor_time;
DROP TRIGGER IF EXISTS events_web_actor ON events;
DROP FUNCTION IF EXISTS events_web_actor();
DROP FUNCTION IF EXISTS web_actor();
DROP FUNCTION IF EXISTS web_actor_set(text);
