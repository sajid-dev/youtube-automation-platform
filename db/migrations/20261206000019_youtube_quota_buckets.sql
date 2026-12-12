-- migrate:up
-- YouTube Data API quotas as Google now documents them (developers.google.com/youtube/v3/determine_quota_cost,
-- checked 2026-12-06): a project gets 100 videos.insert calls and 100 search.list calls a day, each in a
-- bucket of its own at 1 unit per call, and 10,000 units a day for all other methods. The defaults from
-- 20261202000008 charged both methods to the shared 10,000-unit bucket (1600 and 100 units), so six
-- uploads a day used it up. Rows the Operator already confirmed are left alone.
UPDATE provider_quotas SET bucket = 'youtube_upload', unit_cost = 1, daily_limit = 100
 WHERE provider = 'youtube' AND method = 'videos.insert' AND NOT confirmed;
UPDATE provider_quotas SET bucket = 'youtube_search', unit_cost = 1, daily_limit = 100
 WHERE provider = 'youtube' AND method = 'search.list' AND NOT confirmed;

-- migrate:down
UPDATE provider_quotas SET bucket = 'youtube_default', unit_cost = 1600, daily_limit = 10000
 WHERE provider = 'youtube' AND method = 'videos.insert' AND NOT confirmed;
UPDATE provider_quotas SET bucket = 'youtube_default', unit_cost = 100, daily_limit = 10000
 WHERE provider = 'youtube' AND method = 'search.list' AND NOT confirmed;
