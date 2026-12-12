"""Spec 028: the compliance check before package (specs/028-content-compliance/contracts/compliance.md).
Run: .venv/bin/python scripts/wfgen/compliance.py"""
from stage_common import Wf, LLM, RENDERER, CAP_FAIL, FORMAT_JS, head, tail, last_out, load_sql

LOCAL = "IntLocalAsset001"

DESC = ("Stage compliance (FR-2801-FR-2815; spec 028). Stage contract in/out. Makes sure the final video, metadata.json "
        "and thumbnails are the stored files (int-local-asset), cuts the video into contact sheets (POST /contact-sheets), "
        "checks every link in title, description, tags and spoken script against settings.compliance_blocked_domains (an "
        "IP-address host is blocked too), and lets cap-llm (route compliance, prompt compliance/youtube) judge the sheets, "
        "thumbnails and text within settings.compliance_cap_usd per video. compliance_record() stores the result and gives "
        "the outcome: succeeded, send_back to the earliest stage that can fix a finding, or failed compliance_failed. "
        "Outputs: verdict, findings, round.")
w = Wf("StageCompliance1", "stage-compliance", DESC)
head(w, "compliance")
w.pg("Load", load_sql(f"""video_work_dir(v.id) AS work_dir, c.language, setting('duration_range_s') AS duration_range,
       (SELECT coalesce(jsonb_agg(jsonb_build_object('relative_path', a.relative_path, 'sha256', a.sha256, 'asset_type', a.asset_type) ORDER BY a.relative_path), '[]')
          FROM assets a WHERE a.video_id = v.id AND a.stored_at IS NOT NULL AND a.asset_type IN ('final_video', 'metadata', 'thumbnail')) AS files,
       (SELECT h.video_sha256 FROM video_review_hashes(v.id) h) AS video_sha256, (SELECT h.metadata_sha256 FROM video_review_hashes(v.id) h) AS metadata_sha256,
       to_jsonb(compliance_thumbnails(v.id)) AS thumbnail_sha256s, {last_out('script_write')} ->> 'spoken_text' AS spoken_text,
       {last_out('voiceover')} AS voiceover, violation_lessons_text(c.id) AS lessons,
       (SELECT string_agg(s.onscreen_text, E'\\n' ORDER BY s.scene_no) FROM scenes s WHERE s.video_id = v.id) AS screen_text,
       setting('compliance_blocked_domains') AS blocked, (setting('compliance_cap_usd') #>> '{{}}')::numeric AS cap_usd,
       (SELECT coalesce(sum(coalesce(e.actual_usd, e.estimated_usd)), 0) FROM cost_entries e
         WHERE e.video_id = v.id AND e.step = 'compliance' AND e.status <> 'released') AS spent_usd"""), alwaysOutputData=True)
w.code("Plan", r"""
const r = $json, v = $('Validate input').first().json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if (!r.video_sha256 || !r.metadata_sha256 || !r.thumbnail_sha256s.length) return fail('missing_input', 'the final video, metadata.json and a thumbnail must be stored first');
return r.files.map(f => ({ json: { channel_id: v.channel_id, video_id: v.video_id, relative_path: f.relative_path, sha256: f.sha256 } }));
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Ensure files", LOCAL, mode="each", onError="continueRegularOutput")
w.code("Files ok", r"""
const outs = $input.all().map(i => i.json);
const bad = outs.find(o => o.ok !== true);
if (bad) { const e = bad.error || {};
  return [{ json: { out: { outcome: 'failed', error: { retryable: e.retryable !== false, code: e.code || 'file_check_failed', message: String(e.message || 'a file could not be checked').slice(0, 500), provider: e.provider ?? null, http_status: e.http_status ?? null } } } }]; }
return [{ json: { paths: Object.fromEntries(outs.map(o => [o.relative_path, o.local_path])) } }];
""")
w.if_("Files ok?", "={{ !$json.out }}")
w.read_file("Read metadata", "={{ $json.paths['metadata.json'] }}", onError="continueErrorOutput")
w.from_json("Metadata", onError="continueErrorOutput")
w.code("Sheets input", r"""
const load = $('Load').first().json, paths = $('Files ok').first().json.paths;
return [{ json: { operation: 'contact_sheets', video_path: paths['final_video.mp4'], output_dir: `${load.work_dir}/compliance`, max_frames: 160 } }];
""")
w.call("Sheets", RENDERER, onError="continueRegularOutput")
w.if_("Sheeted?", "={{ $json.ok === true }}")
w.code("Judge input", FORMAT_JS + r"""
const load = $('Load').first().json, j = load.input, sheets = $json.result.sheets, paths = $('Files ok').first().json.paths;
const meta = $('Metadata').first().json.data || $('Metadata').first().json;
const thumbs = load.files.filter(f => f.asset_type === 'thumbnail').map(f => paths[f.relative_path]);
return [{ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, route: 'compliance', step: 'compliance', dry_run: j.dry_run,
  prompt_name: 'compliance/youtube', images: [...sheets, ...thumbs], limit_usd: Math.max(Number(load.cap_usd) - Number(load.spent_usd), 0),
  variables: { format_label: fmtLabel(j.format, load.duration_range[j.format]), language: load.language, sheet_count: sheets.length, thumbnail_count: thumbs.length,
    title: meta.title || '', description: meta.description || '', tags: (meta.tags || []).join(', '), hashtags: (meta.hashtags || []).join(' '),
    script: load.spoken_text || 'none', screen_text: load.screen_text || 'none', lessons: load.lessons } } }];
""")
w.call("Judge", LLM, onError="continueRegularOutput")
w.if_("Judged?", "={{ $json.ok === true }}")
w.code("Judge failed", r"""
// A judge that declines to look at the material is a finding in itself: the video must not go on.
if ($json.error && $json.error.code === 'provider_refused') return [{ json: { out: { outcome: 'failed', error: { retryable: false, code: 'compliance_failed',
  message: 'the check refused to judge this content', provider: $json.error.provider ?? null, http_status: $json.error.http_status ?? null } } } }];
""" + CAP_FAIL)
w.code("Findings", r"""
// The judge's findings (a frame is placed in its scene) plus the blocked links, ready for compliance_record().
const load = $('Load').first().json, v = $('Validate input').first().json, sheets = $('Sheets').first().json.result;
const meta = $('Metadata').first().json.data || $('Metadata').first().json;
const fail = (message) => [{ json: { out: { outcome: 'failed', error: { retryable: true, code: 'invalid_output', message, provider: $json.provider, http_status: null } } } }];
const judged = ($json.result || {}).json;
if (!judged || !Array.isArray(judged.findings)) return fail('the check returned no findings list');
const vo = load.voiceover || {}, offsets = vo.scene_offsets_ms || [], nos = vo.scene_nos || [];
const findings = [];
for (const f of judged.findings) {
  const out = { category: f.category, target: f.target, detail: f.detail, fix: f.fix };
  if (f.target === 'frame') {
    if (!(f.sheet >= 1 && f.sheet <= sheets.sheets.length && f.tile >= 1 && f.tile <= 16) || !f.replacement_prompt) return fail('a frame finding names no frame or replacement');
    const ms = ((f.sheet - 1) * 16 + f.tile - 1) * sheets.interval_ms;
    const k = offsets.filter(o => o <= ms).length - 1;
    if (nos[k] !== undefined) out.scene_no = nos[k];
    out.replacement_prompt = f.replacement_prompt;
  }
  findings.push(out);
}
const blocked = load.blocked || [], isBlocked = (h) => blocked.some(d => h === d || h.endsWith('.' + d));
const hosts = (text) => {
  const found = [];
  for (const m of String(text).matchAll(/https?:\/\/([^\s\/?#<>"'\\]+)/gi)) {
    const h = m[1].replace(/^.*@/, '').replace(/:\d*$/, '').replace(/[.,;:!)]+$/, '').toLowerCase();
    if (isBlocked(h) || /^\[/.test(h) || /^(0x[0-9a-f]+|[0-9]+)(\.(0x[0-9a-f]+|[0-9]+))*$/.test(h)) found.push({ host: h, url: m[0] });
  }
  for (const m of String(text).matchAll(/(?<![\w.\/-])(?:[a-z0-9-]+\.)+[a-z]{2,}(?![\w-])/gi)) if (isBlocked(m[0].toLowerCase())) found.push({ host: m[0].toLowerCase(), url: m[0] });
  return found;
};
const places = [['title', meta.title], ['description', meta.description], ['tags', [...(meta.tags || []), ...(meta.hashtags || [])].join(' ')], ['script', load.spoken_text || '']];
for (const [where, text] of places) for (const { host, url } of new Map(hosts(text || '').map(h => [h.host, h])).values()) {
  findings.push({ category: 'link', target: where === 'script' ? 'script' : 'link', url: url.slice(0, 300), detail: `A link to ${host} in the ${where} is not allowed.`,
    fix: `Remove every mention of ${host}.` });
}
return [{ json: { video_id: v.video_id, stage_run_id: v.stage_run_id, findings, video_sha256: load.video_sha256, metadata_sha256: load.metadata_sha256,
  thumbnail_sha256s: load.thumbnail_sha256s, prompt_version: $json.prompt_version, model: $json.model } }];
""")
w.if_("Found?", "={{ !$json.out }}")
w.pg("Record", "SELECT compliance_record($1::jsonb) AS result;")
w.code("Recorded", "return [{ json: { out: $json.result } }];")
tail(w, cap=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Ensure files", "Output")
w.link("Ensure files", "Files ok")
w.link("Files ok", "Files ok?")
w.link("Files ok?", "Read metadata", "Output")
w.link("Read metadata", "Metadata", "Step failed")
w.link("Metadata", "Sheets input", "Step failed")
w.link("Sheets input", "Sheets")
w.link("Sheets", "Sheeted?")
w.link("Sheeted?", "Judge input", "Step failed")
w.link("Judge input", "Judge")
w.link("Judge", "Judged?")
w.link("Judged?", "Findings", "Judge failed")
w.link("Judge failed", "Output")
w.link("Findings", "Found?")
w.link("Found?", "Record", "Output")
w.link("Record", "Recorded", "Normalize db error")
w.link("Recorded", "Output")
w.write("workflows/stage/stage-compliance.json")
