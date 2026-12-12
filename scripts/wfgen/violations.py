"""Spec 029: violation reports (specs/029-violation-reports/contracts/violations.md): ui-violations, the web
application's webhook, and main-violation-analysis, which it starts without waiting.
Run: .venv/bin/python scripts/wfgen/violations.py"""
import uuid

from stage_common import FORMAT_JS, LLM, RENDERER
from wfgen import Wf, actor_from

WEBRES, EMBED, LOCAL = "CapWebResearch01", "CapEmbed00000001", "IntLocalAsset001"
ANALYSIS = "MainViolation001"

# ================================================================================================ the analysis
w = Wf(ANALYSIS, "main-violation-analysis",
       "Analysis of one reported violation (spec 029, FR-2902-FR-2911). Started without waiting by ui-violations. Input "
       "{report_id}. Output {ok, report_id, error}. Makes sure the video, metadata.json and thumbnails are the stored "
       "files (int-local-asset), cuts contact sheets, searches YouTube's help pages for the policies (cap-web-research), "
       "finds similar earlier reports of the channel (cap-embed, violation_similar; skipped without a provider) and lets "
       "cap-llm (route violation, prompt violation/analyze) judge the material, all within settings.violation_cap_usd. "
       "violation_record() stores the report and its proposed lessons; any failure ends in violation_fail().")
w.start()
w.pg("Load", """
WITH i AS (SELECT $1::jsonb AS j)
SELECT r.id AS report_id, r.status, r.violation_type, r.notice, coalesce(r.comment, '') AS comment, r.video_id, r.channel_id,
       v.format::text AS format, c.language, video_work_dir(v.id) AS work_dir, setting('duration_range_s') AS duration_range,
       (setting('violation_cap_usd') #>> '{}')::numeric AS cap_usd,
       (SELECT coalesce(jsonb_agg(jsonb_build_object('relative_path', a.relative_path, 'sha256', a.sha256, 'asset_type', a.asset_type) ORDER BY a.relative_path), '[]')
          FROM assets a WHERE a.video_id = v.id AND a.stored_at IS NOT NULL AND a.asset_type IN ('final_video', 'metadata', 'thumbnail')) AS files,
       (SELECT s.outputs ->> 'spoken_text' FROM stage_runs s WHERE s.video_id = v.id AND s.stage = 'script_write' AND s.status = 'succeeded'
           AND NOT s.outputs ? 'send_back_to' ORDER BY s.attempt DESC LIMIT 1) AS spoken_text,
       (SELECT string_agg(s.onscreen_text, E'\\n' ORDER BY s.scene_no) FROM scenes s WHERE s.video_id = v.id) AS screen_text,
       (SELECT string_agg(format('- %s, round %s: %s', k.verdict, k.round, k.findings), E'\\n' ORDER BY k.id) FROM compliance_checks k
         WHERE k.video_id = v.id) AS checks
  FROM i JOIN violation_reports r ON r.id = (i.j ->> 'report_id')::bigint
  JOIN videos v ON v.id = r.video_id JOIN channels c ON c.id = r.channel_id;""", alwaysOutputData=True)
w.code("Plan", r"""
const r = $json;
const stop = (code, message) => [{ json: { stop: { retryable: false, code, message } } }];
if (!r.report_id || r.status !== 'analyzing') return stop('invalid_input', 'there is no report waiting to be analyzed');
const types = new Set((r.files || []).map(f => f.asset_type));
if (!['final_video', 'metadata', 'thumbnail'].every(t => types.has(t))) return stop('missing_input', 'the video, its metadata or its thumbnail is not stored');
return r.files.map(f => ({ json: { channel_id: r.channel_id, video_id: r.video_id, relative_path: f.relative_path, sha256: f.sha256 } }));
""")
w.if_("Planned?", "={{ !$json.stop }}")
w.call("Ensure files", LOCAL, mode="each", onError="continueRegularOutput")
w.code("Files ok", r"""
const outs = $input.all().map(i => i.json);
const bad = outs.find(o => o.ok !== true);
if (bad) return [{ json: { error: bad.error || { retryable: true, code: 'file_check_failed', message: 'a file could not be fetched' } } }];
return [{ json: { paths: Object.fromEntries(outs.map(o => [o.relative_path, o.local_path])) } }];
""")
w.if_("Files ok?", "={{ !$json.error }}")
w.read_file("Read metadata", "={{ $json.paths['metadata.json'] }}", onError="continueErrorOutput")
w.from_json("Metadata", onError="continueErrorOutput")
w.code("Sheets input", r"""
const load = $('Load').first().json, paths = $('Files ok').first().json.paths;
return [{ json: { operation: 'contact_sheets', video_path: paths['final_video.mp4'], output_dir: `${load.work_dir}/compliance`, max_frames: 160 } }];
""")
w.call("Sheets", RENDERER, onError="continueRegularOutput")
w.if_("Sheeted?", "={{ $json.ok === true }}")
w.code("Research input", r"""
const r = $('Load').first().json, meta = $('Metadata').first().json.data || $('Metadata').first().json;
return [{ json: { channel_id: r.channel_id, video_id: r.video_id, route: 'violation', step: 'violation', run_key: `violation:${r.report_id}`, dry_run: false,
  prompt_name: 'violation/policies', variables: { violation_type: r.violation_type, title: meta.title || '', notice: r.notice }, max_searches: 3,
  allowed_domains: ['support.google.com/youtube', 'youtube.com/howyoutubeworks'], limit_usd: Number(r.cap_usd) } }];
""")
w.call("Research", WEBRES, onError="continueRegularOutput")
w.if_("Researched?", "={{ $json.ok === true }}")
w.code("Embed input", r"""
const r = $('Load').first().json;
return [{ json: { channel_id: r.channel_id, video_id: r.video_id, step: 'violation', run_key: `violation:${r.report_id}`, dry_run: false,
  input_type: 'document', texts: [`${r.violation_type}: ${r.notice}`] } }];
""")
w.call("Embed", EMBED, onError="continueRegularOutput")
# A failed or missing embedding provider only means no similar list: violation_similar gets null.
w.pg("Similar", "SELECT violation_similar($1::bigint, $2::jsonb, $3) AS similar;",
     replacement="={{ [ String($('Load').first().json.report_id), JSON.stringify($json.ok === true ? $json.result.embeddings[0] : null), "
                 "$json.ok === true ? $json.model : '' ] }}")
w.code("Judge input", FORMAT_JS + r"""
const r = $('Load').first().json, sheets = $('Sheets').first().json.result.sheets, paths = $('Files ok').first().json.paths;
const meta = $('Metadata').first().json.data || $('Metadata').first().json;
const research = $('Research').first().json, embed = $('Embed').first().json;
const spent = Number(research.cost?.actual_usd || 0) + Number(embed.cost?.actual_usd || 0);
const thumbs = r.files.filter(f => f.asset_type === 'thumbnail').map(f => paths[f.relative_path]);
const similar = $json.similar || [];
return [{ json: { channel_id: r.channel_id, video_id: r.video_id, route: 'violation', step: 'violation', run_key: `violation:${r.report_id}`, dry_run: false,
  prompt_name: 'violation/analyze', images: [...sheets, ...thumbs], limit_usd: Math.max(Number(r.cap_usd) - spent, 0),
  variables: { violation_type: r.violation_type, format_label: fmtLabel(r.format, r.duration_range[r.format]), language: r.language,
    sheet_count: sheets.length, thumbnail_count: thumbs.length, notice: r.notice, comment: r.comment || 'none', title: meta.title || '',
    description: meta.description || '', tags: (meta.tags || []).join(', '), script: r.spoken_text || 'none', screen_text: r.screen_text || 'none',
    checks: r.checks || 'none', policy_notes: research.result.notes || '(none)',
    sources: research.result.sources.map(s => `- ${s.id}: ${s.title}`).join('\n') || '(none)',
    similar: similar.map(s => `- ${s.issue}`).join('\n') || 'none' } } }];
""")
w.call("Judge", LLM, onError="continueRegularOutput")
w.if_("Judged?", "={{ $json.ok === true }}")
w.code("Build report", r"""
const judged = ($json.result || {}).json, embed = $('Embed').first().json;
if (!judged || !judged.issue || !Array.isArray(judged.reasons)) return [{ json: { error: { retryable: true, code: 'invalid_output', message: 'the analysis returned no report' } } }];
// A policy is shown only with links the search itself returned: the model cannot invent one.
const byId = Object.fromEntries($('Research').first().json.result.sources.filter(s => /^https:\/\//i.test(s.url)).map(s => [s.id, { url: s.url, title: s.title || s.url }]));
const policies = (judged.policies || []).map(p => ({ name: p.name, why: p.why, links: (p.source_ids || []).map(id => byId[id]).filter(Boolean) })).filter(p => p.links.length);
return [{ json: { report_id: $('Load').first().json.report_id,
  report: { issue: judged.issue, reasons: judged.reasons, policies, corrections: judged.corrections || [], similar: $('Similar').first().json.similar || [] },
  lessons: judged.lessons || [], embedding: embed.ok === true ? embed.result.embeddings[0] : null, embedding_model: embed.ok === true ? embed.model : null,
  prompt_version: $json.prompt_version, model: $json.model } }];
""")
w.if_("Built?", "={{ !$json.error }}")
w.pg("Record", "SELECT violation_record($1::jsonb) AS result;")
w.code("Result", "return [{ json: { ok: true, report_id: $json.result.report_id, error: null } }];")
w.code("Failure", r"""
const raw = $json.stop || $json.error || { retryable: true, code: 'analysis_failed', message: 'a step returned no result' };
const e = typeof raw === 'string' ? { retryable: true, code: 'analysis_failed', message: raw } : raw;
return [{ json: { report_id: $('Start').first().json.report_id, error: { retryable: !!e.retryable, code: e.code || 'analysis_failed', message: String(e.message || '').slice(0, 500) } } }];
""")
w.pg("Fail", "SELECT violation_fail($1::bigint, $2::jsonb);", replacement="={{ [ String($json.report_id), JSON.stringify($json.error) ] }}", errors=False)
w.code("Failed result", "const f = $('Failure').first().json;\nreturn [{ json: { ok: false, report_id: f.report_id, error: f.error } }];")
w.db_error()

w.link("Start", "Load")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Ensure files", "Failure")
w.link("Ensure files", "Files ok")
w.link("Files ok", "Files ok?")
w.link("Files ok?", "Read metadata", "Failure")
w.link("Read metadata", "Metadata", "Failure")
w.link("Metadata", "Sheets input", "Failure")
w.link("Sheets input", "Sheets")
w.link("Sheets", "Sheeted?")
w.link("Sheeted?", "Research input", "Failure")
w.link("Research input", "Research")
w.link("Research", "Researched?")
w.link("Researched?", "Embed input", "Failure")
w.link("Embed input", "Embed")
w.link("Embed", "Similar")
w.link("Similar", "Judge input", "Normalize db error")
w.link("Judge input", "Judge")
w.link("Judge", "Judged?")
w.link("Judged?", "Build report", "Failure")
w.link("Build report", "Built?")
w.link("Built?", "Record", "Failure")
w.link("Record", "Result", "Normalize db error")
w.link("Normalize db error", "Failure")
w.link("Failure", "Fail")
w.link("Fail", "Failed result")
w.write("workflows/main/main-violation-analysis.json")

# ================================================================================================ the webhook
u = Wf("UiViolations0001", "ui-violations",
       "Violation reports from the web application (spec 029; contracts/violations.md). Webhook POST /webhook/ui/violations "
       "with Header Auth credential web-api-auth; JSON {action: report, video_id, violation_type, notice, comment?}, "
       "{action: retry, report_id} or {action: decide_lesson, lesson_id, decision, text?, scope?}. The database functions "
       "make the change in one transaction and stamp the signed-in web account (X-Ytauto-Actor). report and retry start "
       "main-violation-analysis without waiting (202 {ok, report_id}); decide_lesson answers 200 {ok}.")
u.add("Violations", "n8n-nodes-base.webhook", 2,
      {"authentication": "headerAuth", "httpMethod": "POST", "options": {}, "path": "ui/violations", "responseMode": "responseNode"},
      credentials={"httpHeaderAuth": {"id": "WebApiAuthCred01", "name": "web-api-auth"}},
      webhookId=str(uuid.uuid5(u.ns, "webhook/ui/violations")))
u.code("Check body", r"""
const b = $json.body;
const answer = (message) => [{ json: { route: 'answer', http_status: 400, body: { ok: false, retryable: false, code: 'invalid_input', message } } }];
if (b === null || typeof b !== 'object' || Array.isArray(b)) return answer('The body must be a JSON object.');
const ALLOWED = { report: ['action', 'video_id', 'violation_type', 'notice', 'comment'], retry: ['action', 'report_id'],
  decide_lesson: ['action', 'lesson_id', 'decision', 'text', 'scope'] };
const allowed = ALLOWED[b.action];
if (!allowed) return answer('Unknown action.');
const extra = Object.keys(b).filter(k => !allowed.includes(k));
if (extra.length) return answer(`Unexpected field: ${extra[0]}.`);
const id = b.action === 'report' ? b.video_id : b.action === 'retry' ? b.report_id : b.lesson_id;
if (!Number.isSafeInteger(id) || id < 1) return answer('The ID must be a positive integer.');
for (const k of ['violation_type', 'notice', 'comment', 'decision', 'text', 'scope'])
  if (b[k] !== undefined && b[k] !== null && (typeof b[k] !== 'string' || b[k].length > 5000)) return answer(`${k} must be text of at most 5000 characters.`);
return [{ json: { route: 'apply', request: b } }];
""")
u.if_("Valid?", "={{ $json.route === 'apply' }}")
u.pg("Apply", """
WITH i AS (SELECT $1::jsonb AS j)
SELECT i.j ->> 'action' AS action, CASE i.j ->> 'action'
         WHEN 'report' THEN violation_report_create(i.j)
         WHEN 'retry' THEN violation_report_retry((i.j ->> 'report_id')::bigint)
         ELSE violation_lesson_decide(i.j) END AS result
  FROM i;""", replacement="={{ [ JSON.stringify($json.request) ] }}", actor=actor_from("Violations"))
u.code("Answer", r"""
const { action, result: r } = $input.first().json;
if (r.refuse) return [{ json: { http_status: r.refuse[0], body: { ok: false, retryable: false, code: r.refuse[1], message: r.refuse[2] } } }];
if (action === 'decide_lesson') return [{ json: { http_status: 200, body: { ok: true, message: 'Saved.' } } }];
return [{ json: { http_status: 202, start: r.report_id, body: { ok: true, report_id: r.report_id, message: 'The analysis has started.' } } }];
""")
u.code("Error answer", r"""
return [{ json: { http_status: 503, body: { ok: false, retryable: true, code: 'database_unavailable',
  message: 'The database did not complete the change. Nothing was saved; try again.' } } }];
""")
u.add("Respond", "n8n-nodes-base.respondToWebhook", 1.1,
      {"options": {"responseCode": "={{ $json.http_status }}"}, "respondWith": "json", "responseBody": "={{ $json.body }}"})
u.code("To analyze", "return $json.start ? [{ json: { report_id: $json.start } }] : [];")
u.call("Analyze", ANALYSIS, wait=False, onError="continueRegularOutput")
u.link("Violations", "Check body")
u.link("Check body", "Valid?")
u.link("Valid?", "Apply", "Respond")
u.link("Apply", "Answer", "Error answer")
u.link("Answer", ["Respond", "To analyze"])
u.link("Error answer", "Respond")
u.link("To analyze", "Analyze")
u.write("workflows/ui/ui-violations.json")
