-- migrate:up
-- One time zone (Operator decision 2026-12-06): settings.timezone, set on the web Settings page, is the
-- only time zone. The containers, n8n and the backup loop run in UTC; jobs that run at a local time of
-- day tick often and claim their run here, once per local day, after that time.
CREATE TABLE schedule_runs (
  job        text NOT NULL CHECK (job ~ '^[a-z0-9_]+$'),
  local_day  date NOT NULL,
  claimed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (job, local_day)
);

-- The current time in settings.timezone (timezone_missing while it is unset).
CREATE FUNCTION local_now() RETURNS timestamp
LANGUAGE plpgsql STABLE AS $$
DECLARE
  tz text := setting('timezone') #>> '{}';
BEGIN
  IF tz IS NULL THEN
    RAISE EXCEPTION 'timezone_missing' USING DETAIL = 'settings.timezone is not set';
  END IF;
  RETURN now() AT TIME ZONE tz;
END $$;

-- True once per local day for a job, the first time it is asked at or after p_at local time; false
-- before that time, after the claim, and while settings.timezone is unset (the job then waits).
CREATE FUNCTION claim_daily_run(p_job text, p_at time) RETURNS boolean
LANGUAGE plpgsql AS $$
DECLARE
  t timestamp;
  ok boolean;
BEGIN
  IF setting('timezone') #>> '{}' IS NULL THEN
    RETURN false;
  END IF;
  t := local_now();
  IF t::time < p_at THEN
    RETURN false;
  END IF;
  INSERT INTO schedule_runs (job, local_day) VALUES (p_job, t::date)
    ON CONFLICT DO NOTHING RETURNING true INTO ok;
  RETURN coalesce(ok, false);
END $$;

-- migrate:down
DROP FUNCTION IF EXISTS claim_daily_run(text, time);
DROP FUNCTION IF EXISTS local_now();
DROP TABLE IF EXISTS schedule_runs;
