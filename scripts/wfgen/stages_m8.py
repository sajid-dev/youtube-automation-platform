"""pgvector topic embeddings (2026-12-06): the embedding capability cap-embed.
Run: .venv/bin/python scripts/wfgen/stages_m8.py"""
from stage_common import Wf  # noqa: F401

BUDGET = "IntBudget0000001"
DIM = 1024

w = Wf("CapEmbed00000001", "cap-embed",
       "Embedding capability (constitution VI; research R10 update). Input {channel_id, video_id?, stage_run_id?, texts: "
       "1-64 strings of at most 8,000 characters, input_type?: document | query, route?, dry_run?}. The provider comes from "
       "provider_configs (capability embedding) through provider_config_for(); mock providers return deterministic "
       "hashed-word vectors; voyage calls POST <params.endpoint>/embeddings (default https://ai.mongodb.com/v1, the Atlas "
       "Embedding API; https://api.voyageai.com/v1 for older Voyage platform keys) with credential voyage-api; openai calls "
       "POST https://api.openai.com/v1/embeddings (text-embedding-3 models, dimensions 1024) with credential openai-api. "
       "Anthropic offers no embedding model, so Claude cannot fill this capability. "
       "Every call is reserved and settled through int-budget (unit embed_mtok). Returns {ok, result {embeddings, "
       f"dimensions: {DIM}, tokens}}, provider, model, usage, cost, error}}; provider_not_configured when no embedding "
       "provider is active. The live Voyage AI and OpenAI calls are unverified.", error_workflow=False)
w.start()
w.pg("Load config", """
WITH i AS (SELECT $1::jsonb AS j)
SELECT j AS input, provider_config_for('embedding', j) AS config FROM i;""")
w.code("Check input", r"""
const { input: j, config: cfg } = $json;
const fail = (code, message) => [{ json: { error: { retryable: false, code, message, provider: cfg ? cfg.provider : null, http_status: null } } }];
if (!Number.isSafeInteger(j.channel_id)) return fail('invalid_input', 'channel_id must be an integer');
const texts = j.texts;
if (!Array.isArray(texts) || texts.length < 1 || texts.length > 64 || !texts.every(t => typeof t === 'string' && t.trim() && t.length <= 8000))
  return fail('invalid_input', 'texts must be 1 to 64 non-empty strings of at most 8,000 characters');
const input_type = j.input_type === 'query' ? 'query' : 'document';
if (!cfg) return fail('provider_not_configured', 'no active embedding provider');
const mock = /^mock/.test(cfg.provider);
const route = mock ? 'mock' : cfg.provider;
if (!['mock', 'voyage', 'openai'].includes(route)) return fail('provider_not_supported', `no embedding client for provider ${cfg.provider}`);
const params = cfg.params || {};
const dims = Number(params.output_dimension || DIM);
if (dims !== DIM) return fail('invalid_config', `output_dimension must be DIM (the topics.embedding column)`);
if (!mock && (!cfg.model || cfg.model === 'set-at-setup')) return fail('invalid_config', `set the ${cfg.provider} embedding model in Settings > Providers`);
// Estimate: about one token per 3 characters, plus a little per text.
const tokens = texts.reduce((s, t) => s + Math.ceil(t.length / 3) + 8, 0);
let url = null, request = null;
if (route === 'voyage') {
  // Only the two documented Voyage AI hosts; the model API key decides which one (provider-keys runbook).
  const hosts = ['https://ai.mongodb.com/v1', 'https://api.voyageai.com/v1'];
  const base = String(params.endpoint || hosts[0]).replace(/\/+$/, '');
  if (!hosts.includes(base)) return fail('invalid_config', `voyage endpoint must be one of ${hosts.join(', ')}`);
  url = `${base}/embeddings`;
  request = { input: texts, model: cfg.model, input_type, output_dimension: DIM, truncation: true };
} else if (route === 'openai') {
  // Only text-embedding-3 and later take "dimensions"; OpenAI has no query/document input type.
  if (!/^text-embedding-3/.test(cfg.model)) return fail('invalid_config', 'openai embedding model must be a text-embedding-3 model (it must accept dimensions 1024)');
  url = 'https://api.openai.com/v1/embeddings';
  request = { input: texts, model: cfg.model, dimensions: DIM, encoding_format: 'float' };
} else {
  request = { input: texts, model: cfg.model };
}
const plan = { provider: cfg.provider, model: cfg.model, mock, route, url, tokens, count: texts.length, request };
return [{ json: { operation: 'reserve', channel_id: j.channel_id, video_id: j.video_id ?? null, stage_run_id: j.stage_run_id ?? null, run_key: j.run_key ?? null, route: j.route ?? null, step: j.step ?? j.prompt_name ?? null,
  capability: 'embedding', provider: cfg.provider, model: cfg.model, units: { embed_mtok: tokens / 1e6 }, plan } }];
""".replace("DIM", str(DIM)))
w.if_("Input ok?", "={{ !$json.error }}")
w.call("Reserve", BUDGET, onError="continueRegularOutput")
w.if_("Reserved?", "={{ $json.ok === true }}")
w.switch("Route", 3, "={{ ({ mock: 0, voyage: 1, openai: 2 })[$('Check input').first().json.plan.route] }}")
w.code("Mock vectors", r"""
// Deterministic stand-in: words and word pairs hashed into DIM signed buckets, then normalized, so texts
// that share most words get a high cosine similarity (tests), and nothing is sent anywhere.
const DIM = %d, plan = $('Check input').first().json.plan;
const fnv = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
const embed = (text) => {
  const v = new Array(DIM).fill(0);
  const words = String(text).toLowerCase().normalize('NFKD').replace(/[^a-z0-9\s]/g, ' ').split(/\s+/).filter(w => w.length > 2);
  const feats = [...words, ...words.slice(1).map((w, i) => `${words[i]} ${w}`)];
  for (const f of feats) { const h = fnv(f); v[h %% DIM] += (h & 1) ? -1 : 1; }
  const n = Math.sqrt(v.reduce((s, x) => s + x * x, 0)) || 1;
  return v.map(x => Math.round((x / n) * 1e6) / 1e6);
};
return [{ json: { embeddings: plan.request.input.map(embed), tokens: plan.tokens, model: plan.model } }];
""" % DIM)
w.add("Call Voyage", "n8n-nodes-base.httpRequest", 4.2, {
    "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth", "method": "POST",
    "url": "={{ $('Check input').first().json.plan.url }}", "sendBody": True, "contentType": "json", "specifyBody": "json",
    "jsonBody": "={{ JSON.stringify($('Check input').first().json.plan.request) }}", "options": {"timeout": 60000}},
    credentials={"httpHeaderAuth": {"id": "VoyageApiCred001", "name": "voyage-api"}}, onError="continueErrorOutput")
w.add("Call OpenAI", "n8n-nodes-base.httpRequest", 4.2, {
    "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth", "method": "POST",
    "url": "https://api.openai.com/v1/embeddings", "sendBody": True, "contentType": "json", "specifyBody": "json",
    "jsonBody": "={{ JSON.stringify($('Check input').first().json.plan.request) }}", "options": {"timeout": 60000}},
    credentials={"httpHeaderAuth": {"id": "OpenAiApiCred001", "name": "openai-api"}}, onError="continueErrorOutput")
w.code("Parse", r"""
const r = $json, plan = $('Check input').first().json.plan;
const data = Array.isArray(r.data) ? [...r.data].sort((a, b) => a.index - b.index) : [];
const ok = data.length === plan.count && data.every(d => Array.isArray(d.embedding) && d.embedding.length === %d);
if (!ok) return [{ json: { http_error: { retryable: true, code: 'invalid_output', message: 'the provider returned no or wrongly sized embeddings', provider: plan.provider, http_status: null } } }];
return [{ json: { embeddings: data.map(d => d.embedding), tokens: Number(r.usage && r.usage.total_tokens) || plan.tokens, model: r.model || plan.model } }];
""" % DIM)
w.if_("Parsed?", "={{ !$json.http_error }}")
w.code("HTTP error", r"""
const e = $json.error || {};
const text = String(e.message || e.description || JSON.stringify(e));
const status = Number(e.httpCode || e.status || (text.match(/\b(4\d\d|5\d\d)\b/) || [])[1]) || null;
const code = status === null ? 'provider_timeout' : status === 429 ? 'provider_rate_limited' : status === 401 || status === 403 ? 'auth_failed' : status >= 500 ? 'provider_unavailable' : 'provider_error';
const provider = $('Check input').first().json.plan.provider;
return [{ json: { http_error: { retryable: status === null || status === 429 || status >= 500, code, message: text.slice(0, 500), provider, http_status: status } } }];
""")
w.code("Settle input", r"""
const v = $json;
return [{ json: { operation: 'settle', entry_id: $('Reserve').first().json.entry_id, units: { embed_mtok: v.tokens / 1e6 }, vectors: v } }];
""")
w.call("Settle", BUDGET, onError="continueRegularOutput")
w.code("Result", r"""
const plan = $('Check input').first().json.plan, s = $json, v = $('Settle input').first().json.vectors;
return [{ json: { ok: true, result: { embeddings: v.embeddings, dimensions: %d, tokens: v.tokens }, provider: plan.provider, model: v.model || plan.model,
  usage: { embed_mtok: v.tokens / 1e6 }, cost: { estimated_usd: Number(s.estimated_usd || 0), actual_usd: Number(s.actual_usd || 0),
    is_estimated_actual: !!s.is_estimated_actual, cost_entry_ids: [$('Reserve').first().json.entry_id] }, error: null } }];
""" % DIM)
w.code("Release request", r"""
// A failure after the reservation: release it (nothing was delivered) and pass the error on.
let entry = null;
try { entry = $('Reserve').first().json.entry_id; } catch (e) { entry = null; }
const err = $json.http_error || $json.error || { retryable: true, code: 'cap_failed', message: 'the request failed', provider: null, http_status: null };
return [{ json: { operation: 'release', entry_id: entry, http_error: err } }];
""")
w.call("Release", BUDGET, onError="continueRegularOutput")
w.code("Released error", "return [{ json: { http_error: $('Release request').first().json.http_error } }];")
w.code("Return error", r"""
const j = $json;
const error = j.http_error || j.error || { retryable: true, code: 'cap_failed', message: 'the capability failed', provider: null, http_status: null };
let plan = null;
try { plan = $('Check input').first().json.plan; } catch (e) { plan = null; }
return [{ json: { ok: false, result: null, provider: plan ? plan.provider : null, model: plan ? plan.model : null, usage: {},
  cost: { estimated_usd: 0, actual_usd: 0, is_estimated_actual: false, cost_entry_ids: [] }, error } }];
""")
w.db_error()
w.link("Start", "Load config")
w.link("Load config", "Check input", "Normalize db error")
w.link("Normalize db error", "Return error")
w.link("Check input", "Input ok?")
w.link("Input ok?", "Reserve", "Return error")
w.link("Reserve", "Reserved?")
w.link("Reserved?", "Route", "Return error")
w.link("Route", "Mock vectors", "Call Voyage", "Call OpenAI")
w.link("Mock vectors", "Settle input")
w.link("Call Voyage", "Parse", "HTTP error")
w.link("Call OpenAI", "Parse", "HTTP error")
w.link("Parse", "Parsed?")
w.link("Parsed?", "Settle input", "Release request")
w.link("HTTP error", "Release request")
w.link("Settle input", "Settle")
w.link("Settle", "Result")
w.link("Release request", "Release")
w.link("Release", "Released error")
w.link("Released error", "Return error")
w.write("workflows/cap/cap-embed.json")
