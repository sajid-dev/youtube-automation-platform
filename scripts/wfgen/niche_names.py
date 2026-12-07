"""More channel names for a niche on the Operator's request (FR-209, 2026-12-06): main-niche-names.
Run: .venv/bin/python scripts/wfgen/niche_names.py"""
from wfgen import Wf

CAP_LLM = "CapLlm0000000001"

w = Wf("MainNicheNames01", "main-niche-names",
       "More channel names for one niche (FR-209). Started without waiting by ui-review-decision for the web action "
       "suggest_channel_names, after start_niche_channel_names() checked the niche (recommended, or approved without a "
       "channel) and logged niche_channel_names_started. Input {niche_id, run_key, dry_run?}. Asks cap-llm (route "
       "default, prompt niche/channel_names) for 5 names that avoid the niche's earlier suggestions and names used by "
       "other channels or niches; the cost goes to channel _global and stops at settings.niche_discovery_cap_usd. "
       "save_niche_channel_names() keeps the new free names (at most 10 suggestions per niche, newest first) and logs "
       "niche_channel_names_suggested; any failure is logged as niche_channel_names_failed. The web page shows either.")
w.start()
w.pg("Load", """
WITH i AS (SELECT $1::jsonb AS j),
n AS (SELECT t.* FROM niches t, i WHERE t.id = (i.j ->> 'niche_id')::bigint)
SELECT i.j AS input, n.id AS niche_id, n.name, n.status::text AS status, n.content_pillars, n.example_topics,
       n.channel_name_suggestions || coalesce(ARRAY[n.channel_name], '{}') AS existing,
       (SELECT coalesce(array_agg(x ORDER BY x), '{}') FROM (
          SELECT display_name AS x FROM channels WHERE status <> 'system'
          UNION SELECT o.channel_name FROM niches o WHERE o.channel_name IS NOT NULL AND o.id IS DISTINCT FROM n.id) t) AS taken,
       (SELECT id FROM channels WHERE slug = '_global') AS global_id,
       (setting('niche_discovery_cap_usd') #>> '{}')::numeric AS cap_usd
  FROM i LEFT JOIN n ON true;""")
w.code("Plan", r"""
const b = $json, j = b.input || {};
const stop = (code, message) => [{ json: { stop: { retryable: false, code, message } } }];
if (!b.niche_id) return stop('invalid_input', `no niche with ID ${j.niche_id}`);
if (!['recommended', 'approved'].includes(b.status)) return stop('not_pending', `the niche is ${b.status}`);
const list = (a) => (a && a.length ? a.map(x => `- ${x}`).join('\n') : '- none');
const pillars = (b.content_pillars || []).map(p => `- ${p.name}${p.description ? `: ${p.description}` : ''}`).join('\n') || '- none';
return [{ json: { niche_id: Number(b.niche_id), run_key: j.run_key || null,
  channel_id: Number(b.global_id), video_id: null, stage_run_id: null, route: 'default', dry_run: !!j.dry_run,
  prompt_name: 'niche/channel_names', limit_usd: Number(b.cap_usd), max_output_tokens: 4000,
  variables: { count: '5', niche: b.name, pillars, example_topics: list(b.example_topics), existing: list(b.existing), taken: list(b.taken) } } }];""")
w.if_("Plan ok?", "={{ $json.stop === undefined }}")
w.call("Suggest", CAP_LLM, onError="continueRegularOutput")
w.if_("Suggest ok?", "={{ $json.ok === true }}")
w.pg("Save", """
SELECT save_niche_channel_names((j ->> 'niche_id')::bigint, j -> 'names', j ->> 'run_key', (j ->> 'cost_usd')::numeric) AS r
  FROM (SELECT $1::jsonb AS j) i;""",
     replacement="={{ [ JSON.stringify({ niche_id: $('Plan').first().json.niche_id, run_key: $('Plan').first().json.run_key, "
                 "names: (($json.result || {}).json || {}).channel_names || [], cost_usd: Number(($json.cost || {}).actual_usd || 0) }) ] }}")
w.code("Result", r"""
const r = $json.r || {};
return [{ json: { ok: true, niche_id: $('Plan').first().json.niche_id, added: r.added || [], suggestions: r.suggestions || [], error: null } }];""")
w.db_error()
w.code("Failure", r"""
// Every failure after the start event is logged as niche_channel_names_failed; the niche page shows it.
const j = $json, e = j.stop || j.error || { retryable: true, code: 'names_failed', message: 'the channel name request failed' };
let input = {};
try { input = $('Start').first().json || {}; } catch (x) { input = {}; }
return [{ json: { niche_id: Number(input.niche_id) || null, run_key: input.run_key || null,
  error: { retryable: !!e.retryable, code: e.code, message: String(e.message || '').slice(0, 500), provider: e.provider || null, http_status: e.http_status ?? null } } }];""")
w.pg("Log failed", """
SELECT log_event('error', 'niche_channel_names_failed', NULL, NULL, NULL,
                 format('Channel names for niche %s failed: %s', j ->> 'niche_id', j #>> '{error,message}'),
                 jsonb_build_object('run_key', j ->> 'run_key', 'niche_id', (j ->> 'niche_id')::bigint, 'error', j -> 'error')) AS event_id
  FROM (SELECT $1::jsonb AS j) i;""")
w.code("Failed result", r"""
const f = $('Failure').first().json;
return [{ json: { ok: false, niche_id: f.niche_id, added: [], suggestions: [], error: f.error } }];""")

w.link("Start", "Load")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Plan ok?")
w.link("Plan ok?", "Suggest", "Failure")
w.link("Suggest", "Suggest ok?")
w.link("Suggest ok?", "Save", "Failure")
w.link("Save", "Result", "Normalize db error")
w.link("Normalize db error", "Failure")
w.link("Failure", "Log failed")
w.link("Log failed", "Failed result", "Failed result")
w.write("workflows/main/main-niche-names.json")
