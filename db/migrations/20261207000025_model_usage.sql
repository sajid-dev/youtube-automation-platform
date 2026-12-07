-- migrate:up
-- Model usage per run (Operator request 2026-12-07, spec FR-1412): every paid call records the run it
-- belongs to and what it was for, and the view model_usage gives one row per call with its tokens and
-- other units, for the web page /usage.
-- * cost_entries.run_key: the run outside a video (niche discovery nd-..., channel names cn-...), passed by
--   the caller to the capability and on to int-budget; video calls belong to their video and stage run.
-- * cost_entries.route and .step: the provider configuration route and the step (cap-llm: the prompt name).
-- * Earlier entries without a video get the run whose events (same run_key) span their creation time,
--   when exactly one run does.

ALTER TABLE cost_entries ADD COLUMN run_key text NULL, ADD COLUMN route text NULL, ADD COLUMN step text NULL;
CREATE INDEX cost_entries_run_key ON cost_entries (run_key) WHERE run_key IS NOT NULL;

WITH runs AS (
  SELECT data ->> 'run_key' AS run_key, min(occurred_at) AS started, max(occurred_at) AS ended
    FROM events WHERE data ? 'run_key' GROUP BY 1),
hits AS (
  SELECT ce.id, min(r.run_key) AS run_key, count(*) AS n
    FROM cost_entries ce JOIN runs r ON ce.created_at BETWEEN r.started AND r.ended
   WHERE ce.video_id IS NULL AND ce.run_key IS NULL
   GROUP BY ce.id)
UPDATE cost_entries ce SET run_key = h.run_key FROM hits h WHERE h.id = ce.id AND h.n = 1;

CREATE OR REPLACE FUNCTION budget_call(j jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  op      text := j ->> 'operation';
  ch      bigint := (j ->> 'channel_id')::bigint;
  vid     bigint := (j ->> 'video_id')::bigint;
  entry   bigint := (j ->> 'entry_id')::bigint;
  est     numeric;
  e       cost_entries;
  actual  numeric;
  warning text;
BEGIN
  IF op = 'reserve' THEN
    IF ch IS NULL THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'channel_id is required'; END IF;
    IF j ? 'limit_usd' THEN
      est := budget_price(j ->> 'provider', j ->> 'model', j -> 'units', budget_today());
      IF est > (j ->> 'limit_usd')::numeric THEN
        RAISE EXCEPTION 'budget_exceeded_run'
          USING DETAIL = format('estimate %s exceeds the remaining run budget %s', est, j ->> 'limit_usd');
      END IF;
    END IF;
    entry := budget_reserve(ch, vid, (j ->> 'stage_run_id')::bigint, j ->> 'capability', j ->> 'provider',
                            j ->> 'model', j -> 'units');
    -- Where the call belongs (FR-1412): the run outside a video, the configuration route, the step.
    UPDATE cost_entries SET run_key = left(nullif(btrim(j ->> 'run_key'), ''), 100),
                            route = left(nullif(btrim(j ->> 'route'), ''), 64),
                            step = left(nullif(btrim(j ->> 'step'), ''), 100)
     WHERE id = entry;
  ELSIF op = 'settle' THEN
    SELECT * INTO e FROM cost_entries WHERE id = entry;
    IF NOT FOUND THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'unknown cost entry'; END IF;
    BEGIN
      -- Costs are settled against the model the response reports (research R6).
      IF j ->> 'model' IS NOT NULL AND j ->> 'model' <> e.model AND j -> 'units' IS NOT NULL THEN
        actual := budget_price(e.provider, j ->> 'model', j -> 'units', e.budget_date);
        PERFORM budget_settle(entry, j -> 'units', actual);
        UPDATE cost_entries SET model = j ->> 'model', is_estimated_actual = true WHERE id = entry;
      ELSE
        PERFORM budget_settle(entry, j -> 'units', (j ->> 'actual_usd')::numeric);
      END IF;
    EXCEPTION WHEN raise_exception THEN
      IF SQLERRM <> 'pricing_missing' THEN RAISE; END IF;
      -- A unit in the response has no price: keep the estimate, marked estimated (fail closed on the
      -- next reserve, which prices the same units).
      PERFORM budget_settle(entry, NULL, NULL);
      warning := 'pricing_missing for a reported unit; the estimate was recorded';
    END;
  ELSIF op = 'release' THEN
    PERFORM budget_release(entry);
  ELSIF op <> 'status' THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = 'operation must be reserve, settle, release or status';
  END IF;

  IF entry IS NOT NULL THEN
    SELECT * INTO e FROM cost_entries WHERE id = entry;
    ch := e.channel_id;
    vid := e.video_id;
  END IF;
  RETURN jsonb_build_object(
    'operation', op, 'entry_id', entry, 'status', e.status, 'estimated_usd', e.estimated_usd,
    'actual_usd', e.actual_usd, 'is_estimated_actual', e.is_estimated_actual, 'warning', warning,
    'remaining', CASE WHEN ch IS NULL THEN NULL ELSE budget_status(ch, vid) END);
END;
$$;

-- One row per paid call. Units are the reported ones once settled, the estimate while reserved, none
-- when released; tokens are whole tokens (units in millions), searches, characters, images and seconds
-- are counts. run_id groups the calls of one run: the run key, else the video, else the budget day.
CREATE VIEW model_usage AS
SELECT ce.id, ce.created_at, ce.settled_at, ce.budget_date, ce.status::text AS status,
       ce.channel_id, c.slug AS channel_slug, c.display_name AS channel_name,
       ce.video_id, ce.stage_run_id, sr.stage::text AS stage, ce.attempt,
       ce.capability, ce.provider, ce.model, ce.route, coalesce(ce.step, sr.stage::text) AS step,
       CASE WHEN ce.run_key IS NOT NULL THEN ce.run_key
            WHEN ce.video_id IS NOT NULL THEN 'video-' || ce.video_id
            ELSE 'day-' || ce.budget_date END AS run_id,
       CASE WHEN ce.run_key LIKE 'nd-%' THEN 'niche_discovery'
            WHEN ce.run_key LIKE 'cn-%' THEN 'channel_names'
            WHEN ce.run_key IS NOT NULL THEN 'other'
            WHEN ce.video_id IS NOT NULL THEN 'video'
            ELSE 'unlinked' END AS run_kind,
       u.units, ce.status = 'reserved' AS units_estimated,
       round(coalesce((u.units ->> 'input_mtok')::numeric, 0) * 1000000)::bigint AS input_tokens,
       round(coalesce((u.units ->> 'output_mtok')::numeric, 0) * 1000000)::bigint AS output_tokens,
       round(coalesce((u.units ->> 'embed_mtok')::numeric, 0) * 1000000)::bigint AS embed_tokens,
       round(coalesce((u.units ->> 'web_search_1k')::numeric, 0) * 1000)::bigint AS web_searches,
       round(coalesce((u.units ->> 'tts_1k_chars')::numeric, 0) * 1000)::bigint AS tts_chars,
       coalesce((u.units ->> 'image')::numeric, 0) AS images,
       coalesce((u.units ->> 'video_second')::numeric, 0) AS video_seconds,
       ce.estimated_usd, ce.actual_usd, coalesce(ce.actual_usd, ce.estimated_usd) AS charged_usd, ce.is_estimated_actual
  FROM cost_entries ce
  JOIN channels c ON c.id = ce.channel_id
  LEFT JOIN stage_runs sr ON sr.id = ce.stage_run_id
  CROSS JOIN LATERAL (SELECT CASE ce.status WHEN 'settled' THEN coalesce(ce.units_actual, ce.units_estimated)
                                            WHEN 'reserved' THEN ce.units_estimated
                                            ELSE '{}'::jsonb END AS units) u;

-- migrate:down
DROP VIEW IF EXISTS model_usage;
CREATE OR REPLACE FUNCTION budget_call(j jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  op      text := j ->> 'operation';
  ch      bigint := (j ->> 'channel_id')::bigint;
  vid     bigint := (j ->> 'video_id')::bigint;
  entry   bigint := (j ->> 'entry_id')::bigint;
  est     numeric;
  e       cost_entries;
  actual  numeric;
  warning text;
BEGIN
  IF op = 'reserve' THEN
    IF ch IS NULL THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'channel_id is required'; END IF;
    IF j ? 'limit_usd' THEN
      est := budget_price(j ->> 'provider', j ->> 'model', j -> 'units', budget_today());
      IF est > (j ->> 'limit_usd')::numeric THEN
        RAISE EXCEPTION 'budget_exceeded_run'
          USING DETAIL = format('estimate %s exceeds the remaining run budget %s', est, j ->> 'limit_usd');
      END IF;
    END IF;
    entry := budget_reserve(ch, vid, (j ->> 'stage_run_id')::bigint, j ->> 'capability', j ->> 'provider',
                            j ->> 'model', j -> 'units');
  ELSIF op = 'settle' THEN
    SELECT * INTO e FROM cost_entries WHERE id = entry;
    IF NOT FOUND THEN RAISE EXCEPTION 'invalid_input' USING DETAIL = 'unknown cost entry'; END IF;
    BEGIN
      -- Costs are settled against the model the response reports (research R6).
      IF j ->> 'model' IS NOT NULL AND j ->> 'model' <> e.model AND j -> 'units' IS NOT NULL THEN
        actual := budget_price(e.provider, j ->> 'model', j -> 'units', e.budget_date);
        PERFORM budget_settle(entry, j -> 'units', actual);
        UPDATE cost_entries SET model = j ->> 'model', is_estimated_actual = true WHERE id = entry;
      ELSE
        PERFORM budget_settle(entry, j -> 'units', (j ->> 'actual_usd')::numeric);
      END IF;
    EXCEPTION WHEN raise_exception THEN
      IF SQLERRM <> 'pricing_missing' THEN RAISE; END IF;
      -- A unit in the response has no price: keep the estimate, marked estimated (fail closed on the
      -- next reserve, which prices the same units).
      PERFORM budget_settle(entry, NULL, NULL);
      warning := 'pricing_missing for a reported unit; the estimate was recorded';
    END;
  ELSIF op = 'release' THEN
    PERFORM budget_release(entry);
  ELSIF op <> 'status' THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = 'operation must be reserve, settle, release or status';
  END IF;

  IF entry IS NOT NULL THEN
    SELECT * INTO e FROM cost_entries WHERE id = entry;
    ch := e.channel_id;
    vid := e.video_id;
  END IF;
  RETURN jsonb_build_object(
    'operation', op, 'entry_id', entry, 'status', e.status, 'estimated_usd', e.estimated_usd,
    'actual_usd', e.actual_usd, 'is_estimated_actual', e.is_estimated_actual, 'warning', warning,
    'remaining', CASE WHEN ch IS NULL THEN NULL ELSE budget_status(ch, vid) END);
END;
$$;

DROP INDEX IF EXISTS cost_entries_run_key;
ALTER TABLE cost_entries DROP COLUMN step, DROP COLUMN route, DROP COLUMN run_key;
