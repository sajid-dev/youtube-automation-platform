-- migrate:up
-- Default configuration (data-model.md "Seeded keys"; research R5, R6, R7, R8).
-- Re-running is a no-op (ON CONFLICT DO NOTHING / NOT EXISTS). No real provider prices are seeded:
-- the Operator enters them (docs/runbooks/provider-pricing.md), and until then every paid call fails
-- closed with pricing_missing. Only the zero-cost mock provider is priced.

INSERT INTO settings (key, value) VALUES
  ('timezone',                   'null'),  -- must be set by the Operator; planning refuses until set
  ('operator_name',              'null'),  -- recorded as approvals.reviewer
  ('notify_email',               'null'),  -- recipient of notifications (sender is the SMTP credential)
  ('daily_start_time',           '"06:00"'),
  ('daily_total',                '3'),
  ('daily_mix',                  '{"short": 2, "long": 1}'),
  ('cap_per_video_usd',          '{"short": 5, "long": 10}'),
  ('daily_cap_usd',              '30'),
  ('estimated_cost_usd',         '{"short": 4, "long": 8}'),
  ('max_parallel_videos',        '2'),
  ('max_attempts',               '3'),
  ('retry_base_seconds',         '60'),
  ('lease_minutes',              '20'),
  ('duration_range_s',           '{"short": [30, 60], "long": [300, 600]}'),
  ('clip_limit',                 '{"short": 2, "long": 4}'),
  ('caption_tolerance_ms',       '300'),
  ('topic_similarity_threshold', '0.45'),
  ('review_reminder_hours',      '24'),
  ('resume_budget_blocked',      'false'),
  ('niche_discovery_cap_usd',    '3'),
  ('stage_workflows',            '{}'),
  ('prompt_versions',            '{}'),
  ('work_retention_days',        '7'),
  ('integration_modes',          '{"drive": "live", "youtube": "live", "notify": "email"}')
ON CONFLICT (key) DO NOTHING;

-- Text: Claude Opus 5.5 for every route, effort per route (research R6). Active by default.
INSERT INTO provider_configs (capability, route, provider, model, params, is_active)
SELECT v.capability, v.route, 'anthropic', 'claude-opus-5-5', v.params::jsonb, true
  FROM (VALUES
    ('llm',          'default',      '{"effort": "medium"}'),
    ('llm',          'topic_select', '{"effort": "medium"}'),
    ('llm',          'storyboard',   '{"effort": "medium"}'),
    ('llm',          'script_write', '{"effort": "high"}'),
    ('llm',          'script_check', '{"effort": "high"}'),
    ('llm',          'metadata',     '{"effort": "low"}'),
    ('llm',          'thumbnail',    '{"effort": "low"}'),
    ('web_research', 'default',      '{"effort": "medium", "max_uses": 5}')
  ) AS v (capability, route, params)
 WHERE NOT EXISTS (SELECT 1 FROM provider_configs p
                    WHERE p.capability = v.capability AND p.route = v.route
                      AND p.provider = 'anthropic' AND p.channel_id IS NULL);

-- Images, clips, voiceover: the provider is decided (fal.ai, ElevenLabs) but the endpoint/model IDs
-- must be chosen and verified at setup (research R7, R8), so these rows start inactive with a
-- placeholder model. The Operator sets `model` and activates them.
INSERT INTO provider_configs (capability, route, provider, model, params, is_active)
SELECT v.capability, 'default', v.provider, 'set-at-setup', v.params::jsonb, false
  FROM (VALUES
    ('image',      'fal',        '{}'),
    ('video_clip', 'fal',        '{}'),
    ('tts',        'elevenlabs', '{}')
  ) AS v (capability, provider, params)
 WHERE NOT EXISTS (SELECT 1 FROM provider_configs p
                    WHERE p.capability = v.capability AND p.route = 'default'
                      AND p.provider = v.provider AND p.channel_id IS NULL);

-- Mock provider for every capability: inactive in production, activated by the test stack seed and
-- forced by dry_run (constitution VI, research R14).
INSERT INTO provider_configs (capability, route, provider, model, params, is_active)
SELECT c, 'default', 'mock', 'mock', '{}', false
  FROM unnest(ARRAY['llm', 'web_research', 'image', 'video_clip', 'tts']) AS c
 WHERE NOT EXISTS (SELECT 1 FROM provider_configs p
                    WHERE p.capability = c AND p.route = 'default' AND p.provider = 'mock'
                      AND p.channel_id IS NULL);

INSERT INTO provider_pricing (provider, model, unit, usd_per_unit, effective_from)
SELECT 'mock', 'mock', u, 0, DATE '2026-01-01'
  FROM unnest(ARRAY['input_mtok', 'output_mtok', 'cache_read_mtok', 'cache_write_mtok',
                    'web_search_1k', 'image', 'video_second', 'tts_1k_chars']) AS u
ON CONFLICT (provider, model, unit, effective_from) DO NOTHING;

-- YouTube Data API quota costs per method. confirmed = false: the Operator confirms each number in
-- the Google Cloud Console during channel onboarding (research R5; documentation was inconsistent
-- about upload costs in late 2026).
-- One row per method: 20261206000019 moves two of them to other buckets, so the check ignores the bucket.
INSERT INTO provider_quotas (provider, bucket, method, unit_cost, daily_limit, reset_timezone, confirmed)
SELECT v.* FROM (VALUES
  ('youtube', 'youtube_default', 'channels.list',      1,    10000, 'America/Los_Angeles', false),
  ('youtube', 'youtube_default', 'videos.list',        1,    10000, 'America/Los_Angeles', false),
  ('youtube', 'youtube_default', 'playlistItems.list', 1,    10000, 'America/Los_Angeles', false),
  ('youtube', 'youtube_default', 'videos.insert',      1600, 10000, 'America/Los_Angeles', false),
  ('youtube', 'youtube_default', 'videos.update',      50,   10000, 'America/Los_Angeles', false),
  ('youtube', 'youtube_default', 'captions.insert',    400,  10000, 'America/Los_Angeles', false),
  ('youtube', 'youtube_default', 'thumbnails.set',     50,   10000, 'America/Los_Angeles', false),
  ('youtube', 'youtube_default', 'search.list',        100,  10000, 'America/Los_Angeles', false)
) AS v (provider, bucket, method, unit_cost, daily_limit, reset_timezone, confirmed)
 WHERE NOT EXISTS (SELECT 1 FROM provider_quotas q WHERE q.provider = v.provider AND q.method = v.method);

-- migrate:down
DELETE FROM provider_quotas WHERE provider = 'youtube' AND NOT confirmed;
DELETE FROM provider_pricing WHERE provider = 'mock';
DELETE FROM provider_configs
 WHERE provider = 'mock'
    OR (provider IN ('fal', 'elevenlabs') AND model = 'set-at-setup')
    OR (provider = 'anthropic' AND model = 'claude-opus-5-5' AND channel_id IS NULL);
DELETE FROM settings WHERE key IN ('timezone', 'operator_name', 'notify_email', 'daily_start_time',
  'daily_total', 'daily_mix', 'cap_per_video_usd', 'daily_cap_usd', 'estimated_cost_usd',
  'max_parallel_videos', 'max_attempts', 'retry_base_seconds', 'lease_minutes', 'duration_range_s',
  'clip_limit', 'caption_tolerance_ms', 'topic_similarity_threshold', 'review_reminder_hours',
  'resume_budget_blocked', 'niche_discovery_cap_usd', 'stage_workflows', 'prompt_versions',
  'work_retention_days', 'integration_modes');
