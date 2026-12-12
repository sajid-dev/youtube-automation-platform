-- migrate:up
-- Spec 028: the compliance stage, before package. Alone in its migration: PostgreSQL cannot use a new enum value
-- in the transaction that adds it.
ALTER TYPE stage_name ADD VALUE IF NOT EXISTS 'compliance' BEFORE 'package';

-- migrate:down
-- PostgreSQL cannot remove an enum value; the type is dropped with the earlier migrations.
