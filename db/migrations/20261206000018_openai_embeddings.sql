-- migrate:up
-- A second live embedding provider, OpenAI (research R10 update, 2026-12-06). Anthropic offers no embedding
-- model, so the choice is Voyage AI or OpenAI. Inactive until the Operator enters the openai-api credential,
-- sets a text-embedding-3 model and activates it (docs/runbooks/provider-keys.md). Both providers write
-- 1024-dimension vectors; vectors from different models are not comparable, so switching provider means
-- older topics are compared by wording only until they are embedded again (embedding_model records which).
INSERT INTO provider_configs (capability, route, provider, model, params, is_active)
SELECT 'embedding', 'default', 'openai', 'set-at-setup', '{"output_dimension": 1024}'::jsonb, false
 WHERE NOT EXISTS (SELECT 1 FROM provider_configs p
                    WHERE p.capability = 'embedding' AND p.provider = 'openai' AND p.channel_id IS NULL);

-- migrate:down
DELETE FROM provider_configs WHERE capability = 'embedding' AND provider = 'openai';
