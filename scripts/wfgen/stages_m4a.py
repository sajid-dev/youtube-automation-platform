"""Milestone 4 stages: script_write, script_check, storyboard (T067-T069). Run: .venv/bin/python scripts/wfgen/stages_m4a.py"""
from stage_common import Wf, LLM, FORMAT_JS, head, tail, last_out, load_sql, store_files

# script.md (contracts/artifacts.md): front matter, the title, the hook, sections; facts end with [sN].
MD_JS = r"""
const mark = (ids) => (ids || []).map(id => `[${id}]`).join('');
const mdLine = (l) => `${l.text}${l.source_ids && l.source_ids.length ? ' ' + mark(l.source_ids) : ''}`;
const renderMd = (s, meta, title) => {
  const out = ['---', ...Object.entries(meta).map(([k, v]) => `${k}: ${v}`), '---', '', `# ${title}`, '', mdLine(s.hook), ''];
  for (const sec of s.sections) { out.push(`## ${sec.heading}`, ''); for (const l of sec.lines) out.push(mdLine(l), ''); }
  return out.join('\n').replace(/\n+$/, '\n');
};
const spokenText = (s) => [s.hook.text, ...s.sections.flatMap(x => x.lines.map(l => l.text))].join(' ').replace(/\s+/g, ' ').trim();
const countWords = (t) => t.split(/\s+/).filter(Boolean).length;
"""

HOOK_RULE = ("j.format === 'short' ? 'It must make the viewer want to keep watching within the first 3 seconds.' "
             ": 'It must state the question and why it matters within the first 15 seconds.'")
FACT_JS = "const fact = (f) => typeof f === 'string' ? f : (f && (f.text || f.fact)) || JSON.stringify(f);"

# ================================================================================================ script_write
DESC = ("Stage script_write (FR-501, FR-502, FR-505; T067). Stage contract in/out. Writes the narration with cap-llm "
        "(route script_write, prompt script/write) from the topic, the research stage's notes, key facts and sources, a "
        "word range of 2.5 words per second of settings.duration_range_s for the format, and the feedback a later stage "
        "sent back (script_check issues and unsupported claims, voiceover word_target). The JSON result is validated "
        "(hook, sections with lines, source IDs), rendered to script.md (front matter video_id, format, word_count, "
        "prompt_version, check_status pending; facts end with [sN] markers), written to the work folder and stored in "
        "Drive (asset script). Outputs: script JSON, spoken text, word_count, word range, prompt_version. Mock: the "
        "fixture variant follows the format (script/write--short, --long).")
w = Wf("StageScriptWrite", "stage-script-write", DESC)
head(w, "script_write")
w.pg("Load", load_sql(f"""t.title, t.summary, c.display_name, c.language, video_work_dir(v.id) AS work_dir,
       setting('duration_range_s') AS duration_range, {last_out('research')} AS research,
       violation_lessons_text(c.id) AS lessons"""), alwaysOutputData=True)
w.code("Plan", FORMAT_JS + FACT_JS + r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if (!r.title || !r.work_dir) return fail('topic_missing', 'the video has no selected topic');
if (!r.research || !Array.isArray(r.research.sources) || !r.research.sources.length) return fail('research_missing', 'the video has no research results; research must run first');
const j = r.input, range = r.duration_range[j.format], rs = r.research;
const wmin = Math.ceil(range[0] * 2.5), wmax = Math.floor(range[1] * 2.5);
const notes = [rs.notes || '', ...(rs.key_facts || []).map(f => `- ${fact(f)}`), ...(rs.caveats || []).map(f => `- caveat: ${fact(f)}`)].filter(Boolean).join('\n');
const fb = j.feedback && typeof j.feedback === 'object' ? j.feedback : null;
const items = fb ? [...(fb.issues || []).map(i => `- ${i.kind || 'issue'}: ${i.detail || ''}`),
  ...(fb.unsupported_claims || []).map(c => `- unsupported claim: "${c.text}"${c.note ? ` (${c.note})` : ''}`),
  ...(fb.word_target ? [`- length: ${fb.reason || 'the voiceover was out of range'}; write about ${fb.word_target} words`] : [])] : [];
const target = fb && fb.word_target ? fb.word_target : Math.round((wmin + wmax) / 2);
return [{ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, route: 'script_write', dry_run: j.dry_run,
  prompt_name: 'script/write', mock_fallback_variant: j.format, word_min: wmin, word_max: wmax,
  variables: { channel_name: r.display_name, language: r.language, format_label: fmtLabel(j.format, range), title: r.title, summary: r.summary || '',
    research_notes: notes || '(none)', sources: rs.sources.map(s => `- ${s.id}: ${s.title} (${s.domain})`).join('\n'),
    word_min: wmin, word_max: wmax, length_note: `Aim for about ${target} words.`,
    hook_rule: %s, feedback: items.length ? items.join('\n') : 'none', lessons: r.lessons } } }];
""" % HOOK_RULE)
w.if_("Planned?", "={{ !$json.out }}")
w.call("Write", LLM, onError="continueRegularOutput")
w.if_("Write ok?", "={{ $json.ok === true }}")
w.code("Render", MD_JS + r"""
const r = $json, s = (r.result || {}).json, v = $('Validate input').first().json, load = $('Load').first().json;
const okLine = (l) => l && typeof l.text === 'string' && l.text.trim() && Array.isArray(l.source_ids);
if (!s || !okLine(s.hook) || !Array.isArray(s.sections) || !s.sections.length || !s.sections.every(x => typeof x.heading === 'string' && Array.isArray(x.lines) && x.lines.length && x.lines.every(okLine)))
  return [{ json: { out: { outcome: 'failed', error: { retryable: true, code: 'invalid_output', message: 'the script is missing its hook, sections or lines', provider: r.provider, http_status: null } } } }];
const text = spokenText(s), words = countWords(text);
const md = renderMd(s, { video_id: v.video_id, format: v.format, word_count: words, prompt_version: r.prompt_version, check_status: 'pending' }, load.title);
return [{ json: { path: `${load.work_dir}/script.md`, text: md, asset_type: 'script', relative_path: 'script.md', prompt_version: r.prompt_version,
  provider: r.provider, model: r.model, script: s, spoken: text, word_count: words } }];
""")
w.if_("Rendered?", "={{ !$json.out }}")
w.code("Succeeded", r"""
const x = $('Render').first().json, p = $('Plan').first().json, r = $('Write').first().json;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $json.assets,
  outputs: { script: x.script, spoken_text: x.spoken, word_count: x.word_count, word_min: p.word_min, word_max: p.word_max,
    prompt_version: x.prompt_version, cost_usd: r.cost ? r.cost.actual_usd : 0, rewrite: !!$('Validate input').first().json.feedback } } } }];
""")
store_files(w, "", "Render", "Succeeded")
tail(w, step=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Write", "Output")
w.link("Write", "Write ok?")
w.link("Write ok?", "Render", "Cap failed")
w.link("Render", "Rendered?")
w.link("Rendered?", "Write files", "Output")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-script-write.json")

# ================================================================================================ script_check
DESC = ("Stage script_check (FR-503, FR-504, BR-105; T068). Stage contract in/out. Checks the latest script "
        "(script_write outputs) deterministically (word count within the format's range, every [sN] marker names a "
        "research source) and with cap-llm (route script_check, prompt script/check: claims against the research notes, "
        "hook, structure, clarity, length, advice). Passes only when both pass and every claim is supported. The verdict "
        "is written into script.md (check_status passed|failed) and the file stored again (asset script, version + 1). "
        "Failed: while the script has been written fewer than 1 + settings.script_rewrite_limit times -> send_back to "
        "script_write with feedback {issues, unsupported_claims}; otherwise failed script_check_failed (not retryable) "
        "with the reasons. Mock: script/check (pass); settings.mock_llm['script/check'] = 'fail' for the failing fixture.")
w = Wf("StageScriptCheck", "stage-script-check", DESC)
head(w, "script_check")
w.pg("Load", load_sql(f"""t.title, c.language, video_work_dir(v.id) AS work_dir, setting('duration_range_s') AS duration_range,
       (setting('script_rewrite_limit') #>> '{{}}')::int AS rewrite_limit, {last_out('research')} AS research,
       {last_out('script_write')} AS script,
       (SELECT count(*) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = 'script_write' AND s.status = 'succeeded'\n          AND s.created_at > coalesce(v.story_changes_at, '-infinity'))::int AS writes"""),
     alwaysOutputData=True)
w.code("Plan", FORMAT_JS + MD_JS + FACT_JS + r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if (!r.script || !r.script.script) return fail('script_missing', 'the video has no script; script_write must run first');
if (!r.research || !Array.isArray(r.research.sources)) return fail('research_missing', 'the video has no research results');
const j = r.input, s = r.script.script, range = r.duration_range[j.format], rs = r.research;
const wmin = Math.ceil(range[0] * 2.5), wmax = Math.floor(range[1] * 2.5);
const words = countWords(spokenText(s)), known = new Set(rs.sources.map(x => x.id));
const lines = [s.hook, ...s.sections.flatMap(x => x.lines)];
const unknown = [...new Set(lines.flatMap(l => l.source_ids || []).filter(id => !known.has(id)))];
const issues = [];
if (words < wmin || words > wmax) issues.push({ kind: 'length', detail: `the script has ${words} words; the format needs ${wmin}-${wmax}` });
if (unknown.length) issues.push({ kind: 'unsupported_claim', detail: `source IDs not in the research: ${unknown.join(', ')}` });
return [{ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, route: 'script_check', dry_run: j.dry_run,
  prompt_name: 'script/check', det_issues: issues, words,
  variables: { format_label: fmtLabel(j.format, range), language: r.language, script: lines.map(mdLine).join('\n'), word_count: words, word_min: wmin, word_max: wmax,
    research_notes: [rs.notes || '', ...(rs.key_facts || []).map(f => `- ${fact(f)}`)].filter(Boolean).join('\n') || '(none)',
    sources: rs.sources.map(x => `- ${x.id}: ${x.title} (${x.domain})`).join('\n'), hook_rule: %s } } }];
""" % HOOK_RULE)
w.if_("Planned?", "={{ !$json.out }}")
w.call("Check", LLM, onError="continueRegularOutput")
w.if_("Check ok?", "={{ $json.ok === true }}")
w.code("Verdict", MD_JS + r"""
const r = $json, c = (r.result || {}).json || {}, p = $('Plan').first().json, load = $('Load').first().json, v = $('Validate input').first().json;
const unsupported = (c.claims || []).filter(x => x.supported === false).map(x => ({ text: x.text, source_ids: x.source_ids || [], note: x.note || '' }));
const issues = [...p.det_issues, ...(c.issues || []).filter(i => i && i.kind).map(i => ({ kind: i.kind, detail: String(i.detail || '') }))];
const passed = c.passed === true && !p.det_issues.length && !unsupported.length;
const s = load.script.script;
const md = renderMd(s, { video_id: v.video_id, format: v.format, word_count: p.words, prompt_version: load.script.prompt_version, check_status: passed ? 'passed' : 'failed' }, load.title);
return [{ json: { path: `${load.work_dir}/script.md`, text: md, asset_type: 'script', relative_path: 'script.md', prompt_version: load.script.prompt_version,
  passed, issues, unsupported, scores: c.scores || null, check_prompt_version: r.prompt_version } }];
""")
w.code("Decide", r"""
const x = $('Verdict').first().json, load = $('Load').first().json, assets = $json.assets;
const outputs = { passed: x.passed, scores: x.scores, issues: x.issues, unsupported_claims: x.unsupported, writes: load.writes,
  rewrite_limit: load.rewrite_limit, prompt_version: x.check_prompt_version };
if (x.passed) return [{ json: { out: { outcome: 'succeeded', error: null, assets, outputs } } }];
if (load.writes < 1 + load.rewrite_limit) return [{ json: { out: { outcome: 'send_back', send_back_to: 'script_write', assets, outputs,
  feedback: { issues: x.issues, unsupported_claims: x.unsupported } } } }];
const reasons = [...x.issues.map(i => `${i.kind}: ${i.detail}`), ...x.unsupported.map(u => `unsupported claim: ${u.text}`)];
return [{ json: { out: { outcome: 'failed', assets, outputs, error: { retryable: false, code: 'script_check_failed',
  message: `the script failed its check after ${load.writes} version(s): ${reasons.join('; ')}`.slice(0, 500), provider: null, http_status: null } } } }];
""")
store_files(w, "", "Verdict", "Decide")
tail(w, step=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Check", "Output")
w.link("Check", "Check ok?")
w.link("Check ok?", "Verdict", "Cap failed")
w.link("Decide", "Output")
w.write("workflows/stage/stage-script-check.json")

# ================================================================================================ storyboard
DESC = ("Stage storyboard (FR-601, FR-602, FR-605; T069). Stage contract in/out. Plans the scenes with cap-llm (route "
        "storyboard, prompt storyboard/plan) from the checked script's spoken text, the format's orientation, scene range "
        "(short 4-8, long 12-30) and settings.clip_limit, and the channel's branding.style_notes. Rejects a storyboard "
        "whose narration, joined, differs from the script (storyboard_mismatch, retryable); clip scenes beyond the clip "
        "limit become image scenes. planned_duration_ms = 400 ms per word. Saves the scenes with storyboard_save() (an "
        "unchanged scene keeps its row, so its stored image stays valid) and writes storyboard.json (contracts/"
        "artifacts.md), stored in Drive (asset storyboard). Mock: fixture variant follows the format.")
w = Wf("StageStoryboard1", "stage-storyboard", DESC)
head(w, "storyboard")
w.pg("Load", load_sql(f"""c.display_name, coalesce(c.branding ->> 'style_notes', '') AS style_notes, video_work_dir(v.id) AS work_dir,
       setting('duration_range_s') AS duration_range, setting('clip_limit') AS clip_limit, {last_out('script_write')} AS script,
       violation_lessons_text(c.id) AS lessons"""),
     alwaysOutputData=True)
w.code("Plan", FORMAT_JS + r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if (!r.script || !r.script.spoken_text) return fail('script_missing', 'the video has no checked script');
const j = r.input;
return [{ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, route: 'storyboard', dry_run: j.dry_run,
  prompt_name: 'storyboard/plan', mock_fallback_variant: j.format, clip_limit: r.clip_limit[j.format],
  variables: { format_label: fmtLabel(j.format, r.duration_range[j.format]), orientation: j.format === 'short' ? 'vertical 9:16' : 'horizontal 16:9',
    channel_name: r.display_name, script_text: r.script.spoken_text, scene_range: j.format === 'short' ? '4-8' : '12-30',
    clip_limit: r.clip_limit[j.format], style_notes: r.style_notes || 'none', lessons: r.lessons } } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Plan scenes", LLM, onError="continueRegularOutput")
w.if_("Plan ok?", "={{ $json.ok === true }}")
w.code("Build", r"""
const r = $json, b = (r.result || {}).json || {}, p = $('Plan').first().json, load = $('Load').first().json, v = $('Validate input').first().json;
const norm = (t) => String(t || '').replace(/\s+/g, ' ').trim();
const bad = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: true, code, message, provider: r.provider, http_status: null } } } }];
if (!Array.isArray(b.scenes) || !b.scenes.length) return bad('invalid_output', 'the storyboard has no scenes');
if (norm(b.scenes.map(s => s.narration).join(' ')) !== norm(load.script.spoken_text)) return bad('storyboard_mismatch', 'the scenes\' narration does not match the checked script word for word');
let clips = 0;
const demoted = [];
const MOTIONS = ['zoom_in', 'zoom_out', 'pan_left', 'pan_right', 'none'];
const scenes = b.scenes.map((s, k) => {
  let vt = s.visual_type === 'clip' ? 'clip' : 'image';
  if (vt === 'clip' && ++clips > p.clip_limit) { vt = 'image'; demoted.push(k + 1); }
  const n = norm(s.narration);
  return { scene_no: k + 1, narration: n, planned_duration_ms: Math.max(n.split(' ').length * 400, 1000), visual_type: vt,
    visual_prompt: String(s.visual_prompt || '').trim() || n, motion: MOTIONS.includes(s.motion) ? s.motion : 'none',
    onscreen_text: s.onscreen_text || null, shot: { framing: s.framing || 'medium', transition: s.transition === 'fade' ? 'fade' : 'cut' } };
});
const style = { palette: (b.style && b.style.palette) || [], look: (b.style && b.style.look) || '' };
return [{ json: { video_id: v.video_id, scenes, style, demoted, prompt_version: r.prompt_version,
  file: { path: `${load.work_dir}/storyboard.json`, asset_type: 'storyboard', relative_path: 'storyboard.json', prompt_version: r.prompt_version,
    json: { schema_version: 1, video_id: v.video_id, format: v.format, style, scenes } } } }];
""")
w.if_("Built?", "={{ !$json.out }}")
w.pg("Save scenes", "SELECT storyboard_save(($1::jsonb ->> 'video_id')::bigint, $1::jsonb -> 'scenes') AS saved;",
     replacement="={{ [ JSON.stringify({ video_id: $json.video_id, scenes: $json.scenes }) ] }}")
w.code("File", "return [{ json: $('Build').first().json.file }];")
w.code("Succeeded", r"""
const b = $('Build').first().json, saved = $('Save scenes').first().json.saved;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $json.assets,
  outputs: { scene_count: saved.scene_count, changed_scenes: saved.changed, clip_scenes: b.scenes.filter(s => s.visual_type === 'clip').map(s => s.scene_no),
    demoted_clips: b.demoted, style: b.style, planned_duration_ms: b.scenes.reduce((a, s) => a + s.planned_duration_ms, 0), prompt_version: b.prompt_version } } } }];
""")
store_files(w, "", "File", "Succeeded")
tail(w, step=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Plan scenes", "Output")
w.link("Plan scenes", "Plan ok?")
w.link("Plan ok?", "Build", "Cap failed")
w.link("Build", "Built?")
w.link("Built?", "Save scenes", "Output")
w.link("Save scenes", "File", "Normalize db error")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-storyboard.json")
