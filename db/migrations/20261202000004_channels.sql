-- migrate:up
-- Discovery and channel tables (data-model.md "Discovery and channels").

CREATE FUNCTION niche_scores_valid(s jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  k text;
BEGIN
  IF jsonb_typeof(s) IS DISTINCT FROM 'object' THEN RETURN false; END IF;
  FOREACH k IN ARRAY ARRAY['demand', 'competition', 'opportunity', 'feasibility', 'monetization'] LOOP
    IF jsonb_typeof(s -> k) IS DISTINCT FROM 'object'
       OR jsonb_typeof(s -> k -> 'score') IS DISTINCT FROM 'number'
       OR (s -> k ->> 'score')::numeric NOT BETWEEN 0 AND 10
       OR jsonb_typeof(s -> k -> 'rationale') IS DISTINCT FROM 'string'
       OR length(s -> k ->> 'rationale') = 0 THEN
      RETURN false;
    END IF;
  END LOOP;
  RETURN true;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;

CREATE FUNCTION pillars_valid(p jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN jsonb_typeof(p) IS DISTINCT FROM 'array' THEN false ELSE
         jsonb_array_length(p) BETWEEN 3 AND 7
     AND NOT EXISTS (
       SELECT 1 FROM jsonb_array_elements(p) e
        WHERE jsonb_typeof(e) <> 'object'
           OR coalesce(e ->> 'key', '') !~ '^[a-z0-9_-]+$'
           OR coalesce(e ->> 'name', '') = '') END
$$;

CREATE TABLE niches (
  id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name              text NOT NULL UNIQUE CHECK (length(name) > 0),
  status            niche_status NOT NULL DEFAULT 'recommended',
  scores            jsonb NOT NULL CHECK (niche_scores_valid(scores) IS TRUE),
  overall_score     numeric(4,2) NOT NULL CHECK (overall_score BETWEEN 0 AND 10),
  risk_flags        text[] NOT NULL DEFAULT '{}',
  content_pillars   jsonb NOT NULL CHECK (pillars_valid(content_pillars) IS TRUE),
  example_topics    text[] NOT NULL CHECK (cardinality(example_topics) >= 3),
  discovery_run_key text NOT NULL,
  approved_at       timestamptz NULL,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  CHECK (status <> 'approved' OR approved_at IS NOT NULL)
);
CREATE TRIGGER niches_updated_at BEFORE UPDATE ON niches
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE niche_evidence (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  niche_id     bigint NOT NULL REFERENCES niches (id) ON DELETE CASCADE,
  url          text NOT NULL CHECK (url ~ '^https?://'),
  title        text NULL,
  summary      text NULL,
  source_type  text NOT NULL CHECK (source_type IN ('web', 'youtube_video', 'youtube_channel')),
  metrics      jsonb NOT NULL DEFAULT '{}',
  retrieved_at timestamptz NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (niche_id, url)
);

CREATE TABLE channels (
  id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  slug                 text NOT NULL UNIQUE,
  display_name         text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 100),
  status               channel_status NOT NULL DEFAULT 'onboarding',
  niche_id             bigint NULL UNIQUE REFERENCES niches (id),
  youtube_channel_id   text NULL UNIQUE CHECK (length(youtube_channel_id) > 0),
  adapter_workflow_id  text NULL CHECK (length(adapter_workflow_id) > 0),
  credential_ref       text NULL,
  language             text NOT NULL DEFAULT 'en' CHECK (language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'),
  voice                jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(voice) = 'object'),
  branding             jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(branding) = 'object'),
  made_for_kids        boolean NOT NULL DEFAULT false,
  allowed_formats      video_format[] NOT NULL DEFAULT '{short,long}' CHECK (cardinality(allowed_formats) >= 1),
  allocation_weight    numeric(5,2) NOT NULL DEFAULT 1 CHECK (allocation_weight > 0),
  daily_budget_usd     numeric(10,4) NULL CHECK (daily_budget_usd > 0),
  drive_root_folder_id text NULL,
  last_auth_check_at   timestamptz NULL,
  last_auth_ok         boolean NULL,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  -- `_global` is the reserved system row (constitution IV); it is the only `system` channel and can
  -- never become active or upload.
  CONSTRAINT channels_slug_format CHECK (slug = '_global' OR slug ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?$'),
  CONSTRAINT channels_system_row CHECK ((slug = '_global') = (status = 'system')),
  CONSTRAINT channels_active_requirements CHECK (
    status <> 'active'
    OR (niche_id IS NOT NULL AND youtube_channel_id IS NOT NULL AND adapter_workflow_id IS NOT NULL)),
  CONSTRAINT channels_youtube_id_required CHECK (
    status NOT IN ('active', 'paused', 'auth_failed') OR youtube_channel_id IS NOT NULL)
);
CREATE TRIGGER channels_updated_at BEFORE UPDATE ON channels
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- FR-1406: channel allocations never exceed the daily cap.
CREATE FUNCTION check_channel_allocations() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  total numeric;
  cap   numeric := (setting('daily_cap_usd'))::text::numeric;
BEGIN
  SELECT coalesce(sum(daily_budget_usd), 0) INTO total
    FROM channels WHERE status <> 'system';
  IF cap IS NOT NULL AND total > cap THEN
    RAISE EXCEPTION 'allocation_exceeds_daily_cap'
      USING DETAIL = format('channel allocations %s exceed the daily cap %s', total, cap);
  END IF;
  RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER channels_allocation_cap
  AFTER INSERT OR UPDATE OF daily_budget_usd, status ON channels
  FOR EACH ROW EXECUTE FUNCTION check_channel_allocations();

CREATE FUNCTION check_daily_cap_vs_allocations() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  total numeric;
BEGIN
  IF NEW.key = 'daily_cap_usd' THEN
    SELECT coalesce(sum(daily_budget_usd), 0) INTO total FROM channels WHERE status <> 'system';
    IF total > (NEW.value)::text::numeric THEN
      RAISE EXCEPTION 'allocation_exceeds_daily_cap'
        USING DETAIL = format('channel allocations %s exceed the new daily cap %s', total, NEW.value);
    END IF;
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER settings_daily_cap_allocations BEFORE INSERT OR UPDATE ON settings
  FOR EACH ROW EXECUTE FUNCTION check_daily_cap_vs_allocations();

ALTER TABLE provider_configs
  ADD CONSTRAINT provider_configs_channel_fk FOREIGN KEY (channel_id) REFERENCES channels (id);

CREATE TABLE drive_folders (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  channel_id      bigint NOT NULL REFERENCES channels (id),
  path            text NOT NULL UNIQUE CHECK (path !~ '(^/|/$|//|(^|/)\.\.?(/|$))'),
  drive_folder_id text NOT NULL UNIQUE,
  parent_id       bigint NULL REFERENCES drive_folders (id),
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX drive_folders_channel ON drive_folders (channel_id);

INSERT INTO channels (slug, display_name, status) VALUES ('_global', 'System (global)', 'system');

-- migrate:down
DROP TABLE IF EXISTS drive_folders;
ALTER TABLE provider_configs DROP CONSTRAINT IF EXISTS provider_configs_channel_fk;
DROP TRIGGER IF EXISTS settings_daily_cap_allocations ON settings;
DROP FUNCTION IF EXISTS check_daily_cap_vs_allocations();
DROP TABLE IF EXISTS channels;
DROP FUNCTION IF EXISTS check_channel_allocations();
DROP TABLE IF EXISTS niche_evidence;
DROP TABLE IF EXISTS niches;
DROP FUNCTION IF EXISTS pillars_valid(jsonb);
DROP FUNCTION IF EXISTS niche_scores_valid(jsonb);
