-- migrate:up
-- Enum types from data-model.md "Enum types" and the shared updated_at trigger function.

CREATE TYPE niche_status AS ENUM ('recommended', 'approved', 'rejected', 'retired');
CREATE TYPE channel_status AS ENUM ('system', 'onboarding', 'active', 'paused', 'auth_failed');
CREATE TYPE video_format AS ENUM ('short', 'long');
CREATE TYPE video_status AS ENUM (
  'planned', 'producing', 'budget_blocked', 'quality_failed', 'failed', 'skipped',
  'ready_for_review', 'rejected', 'approved', 'publishing', 'published', 'abandoned'
);
CREATE TYPE stage_name AS ENUM (
  'topic_select', 'research', 'script_write', 'script_check', 'storyboard', 'images',
  'video_clips', 'voiceover', 'captions', 'thumbnail', 'metadata', 'render', 'validate',
  'package', 'review_request', 'upload', 'publish'
);
CREATE TYPE stage_status AS ENUM (
  'pending', 'running', 'waiting', 'succeeded', 'failed', 'skipped', 'budget_blocked'
);
CREATE TYPE topic_status AS ENUM ('candidate', 'selected', 'used', 'rejected', 'discarded');
CREATE TYPE visual_type AS ENUM ('image', 'clip', 'image_motion');
CREATE TYPE approval_subject AS ENUM ('niche', 'channel_link', 'video');
CREATE TYPE approval_decision AS ENUM (
  'approve_publish_now', 'approve_publish_at', 'approve_keep_private', 'approve', 'reject'
);
CREATE TYPE publication_status AS ENUM (
  'queued', 'uploading', 'processing', 'private', 'scheduled', 'public', 'failed'
);
CREATE TYPE cost_status AS ENUM ('reserved', 'settled', 'released');
CREATE TYPE event_level AS ENUM ('info', 'warning', 'error');

CREATE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

-- migrate:down
DROP FUNCTION IF EXISTS set_updated_at();
DROP TYPE IF EXISTS event_level;
DROP TYPE IF EXISTS cost_status;
DROP TYPE IF EXISTS publication_status;
DROP TYPE IF EXISTS approval_decision;
DROP TYPE IF EXISTS approval_subject;
DROP TYPE IF EXISTS visual_type;
DROP TYPE IF EXISTS topic_status;
DROP TYPE IF EXISTS stage_status;
DROP TYPE IF EXISTS stage_name;
DROP TYPE IF EXISTS video_status;
DROP TYPE IF EXISTS video_format;
DROP TYPE IF EXISTS channel_status;
DROP TYPE IF EXISTS niche_status;
