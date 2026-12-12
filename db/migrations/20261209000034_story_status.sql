-- migrate:up
-- The status of a story waiting for approval (FR-1722). On its own: PostgreSQL cannot use a new enum value in the
-- transaction that adds it; the next migration uses it.
ALTER TYPE video_status ADD VALUE IF NOT EXISTS 'story_review' AFTER 'producing';

-- migrate:down
-- PostgreSQL cannot drop an enum value; it stays, unused.
