-- migrate:up
-- Production tables (data-model.md "Production").

CREATE TABLE daily_plans (
  plan_date   date PRIMARY KEY,
  status      text NOT NULL CHECK (status IN ('planned', 'no_eligible_channels')),
  total_slots int NOT NULL CHECK (total_slots BETWEEN 0 AND 20),
  mix         jsonb NOT NULL DEFAULT '{}',
  allocations jsonb NOT NULL DEFAULT '{}',
  notes       text NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER daily_plans_updated_at BEFORE UPDATE ON daily_plans
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE topics (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  channel_id       bigint NOT NULL REFERENCES channels (id),
  pillar_key       text NOT NULL,
  title            text NOT NULL CHECK (length(title) > 0),
  summary          text NOT NULL,
  normalized_text  text NOT NULL,
  status           topic_status NOT NULL,
  selection_score  numeric(4,2) NULL,
  rejection_reason text NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX topics_normalized_trgm ON topics USING gin (normalized_text gin_trgm_ops);
CREATE INDEX topics_channel_created ON topics (channel_id, created_at);
CREATE TRIGGER topics_updated_at BEFORE UPDATE ON topics
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE videos (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  channel_id         bigint NOT NULL REFERENCES channels (id),
  production_date    date NOT NULL REFERENCES daily_plans (plan_date),
  slot_number        smallint NOT NULL CHECK (slot_number BETWEEN 1 AND 20),
  sequence_no        smallint NULL CHECK (sequence_no BETWEEN 1 AND 999),
  format             video_format NOT NULL,
  topic_id           bigint NULL UNIQUE REFERENCES topics (id),
  status             video_status NOT NULL DEFAULT 'planned',
  current_stage      stage_name NULL,
  next_attempt_at    timestamptz NULL,
  lease_owner        text NULL,
  lease_expires_at   timestamptz NULL,
  drive_folder_id    text NULL,
  work_dir           text NULL CHECK (work_dir ~ '^/work/'),
  title              text NULL,
  skip_reason        text NULL,
  failure_reason     text NULL,
  estimated_cost_usd numeric(10,4) NOT NULL DEFAULT 0 CHECK (estimated_cost_usd >= 0),
  spent_usd          numeric(10,4) NOT NULL DEFAULT 0 CHECK (spent_usd >= 0),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT videos_production_key UNIQUE (channel_id, production_date, slot_number),
  CONSTRAINT videos_sequence_key UNIQUE (channel_id, production_date, sequence_no),
  CHECK ((lease_owner IS NULL) = (lease_expires_at IS NULL))
);
CREATE INDEX videos_tick ON videos (status, next_attempt_at);
CREATE TRIGGER videos_updated_at BEFORE UPDATE ON videos
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Video state machine (data-model.md "Video state transitions"). Anything else is rejected.
CREATE FUNCTION video_transition_allowed(from_s video_status, to_s video_status) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT from_s = to_s OR (from_s, to_s) IN (
    ('planned', 'producing'), ('planned', 'skipped'),
    ('producing', 'budget_blocked'), ('producing', 'quality_failed'), ('producing', 'failed'),
    ('producing', 'skipped'), ('producing', 'ready_for_review'),
    ('budget_blocked', 'producing'), ('budget_blocked', 'abandoned'),
    ('failed', 'producing'), ('failed', 'abandoned'), ('failed', 'publishing'),
    ('quality_failed', 'producing'), ('quality_failed', 'abandoned'),
    ('ready_for_review', 'approved'), ('ready_for_review', 'rejected'),
    ('approved', 'publishing'), ('approved', 'ready_for_review'),
    ('publishing', 'published'), ('publishing', 'failed')
  )
$$;

CREATE FUNCTION check_video_row() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'planned' THEN
      RAISE EXCEPTION 'invalid_video_transition' USING DETAIL = 'a new video must start as planned';
    END IF;
  ELSIF NOT video_transition_allowed(OLD.status, NEW.status) THEN
    RAISE EXCEPTION 'invalid_video_transition'
      USING DETAIL = format('video %s: %s -> %s is not allowed', OLD.id, OLD.status, NEW.status);
  END IF;
  IF TG_OP = 'INSERT' OR NEW.channel_id IS DISTINCT FROM OLD.channel_id THEN
    IF EXISTS (SELECT 1 FROM channels WHERE id = NEW.channel_id AND status = 'system') THEN
      RAISE EXCEPTION 'system_channel_cannot_produce';
    END IF;
  END IF;
  IF NEW.topic_id IS NOT NULL AND (TG_OP = 'INSERT' OR NEW.topic_id IS DISTINCT FROM OLD.topic_id
                                   OR NEW.channel_id IS DISTINCT FROM OLD.channel_id) THEN
    IF NOT EXISTS (SELECT 1 FROM topics WHERE id = NEW.topic_id AND channel_id = NEW.channel_id) THEN
      RAISE EXCEPTION 'channel_mismatch' USING DETAIL = 'topic belongs to another channel';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER videos_check BEFORE INSERT OR UPDATE ON videos
  FOR EACH ROW EXECUTE FUNCTION check_video_row();

CREATE TABLE scenes (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  video_id            bigint NOT NULL REFERENCES videos (id) ON DELETE CASCADE,
  scene_no            smallint NOT NULL CHECK (scene_no >= 1),
  narration           text NOT NULL,
  planned_duration_ms int NULL CHECK (planned_duration_ms > 0),
  audio_duration_ms   int NULL CHECK (audio_duration_ms > 0),
  visual_type         visual_type NOT NULL,
  visual_prompt       text NOT NULL,
  motion              text NULL CHECK (motion IN ('zoom_in', 'zoom_out', 'pan_left', 'pan_right', 'none')),
  onscreen_text       text NULL,
  shot                jsonb NULL,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (video_id, scene_no)
);
CREATE TRIGGER scenes_updated_at BEFORE UPDATE ON scenes
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE stage_runs (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  video_id         bigint NOT NULL REFERENCES videos (id),
  stage            stage_name NOT NULL,
  attempt          smallint NOT NULL CHECK (attempt >= 1),
  status           stage_status NOT NULL DEFAULT 'pending',
  n8n_execution_id text NULL,
  external_job_id  text NULL,
  poll_after       timestamptz NULL,
  started_at       timestamptz NULL,
  finished_at      timestamptz NULL,
  error_code       text NULL,
  error_message    text NULL,
  retryable        boolean NULL,
  outputs          jsonb NOT NULL DEFAULT '{}',
  feedback         jsonb NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (video_id, stage, attempt),
  CHECK (status <> 'waiting' OR external_job_id IS NOT NULL),
  CHECK (status <> 'failed' OR error_code IS NOT NULL)
);
-- FR-1604: no concurrent runs of the same stage for one video.
CREATE UNIQUE INDEX stage_runs_one_open ON stage_runs (video_id, stage)
  WHERE status IN ('pending', 'running', 'waiting');
CREATE INDEX stage_runs_execution ON stage_runs (n8n_execution_id) WHERE n8n_execution_id IS NOT NULL;
CREATE TRIGGER stage_runs_updated_at BEFORE UPDATE ON stage_runs
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- migrate:down
DROP TABLE IF EXISTS stage_runs;
DROP TABLE IF EXISTS scenes;
DROP TABLE IF EXISTS videos;
DROP FUNCTION IF EXISTS check_video_row();
DROP FUNCTION IF EXISTS video_transition_allowed(video_status, video_status);
DROP TABLE IF EXISTS topics;
DROP TABLE IF EXISTS daily_plans;
