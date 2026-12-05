-- Test stack only (applied by scripts/run-tests.sh after migrations; never in production).
-- Forces zero-cost mock providers and mock Drive / YouTube / notification modes, and sets the
-- settings the Operator would normally enter (timezone, reviewer name, recipient), and turns the
-- scheduled production tick off.
INSERT INTO settings (key, value) VALUES
  ('integration_modes', '{"drive": "mock", "youtube": "mock", "notify": "record_only"}'),
  ('timezone',          '"UTC"'),
  ('operator_name',     '"Test Operator"'),
  ('notify_email',      '"operator@example.test"'),
  ('scheduler_enabled', 'false')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;

-- Test prompts are added to the versions the migrations set; the scheduled tick stays off so tests
-- decide when production runs (they call main-production-tick through the test harness).
UPDATE settings SET value = value || '{"test/greeting": 1}' WHERE key = 'prompt_versions';

-- Two statements so the one-active-config index never sees two active rows for one route.
UPDATE provider_configs SET is_active = false WHERE provider <> 'mock';
UPDATE provider_configs SET is_active = true WHERE provider = 'mock';

-- Mock YouTube calls are charged against the real quota rows (quota accounting is under test). A full
-- test run makes thousands of mock searches and channel checks, more than the 10,000-unit default
-- allows in one Pacific day, so the test stack gets a high limit; quota tests set usage relative to it.
UPDATE provider_quotas SET daily_limit = 1000000 WHERE provider = 'youtube';
