-- migrate:up
-- Assets, approvals, publications, events (data-model.md "assets" and "Control"), the
-- channel-consistency triggers, the approval-void trigger, and the channel activation trigger.

-- Constitution IV: a row that names a video must belong to that video's channel.
CREATE FUNCTION check_video_channel() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  v_channel bigint;
BEGIN
  IF NEW.video_id IS NOT NULL THEN
    SELECT channel_id INTO v_channel FROM videos WHERE id = NEW.video_id;
    IF v_channel IS DISTINCT FROM NEW.channel_id THEN
      RAISE EXCEPTION 'channel_mismatch'
        USING DETAIL = format('%s row names channel %s but video %s belongs to channel %s',
                              TG_TABLE_NAME, NEW.channel_id, NEW.video_id, v_channel);
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

CREATE TABLE assets (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  video_id       bigint NOT NULL REFERENCES videos (id),
  channel_id     bigint NOT NULL REFERENCES channels (id),
  scene_id       bigint NULL REFERENCES scenes (id),
  asset_type     text NOT NULL CHECK (asset_type IN ('script', 'research_sources', 'storyboard',
                   'metadata', 'voiceover', 'scene_audio', 'alignment', 'captions_srt',
                   'captions_vtt', 'captions_json', 'captions_ass', 'thumbnail', 'image', 'clip',
                   'final_video', 'quality_report', 'cost_report', 'intermediate')),
  relative_path  text NOT NULL CHECK (relative_path ~ '^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$'
                                      AND relative_path !~ '(^|/)\.\.?(/|$)'),
  drive_file_id  text NULL UNIQUE,
  sha256         text NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  bytes          bigint NULL CHECK (bytes >= 0),
  mime_type      text NULL,
  duration_ms    int NULL CHECK (duration_ms >= 0),
  width          int NULL CHECK (width > 0),
  height         int NULL CHECK (height > 0),
  provider       text NULL,
  model          text NULL,
  prompt_version text NULL,
  version        int NOT NULL DEFAULT 1 CHECK (version >= 1),
  stored_at      timestamptz NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (video_id, asset_type, relative_path),
  CHECK (stored_at IS NULL OR (drive_file_id IS NOT NULL AND sha256 IS NOT NULL AND bytes IS NOT NULL))
);
CREATE TRIGGER assets_updated_at BEFORE UPDATE ON assets
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER assets_channel BEFORE INSERT OR UPDATE ON assets
  FOR EACH ROW EXECUTE FUNCTION check_video_channel();

CREATE FUNCTION check_asset_scene() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.scene_id IS NOT NULL
     AND NOT EXISTS (SELECT 1 FROM scenes WHERE id = NEW.scene_id AND video_id = NEW.video_id) THEN
    RAISE EXCEPTION 'scene_mismatch' USING DETAIL = 'scene belongs to another video';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER assets_scene BEFORE INSERT OR UPDATE ON assets
  FOR EACH ROW EXECUTE FUNCTION check_asset_scene();

CREATE TABLE approvals (
  id                       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  subject_type             approval_subject NOT NULL,
  niche_id                 bigint NULL REFERENCES niches (id),
  video_id                 bigint NULL REFERENCES videos (id),
  channel_id               bigint NOT NULL REFERENCES channels (id),
  decision                 approval_decision NOT NULL,
  publish_at               timestamptz NULL,
  contains_synthetic_media boolean NULL,
  reviewer                 text NOT NULL CHECK (length(reviewer) > 0),
  reason                   text NULL,
  video_sha256             text NULL CHECK (video_sha256 ~ '^[0-9a-f]{64}$'),
  metadata_sha256          text NULL CHECK (metadata_sha256 ~ '^[0-9a-f]{64}$'),
  is_void                  boolean NOT NULL DEFAULT false,
  decided_at               timestamptz NOT NULL,
  created_at               timestamptz NOT NULL DEFAULT now(),
  updated_at               timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT approvals_subject_fields CHECK (
    (subject_type = 'video' AND video_id IS NOT NULL AND niche_id IS NULL
       AND decision IN ('approve_publish_now', 'approve_publish_at', 'approve_keep_private', 'reject'))
    OR (subject_type IN ('niche', 'channel_link') AND niche_id IS NOT NULL AND video_id IS NULL
       AND decision IN ('approve', 'reject'))),
  CONSTRAINT approvals_publish_at CHECK (decision <> 'approve_publish_at' OR publish_at IS NOT NULL),
  CONSTRAINT approvals_video_fields CHECK (
    subject_type <> 'video' OR decision = 'reject'
    OR (contains_synthetic_media IS NOT NULL AND video_sha256 IS NOT NULL AND metadata_sha256 IS NOT NULL)),
  CONSTRAINT approvals_reject_reason CHECK (
    decision <> 'reject' OR length(coalesce(reason, '')) BETWEEN 3 AND 500)
);
-- One standing decision per subject; a voided approval allows a new review.
CREATE UNIQUE INDEX approvals_one_per_video ON approvals (video_id)
  WHERE subject_type = 'video' AND NOT is_void;
CREATE UNIQUE INDEX approvals_one_per_niche ON approvals (niche_id)
  WHERE subject_type = 'niche' AND NOT is_void;
CREATE UNIQUE INDEX approvals_one_per_link ON approvals (niche_id, channel_id)
  WHERE subject_type = 'channel_link' AND NOT is_void;
CREATE TRIGGER approvals_updated_at BEFORE UPDATE ON approvals
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER approvals_channel BEFORE INSERT OR UPDATE ON approvals
  FOR EACH ROW EXECUTE FUNCTION check_video_channel();

CREATE FUNCTION check_approval_channel() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  is_system boolean;
BEGIN
  SELECT status = 'system' INTO is_system FROM channels WHERE id = NEW.channel_id;
  IF NEW.subject_type = 'niche' AND NOT is_system THEN
    RAISE EXCEPTION 'channel_mismatch' USING DETAIL = 'niche approvals belong to the _global channel';
  END IF;
  IF NEW.subject_type IN ('channel_link', 'video') AND is_system THEN
    RAISE EXCEPTION 'channel_mismatch' USING DETAIL = 'channel links and videos need a real channel';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER approvals_subject_channel BEFORE INSERT OR UPDATE ON approvals
  FOR EACH ROW EXECUTE FUNCTION check_approval_channel();

-- Constitution V: replacing the reviewed video or metadata voids the approval and returns an
-- approved video to review.
CREATE FUNCTION void_approval_on_asset_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT'
     OR NEW.sha256 IS DISTINCT FROM OLD.sha256
     OR NEW.version IS DISTINCT FROM OLD.version
     OR NEW.drive_file_id IS DISTINCT FROM OLD.drive_file_id THEN
    UPDATE approvals SET is_void = true
     WHERE subject_type = 'video' AND video_id = NEW.video_id AND NOT is_void;
    UPDATE videos SET status = 'ready_for_review'
     WHERE id = NEW.video_id AND status = 'approved';
  END IF;
  RETURN NULL;
END;
$$;
CREATE TRIGGER assets_void_approval AFTER INSERT OR UPDATE ON assets
  FOR EACH ROW WHEN (NEW.asset_type IN ('final_video', 'metadata'))
  EXECUTE FUNCTION void_approval_on_asset_change();

-- FR-1201: a channel becomes active only with an approved niche and an approved channel link.
CREATE FUNCTION check_channel_activation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'active'
     AND (TG_OP = 'INSERT' OR OLD.status <> 'active' OR NEW.niche_id IS DISTINCT FROM OLD.niche_id) THEN
    IF NOT EXISTS (SELECT 1 FROM niches WHERE id = NEW.niche_id AND status = 'approved') THEN
      RAISE EXCEPTION 'channel_activation_refused' USING DETAIL = 'the channel''s niche is not approved';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM approvals
                    WHERE subject_type = 'channel_link' AND niche_id = NEW.niche_id
                      AND channel_id = NEW.id AND decision = 'approve' AND NOT is_void) THEN
      RAISE EXCEPTION 'channel_activation_refused'
        USING DETAIL = 'the niche-to-channel link has not been approved';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER channels_activation BEFORE INSERT OR UPDATE OF status, niche_id ON channels
  FOR EACH ROW EXECUTE FUNCTION check_channel_activation();

CREATE TABLE publications (
  video_id          bigint PRIMARY KEY REFERENCES videos (id),
  channel_id        bigint NOT NULL REFERENCES channels (id),
  status            publication_status NOT NULL DEFAULT 'queued',
  upload_intent_at  timestamptz NULL,
  youtube_video_id  text NULL UNIQUE,
  youtube_url       text NULL,
  privacy           text NULL CHECK (privacy IN ('private', 'public')),
  publish_at        timestamptz NULL,
  processed_at      timestamptz NULL,
  published_at      timestamptz NULL,
  captions_uploaded boolean NOT NULL DEFAULT false,
  thumbnail_applied boolean NOT NULL DEFAULT false,
  last_error        text NULL,
  attempts          smallint NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER publications_updated_at BEFORE UPDATE ON publications
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER publications_channel BEFORE INSERT OR UPDATE ON publications
  FOR EACH ROW EXECUTE FUNCTION check_video_channel();

CREATE TABLE events (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at      timestamptz NOT NULL DEFAULT now(),
  level            event_level NOT NULL,
  type             text NOT NULL CHECK (type ~ '^[a-z][a-z0-9_]*$'),
  channel_id       bigint NOT NULL REFERENCES channels (id),
  video_id         bigint NULL REFERENCES videos (id),
  stage            stage_name NULL,
  n8n_execution_id text NULL,
  message          text NOT NULL DEFAULT '',
  data             jsonb NOT NULL DEFAULT '{}',
  notified_at      timestamptz NULL,
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX events_video_time ON events (video_id, occurred_at);
CREATE INDEX events_type_time ON events (type, occurred_at);
CREATE TRIGGER events_channel BEFORE INSERT OR UPDATE ON events
  FOR EACH ROW EXECUTE FUNCTION check_video_channel();

-- migrate:down
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS publications;
DROP TRIGGER IF EXISTS channels_activation ON channels;
DROP FUNCTION IF EXISTS check_channel_activation();
DROP TABLE IF EXISTS approvals;
DROP FUNCTION IF EXISTS check_approval_channel();
DROP TABLE IF EXISTS assets;
DROP FUNCTION IF EXISTS void_approval_on_asset_change();
DROP FUNCTION IF EXISTS check_asset_scene();
DROP FUNCTION IF EXISTS check_video_channel();
