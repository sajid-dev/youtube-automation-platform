-- migrate:up
-- Budget ledger and functions (data-model.md "budget_days", "cost_entries", "Budget functions";
-- research R13). Every paid provider call is reserved before and settled after, in one transaction
-- each, serialized on the day's budget_days row. Errors are raised with the stable error code as the
-- message so callers can map them to the normalized error object.

CREATE TABLE budget_days (
  budget_date   date PRIMARY KEY,
  daily_cap_usd numeric(10,4) NOT NULL CHECK (daily_cap_usd >= 0),
  reserved_usd  numeric(10,4) NOT NULL DEFAULT 0 CHECK (reserved_usd >= 0),
  spent_usd     numeric(10,4) NOT NULL DEFAULT 0 CHECK (spent_usd >= 0),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER budget_days_updated_at BEFORE UPDATE ON budget_days
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE cost_entries (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  budget_date         date NOT NULL REFERENCES budget_days (budget_date),
  channel_id          bigint NOT NULL REFERENCES channels (id),
  video_id            bigint NULL REFERENCES videos (id),
  stage_run_id        bigint NULL REFERENCES stage_runs (id),
  capability          text NOT NULL,
  provider            text NOT NULL,
  model               text NOT NULL,
  attempt             smallint NOT NULL DEFAULT 1 CHECK (attempt >= 1),
  units_estimated     jsonb NULL,
  units_actual        jsonb NULL,
  estimated_usd       numeric(10,4) NOT NULL CHECK (estimated_usd >= 0),
  actual_usd          numeric(10,4) NULL CHECK (actual_usd >= 0),
  is_estimated_actual boolean NOT NULL DEFAULT false,
  status              cost_status NOT NULL,
  settled_at          timestamptz NULL,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  CHECK ((status = 'reserved') = (actual_usd IS NULL)),
  CHECK ((status = 'reserved') = (settled_at IS NULL))
);
CREATE INDEX cost_entries_video ON cost_entries (video_id) WHERE video_id IS NOT NULL;
CREATE INDEX cost_entries_day_channel ON cost_entries (budget_date, channel_id);
CREATE TRIGGER cost_entries_updated_at BEFORE UPDATE ON cost_entries
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER cost_entries_channel BEFORE INSERT OR UPDATE ON cost_entries
  FOR EACH ROW EXECUTE FUNCTION check_video_channel();

-- Budget day in the configured timezone (settings.timezone is the single timezone, plan.md §2).
CREATE FUNCTION budget_today() RETURNS date
LANGUAGE plpgsql STABLE AS $$
DECLARE
  tz text := setting('timezone') #>> '{}';
BEGIN
  IF tz IS NULL THEN
    RAISE EXCEPTION 'timezone_missing' USING DETAIL = 'settings.timezone is not set';
  END IF;
  RETURN (now() AT TIME ZONE tz)::date;
END;
$$;

-- Prices a units object (e.g. {"input_mtok":0.01,"output_mtok":0.002}) for one provider/model.
-- Fails closed: any unit without a price raises pricing_missing.
CREATE FUNCTION budget_price(p_provider text, p_model text, p_units jsonb, p_date date) RETURNS numeric
LANGUAGE plpgsql STABLE AS $$
DECLARE
  u     record;
  price numeric;
  total numeric := 0;
BEGIN
  IF p_units IS NULL OR jsonb_typeof(p_units) <> 'object' OR p_units = '{}'::jsonb THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = 'units must be a non-empty object';
  END IF;
  FOR u IN SELECT key, value FROM jsonb_each(p_units) LOOP
    IF jsonb_typeof(u.value) <> 'number' OR (u.value::text::numeric) < 0 THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = format('unit %s must be a non-negative number', u.key);
    END IF;
    SELECT usd_per_unit INTO price FROM provider_pricing
     WHERE provider = p_provider AND model = p_model AND unit = u.key AND effective_from <= p_date
     ORDER BY effective_from DESC LIMIT 1;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'pricing_missing'
        USING DETAIL = format('no price for %s / %s / %s', p_provider, p_model, u.key);
    END IF;
    total := total + price * (u.value::text::numeric);
  END LOOP;
  RETURN round(total, 4);
END;
$$;

-- Locks (creating if needed) the budget day row; refreshes the cap snapshot from current settings.
CREATE FUNCTION budget_lock_day(p_date date) RETURNS budget_days
LANGUAGE plpgsql AS $$
DECLARE
  cap numeric := (setting('daily_cap_usd'))::text::numeric;
  d   budget_days;
BEGIN
  IF cap IS NULL THEN
    RAISE EXCEPTION 'settings_missing' USING DETAIL = 'settings.daily_cap_usd is not set';
  END IF;
  INSERT INTO budget_days (budget_date, daily_cap_usd) VALUES (p_date, cap)
  ON CONFLICT (budget_date) DO NOTHING;
  SELECT * INTO d FROM budget_days WHERE budget_date = p_date FOR UPDATE;
  IF d.daily_cap_usd <> cap THEN
    UPDATE budget_days SET daily_cap_usd = cap WHERE budget_date = p_date RETURNING * INTO d;
  END IF;
  RETURN d;
END;
$$;

CREATE FUNCTION budget_reserve(p_channel_id bigint, p_video_id bigint, p_stage_run_id bigint,
                               p_capability text, p_provider text, p_model text, p_units jsonb)
RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  bdate        date := budget_today();
  est          numeric;
  d            budget_days;
  v            videos;
  video_cap    numeric;
  video_open   numeric;
  ch_alloc     numeric;
  ch_charged   numeric;
  v_attempt    smallint := 1;
  entry_id     bigint;
BEGIN
  est := budget_price(p_provider, p_model, p_units, bdate);
  d := budget_lock_day(bdate);

  IF p_video_id IS NOT NULL THEN
    SELECT * INTO v FROM videos WHERE id = p_video_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = format('video %s does not exist', p_video_id);
    END IF;
    video_cap := (setting('cap_per_video_usd') ->> v.format::text)::numeric;
    IF video_cap IS NULL THEN
      RAISE EXCEPTION 'settings_missing' USING DETAIL = 'settings.cap_per_video_usd is not set';
    END IF;
    SELECT coalesce(sum(estimated_usd), 0) INTO video_open
      FROM cost_entries WHERE video_id = p_video_id AND status = 'reserved';
    IF v.spent_usd + video_open + est > video_cap THEN
      RAISE EXCEPTION 'budget_exceeded_video'
        USING DETAIL = format('video %s: spent %s + reserved %s + estimate %s > cap %s',
                              p_video_id, v.spent_usd, video_open, est, video_cap);
    END IF;
  END IF;

  IF d.spent_usd + d.reserved_usd + est > d.daily_cap_usd THEN
    RAISE EXCEPTION 'budget_exceeded_day'
      USING DETAIL = format('%s: spent %s + reserved %s + estimate %s > cap %s',
                            bdate, d.spent_usd, d.reserved_usd, est, d.daily_cap_usd);
  END IF;

  SELECT daily_budget_usd INTO ch_alloc FROM channels WHERE id = p_channel_id;
  IF ch_alloc IS NOT NULL THEN
    SELECT coalesce(sum(CASE WHEN status = 'reserved' THEN estimated_usd ELSE actual_usd END), 0)
      INTO ch_charged
      FROM cost_entries WHERE budget_date = bdate AND channel_id = p_channel_id;
    IF ch_charged + est > ch_alloc THEN
      RAISE EXCEPTION 'budget_exceeded_channel'
        USING DETAIL = format('channel %s: charged %s + estimate %s > allocation %s',
                              p_channel_id, ch_charged, est, ch_alloc);
    END IF;
  END IF;

  IF p_stage_run_id IS NOT NULL THEN
    SELECT attempt INTO v_attempt FROM stage_runs WHERE id = p_stage_run_id AND video_id IS NOT DISTINCT FROM p_video_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = 'stage run does not belong to the video';
    END IF;
  END IF;

  INSERT INTO cost_entries (budget_date, channel_id, video_id, stage_run_id, capability, provider,
                            model, attempt, units_estimated, estimated_usd, status)
  VALUES (bdate, p_channel_id, p_video_id, p_stage_run_id, p_capability, p_provider, p_model,
          v_attempt, p_units, est, 'reserved')
  RETURNING id INTO entry_id;

  UPDATE budget_days SET reserved_usd = reserved_usd + est WHERE budget_date = bdate;
  RETURN entry_id;
END;
$$;

-- Records the actual cost. p_actual_usd from the provider when it reports one; otherwise the cost is
-- priced from p_units_actual (or the estimate when no units are given) and marked estimated.
CREATE FUNCTION budget_settle(p_entry_id bigint, p_units_actual jsonb, p_actual_usd numeric)
RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  e        cost_entries;
  actual   numeric;
  is_est   boolean := false;
BEGIN
  SELECT * INTO e FROM cost_entries WHERE id = p_entry_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = format('cost entry %s does not exist', p_entry_id);
  END IF;
  PERFORM budget_lock_day(e.budget_date);
  SELECT * INTO e FROM cost_entries WHERE id = p_entry_id FOR UPDATE;
  IF e.status <> 'reserved' THEN
    RAISE EXCEPTION 'cost_entry_not_open' USING DETAIL = format('cost entry %s is %s', p_entry_id, e.status);
  END IF;

  IF p_actual_usd IS NOT NULL THEN
    IF p_actual_usd < 0 THEN
      RAISE EXCEPTION 'invalid_input' USING DETAIL = 'actual cost must not be negative';
    END IF;
    actual := round(p_actual_usd, 4);
  ELSIF p_units_actual IS NOT NULL AND p_units_actual <> '{}'::jsonb THEN
    actual := budget_price(e.provider, e.model, p_units_actual, e.budget_date);
    is_est := true;
  ELSE
    actual := e.estimated_usd;
    is_est := true;
  END IF;

  UPDATE cost_entries
     SET status = 'settled', actual_usd = actual, units_actual = p_units_actual,
         is_estimated_actual = is_est, settled_at = now()
   WHERE id = p_entry_id;
  UPDATE budget_days
     SET reserved_usd = greatest(reserved_usd - e.estimated_usd, 0), spent_usd = spent_usd + actual
   WHERE budget_date = e.budget_date;
  IF e.video_id IS NOT NULL THEN
    UPDATE videos SET spent_usd = spent_usd + actual WHERE id = e.video_id;
  END IF;
END;
$$;

-- Zeroes a reservation for a request that was never sent.
CREATE FUNCTION budget_release(p_entry_id bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  e cost_entries;
BEGIN
  SELECT * INTO e FROM cost_entries WHERE id = p_entry_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'invalid_input' USING DETAIL = format('cost entry %s does not exist', p_entry_id);
  END IF;
  PERFORM budget_lock_day(e.budget_date);
  SELECT * INTO e FROM cost_entries WHERE id = p_entry_id FOR UPDATE;
  IF e.status <> 'reserved' THEN
    RAISE EXCEPTION 'cost_entry_not_open' USING DETAIL = format('cost entry %s is %s', p_entry_id, e.status);
  END IF;
  UPDATE cost_entries SET status = 'released', actual_usd = 0, settled_at = now() WHERE id = p_entry_id;
  UPDATE budget_days SET reserved_usd = greatest(reserved_usd - e.estimated_usd, 0)
   WHERE budget_date = e.budget_date;
END;
$$;

-- Remaining amounts for one channel and (optionally) one video, for the current budget day.
CREATE FUNCTION budget_status(p_channel_id bigint, p_video_id bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  bdate      date := budget_today();
  cap        numeric := (setting('daily_cap_usd'))::text::numeric;
  day_spent  numeric := 0;
  day_res    numeric := 0;
  v          videos;
  video_cap  numeric;
  video_res  numeric;
  ch_alloc   numeric;
  ch_charged numeric;
  result     jsonb;
BEGIN
  SELECT spent_usd, reserved_usd INTO day_spent, day_res FROM budget_days WHERE budget_date = bdate;
  day_spent := coalesce(day_spent, 0);
  day_res := coalesce(day_res, 0);
  result := jsonb_build_object(
    'budget_date', bdate, 'daily_cap_usd', cap, 'day_spent_usd', day_spent,
    'day_reserved_usd', day_res, 'day_remaining_usd', greatest(cap - day_spent - day_res, 0));

  SELECT daily_budget_usd INTO ch_alloc FROM channels WHERE id = p_channel_id;
  SELECT coalesce(sum(CASE WHEN status = 'reserved' THEN estimated_usd ELSE actual_usd END), 0)
    INTO ch_charged FROM cost_entries WHERE budget_date = bdate AND channel_id = p_channel_id;
  result := result || jsonb_build_object(
    'channel_allocation_usd', ch_alloc, 'channel_charged_usd', ch_charged,
    'channel_remaining_usd', CASE WHEN ch_alloc IS NULL THEN NULL ELSE greatest(ch_alloc - ch_charged, 0) END);

  IF p_video_id IS NOT NULL THEN
    SELECT * INTO v FROM videos WHERE id = p_video_id;
    video_cap := (setting('cap_per_video_usd') ->> v.format::text)::numeric;
    SELECT coalesce(sum(estimated_usd), 0) INTO video_res
      FROM cost_entries WHERE video_id = p_video_id AND status = 'reserved';
    result := result || jsonb_build_object(
      'video_cap_usd', video_cap, 'video_spent_usd', v.spent_usd, 'video_reserved_usd', video_res,
      'video_remaining_usd', greatest(video_cap - v.spent_usd - video_res, 0));
  END IF;
  RETURN result;
END;
$$;

-- migrate:down
DROP FUNCTION IF EXISTS budget_status(bigint, bigint);
DROP FUNCTION IF EXISTS budget_release(bigint);
DROP FUNCTION IF EXISTS budget_settle(bigint, jsonb, numeric);
DROP FUNCTION IF EXISTS budget_reserve(bigint, bigint, bigint, text, text, text, jsonb);
DROP FUNCTION IF EXISTS budget_lock_day(date);
DROP FUNCTION IF EXISTS budget_price(text, text, jsonb, date);
DROP FUNCTION IF EXISTS budget_today();
DROP TABLE IF EXISTS cost_entries;
DROP TABLE IF EXISTS budget_days;
