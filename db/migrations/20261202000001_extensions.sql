-- migrate:up
-- Extensions used by the application schema. pg_trgm backs topic near-duplicate detection.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- migrate:down
DROP EXTENSION IF EXISTS pg_trgm;
