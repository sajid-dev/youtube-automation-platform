"""Milestone 5: render, validate, package, review request, channel manifest and daily summary (T082-T086).
Run: .venv/bin/python scripts/wfgen/stages_m5.py"""
from stage_common import (Wf, RENDERER, WORKFILE, DRIVEFILE, ALL_OK, STEP_FAIL, head, tail, last_out, load_sql,
                          store_files)

NOTIFY, EVENTLOG, MANIFEST = "IntNotify0000001", "IntEventLog00001", "IntManifest00001"

# ================================================================================================ render
DESC = ("Stage render (FR-901-FR-906; T082). Stage contract in/out, asynchronous. First call: builds the renderer's "
        "RenderSpec from the video's scenes (visual: the clip for clip scenes, else the scene image; length: the scene's "
        "measured audio; motion, on-screen text, fade unless the storyboard shot says cut), voiceover.mp3, for Shorts "
        "intermediate/captions.ass (burned in) and settings.render_quality; writes intermediate/render_spec.json and "
        "submits the job (idempotency_key video/attempt/input hash, so a retry of the same attempt never renders twice) "
        "and returns waiting (poll_after_seconds = settings.render_poll_seconds). Each resume polls the job: queued or "
        "running keeps waiting; failed fails the stage with the renderer's error (out_of_resources and interrupted are "
        "retryable); succeeded stores final_video.mp4 (asset final_video with its length and size) and "
        "intermediate/render_spec.json. Outputs: job_id, duration_ms, audio_duration_ms, width, height, bytes, sha256, "
        "segments, segments_reused. The channel's brand logo (int-brand-file) is drawn in the top right corner when it has one.")
w = Wf("StageRender00001", "stage-render", DESC)
head(w, "render")
w.pg("Load", load_sql(f"""video_work_dir(v.id) AS work_dir, setting('render_quality') AS quality,
       (setting('render_poll_seconds') #>> '{{}}')::int AS poll_seconds,
       (SELECT coalesce(jsonb_agg(jsonb_build_object('scene_no', s.scene_no, 'visual_type', s.visual_type, 'motion', s.motion,
                 'onscreen_text', s.onscreen_text, 'duration_ms', s.audio_duration_ms, 'transition', s.shot ->> 'transition',
                 'image', ia.relative_path, 'image_sha', ia.sha256, 'clip', ca.relative_path, 'clip_sha', ca.sha256)
                 ORDER BY s.scene_no), '[]')
          FROM scenes s
          LEFT JOIN assets ia ON ia.scene_id = s.id AND ia.asset_type = 'image' AND ia.stored_at IS NOT NULL
          LEFT JOIN assets ca ON ca.scene_id = s.id AND ca.asset_type = 'clip' AND ca.stored_at IS NOT NULL
         WHERE s.video_id = v.id) AS scenes,
       (SELECT jsonb_build_object('path', relative_path, 'sha', sha256) FROM assets
         WHERE video_id = v.id AND asset_type = 'voiceover' AND stored_at IS NOT NULL) AS voiceover,
       (SELECT jsonb_build_object('path', relative_path, 'sha', sha256) FROM assets
         WHERE video_id = v.id AND asset_type = 'captions_ass' AND stored_at IS NOT NULL) AS ass"""), alwaysOutputData=True)
w.code("Brand input", r"""
return [{ json: { channel_id: $json.input ? $json.input.channel_id : null, kind: 'logo' } }];
""")
w.call("Brand logo", "IntBrandFile0001", onError="continueRegularOutput", alwaysOutputData=True)
w.code("Plan", r"""
const r = $('Load').first().json, brand = $json;
const fail = (code, message, retryable = false) => [{ json: { out: { outcome: 'failed', error: { retryable, code, message, provider: 'renderer', http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
const j = r.input;
if (j.external_job_id) return [{ json: { phase: 'poll', operation: 'get_job', job_id: j.external_job_id } }];
const scenes = r.scenes || [];
if (!scenes.length) return fail('missing_input', 'the video has no scenes');
if (!r.voiceover) return fail('missing_input', 'voiceover.mp3 is not stored; the voiceover stage must run first');
if (j.format === 'short' && !r.ass) return fail('missing_input', 'intermediate/captions.ass is not stored; the captions stage must run first');
const missing = [];
const out = scenes.map(s => {
  const clip = s.visual_type === 'clip';
  const visual = clip ? s.clip : s.image;
  if (!visual) missing.push(`scene ${s.scene_no} ${clip ? 'clip' : 'image'}`);
  if (!s.duration_ms) missing.push(`scene ${s.scene_no} audio length`);
  return { scene_no: s.scene_no, visual_type: s.visual_type, visual_path: `${r.work_dir}/${visual}`, duration_ms: s.duration_ms,
    motion: clip ? 'none' : (s.motion || 'none'), onscreen_text: s.onscreen_text ? String(s.onscreen_text).slice(0, 120) : null,
    fade_ms: s.transition === 'cut' ? 0 : 250, _sha: clip ? s.clip_sha : s.image_sha };
});
if (missing.length) return fail('missing_input', `not ready to render: ${missing.join(', ')}`);
if (brand.ok !== true) return fail(brand.error?.code || 'brand_file_failed', String(brand.error?.message || 'the brand logo could not be fetched'), brand.error?.retryable !== false);
const q = r.quality || {};
const quality = { crf: q.crf ?? 20, preset: q.preset || 'medium', audio_bitrate_kbps: 192 };
// Input hash (cyrb53) over everything that changes the picture or the sound.
const hash = (str) => { let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
  for (let i = 0; i < str.length; i++) { const ch = str.charCodeAt(i); h1 = Math.imul(h1 ^ ch, 2654435761); h2 = Math.imul(h2 ^ ch, 1597334677); }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16).padStart(14, '0'); };
const key = hash(JSON.stringify([out, r.voiceover.sha, r.ass && r.ass.sha, quality, j.format, brand.path ? brand.sha256 : null]));
const [width, height] = j.format === 'short' ? [1080, 1920] : [1920, 1080];
const spec = { idempotency_key: `video-${j.video_id}/render-${j.attempt}/${key}`, format: j.format, width, height, fps: 30,
  scenes: out.map(({ _sha, ...s }) => s), voiceover_path: `${r.work_dir}/${r.voiceover.path}`,
  burn_captions_path: j.format === 'short' ? `${r.work_dir}/${r.ass.path}` : null, output_path: `${r.work_dir}/final_video.mp4`, quality,
  branding: brand.path ? { logo_path: brand.path, logo_corner: 'top_right' } : null };
return [{ json: { phase: 'submit', path: `${r.work_dir}/intermediate/render_spec.json`, json: spec } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.if_("Submit?", "={{ $json.phase === 'submit' }}")
w.call("Write spec", WORKFILE, onError="continueRegularOutput")
w.if_("Spec written?", "={{ $json.ok === true }}")
w.code("Job request", "return [{ json: { operation: 'submit_job', ...$('Plan').first().json.json } }];")
w.call("Submit job", RENDERER, onError="continueRegularOutput")
w.if_("Submitted?", "={{ $json.ok === true && !!$json.result && !!$json.result.job_id }}")
w.code("Waiting", r"""
const res = $json.result, spec = $('Plan').first().json.json;
return [{ json: { out: { outcome: 'waiting', external_job_id: res.job_id, poll_after_seconds: Math.max($('Load').first().json.poll_seconds || 20, 5),
  error: null, assets: [], outputs: { job_id: res.job_id, job_status: res.status, idempotency_key: spec.idempotency_key, scenes: spec.scenes.length } } } }];
""")
w.call("Get job", RENDERER, onError="continueRegularOutput")
w.code("Job state", r"""
const o = $json, v = $('Validate input').first().json, poll = Math.max($('Load').first().json.poll_seconds || 20, 5);
const failed = (e) => [{ json: { out: { outcome: 'failed', error: { retryable: e.retryable !== false, code: e.code || 'render_failed',
  message: String(e.message || 'the render job failed').slice(0, 500), provider: 'renderer', http_status: e.http_status ?? null } } } }];
if (o.ok !== true) {
  // A job the renderer no longer knows is rendered again by the next attempt.
  const e = o.error || {};
  return failed(e.code === 'not_found' ? { ...e, retryable: true, code: 'render_job_lost' } : e);
}
const job = o.result || {};
if (job.status === 'queued' || job.status === 'running')
  return [{ json: { out: { outcome: 'waiting', external_job_id: v.external_job_id, poll_after_seconds: poll, error: null, assets: [],
    outputs: { job_id: job.job_id, job_status: job.status, progress: job.progress ?? null } } } }];
if (job.status !== 'succeeded') return failed(job.error || { retryable: true, code: 'render_failed', message: `job ${job.job_id} ended ${job.status}` });
const p = job.probe || {};
const base = { operation: 'store', channel_id: v.channel_id, video_id: v.video_id };
return [
  { json: { ...base, asset_type: 'final_video', relative_path: 'final_video.mp4', duration_ms: p.duration_ms, width: p.width, height: p.height, provider: 'renderer' } },
  { json: { ...base, asset_type: 'intermediate', relative_path: 'intermediate/render_spec.json' } },
];
""")
w.if_("Done?", "={{ !$json.out }}")
w.call("Store", DRIVEFILE, mode="each", onError="continueRegularOutput")
w.code("Stored", ALL_OK)
w.if_("Stored?", "={{ !$json.out }}")
w.code("Succeeded", r"""
const job = $('Get job').first().json.result, p = job.probe || {}, s = job.stats || {};
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $json.assets, outputs: { job_id: job.job_id, duration_ms: p.duration_ms,
  audio_duration_ms: p.audio_duration_ms, width: p.width, height: p.height, fps: p.fps, bytes: p.bytes, sha256: p.sha256,
  segments: s.segments ?? null, segments_reused: s.segments_reused ?? null } } } }];
""")
tail(w, cap=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Brand input", "Normalize db error")
w.link("Brand input", "Brand logo")
w.link("Brand logo", "Plan")
w.link("Plan", "Planned?")
w.link("Planned?", "Submit?", "Output")
w.link("Submit?", "Write spec", "Get job")
w.link("Write spec", "Spec written?")
w.link("Spec written?", "Job request", "Step failed")
w.link("Job request", "Submit job")
w.link("Submit job", "Submitted?")
w.link("Submitted?", "Waiting", "Step failed")
w.link("Waiting", "Output")
w.link("Get job", "Job state")
w.link("Job state", "Done?")
w.link("Done?", "Store", "Output")
w.link("Store", "Stored")
w.link("Stored", "Stored?")
w.link("Stored?", "Succeeded", "Output")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-render.json")

# ================================================================================================ validate
DESC = ("Stage validate (FR-1001-FR-1006, BR-1001; T083). Stage contract in/out. Probes final_video.mp4 through the "
        "renderer and checks: dimensions and orientation, duration within settings.duration_range_s, audio present and "
        "not silent (integrated loudness and longest silence from settings.quality_thresholds), video and audio length "
        "against the voiceover within av_tolerance_ms, the file decodes from start to end, caption timing within "
        "caption_tolerance_ms, every required file stored in Drive (video_missing_files, except the two reports), script "
        "check passed, at least two independent source domains, metadata.json within YouTube's limits, no channel topic "
        "above topic_similarity_threshold, no policy flags, clip scenes within clip_limit. Writes and stores "
        "quality_report.json (contracts/artifacts.md). A failed technical check (picture, length, sound, decoding) sends "
        "the video back to render once (auto_fix_attempted); any other failure, or a second technical failure, fails the "
        "stage with the non-retryable quality_failed error, which stage_finish turns into the quality_failed status and "
        "a notification. If the probe cannot run the stage fails retryably (the video is held, not sent for review).")
w = Wf("StageValidate001", "stage-validate", DESC)
head(w, "validate")
w.pg("Load", load_sql(f"""video_work_dir(v.id) AS work_dir, setting('duration_range_s') -> v.format::text AS duration_range,
       setting('quality_thresholds') AS thresholds, (setting('caption_tolerance_ms') #>> '{{}}')::int AS caption_tolerance_ms,
       (setting('clip_limit') ->> v.format::text)::int AS clip_limit,
       (setting('topic_similarity_threshold') #>> '{{}}')::numeric AS similarity_threshold,
       ({last_out('voiceover')} ->> 'duration_ms')::int AS voiceover_ms,
       ({last_out('captions')} ->> 'max_offset_error_ms')::int AS caption_error_ms,
       {last_out('script_check')} AS script_check, ({last_out('research')} ->> 'independent_domains')::int AS domains,
       to_jsonb(video_missing_files(v.id, ARRAY['quality_report.json', 'cost_report.json'])) AS missing,
       (SELECT count(*) FROM scenes s WHERE s.video_id = v.id AND s.visual_type = 'clip')::int AS clip_count,
       (SELECT round(max(similarity(t.normalized_text, t2.normalized_text))::numeric, 2) FROM videos v2 JOIN topics t2 ON t2.id = v2.topic_id
         WHERE v2.channel_id = v.channel_id AND v2.id <> v.id AND v2.status <> 'skipped') AS max_similarity,
       (SELECT count(*) FROM stage_runs s WHERE s.video_id = v.id AND s.stage = 'validate' AND s.outputs ? 'send_back_to')::int AS auto_fixes"""),
     alwaysOutputData=True)
w.code("Plan", r"""
const r = $json;
if (!r.input) return [{ json: { out: { outcome: 'failed', error: { retryable: false, code: 'invalid_input', message: 'the video does not exist on this channel', provider: null, http_status: null } } } }];
return [{ json: { operation: 'probe', path: `${r.work_dir}/final_video.mp4` } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Probe", RENDERER, onError="continueRegularOutput")
w.if_("Probed?", "={{ $json.ok === true }}")
w.read_file("Read metadata", "={{ $('Load').first().json.work_dir + '/metadata.json' }}", onError="continueRegularOutput",
            alwaysOutputData=True)
w.from_json("Metadata", onError="continueRegularOutput", alwaysOutputData=True)
w.code("Check", r"""
const r = $('Load').first().json, v = $('Validate input').first().json, p = $('Probe').first().json.result || {};
const th = r.thresholds || {}, tol = th.av_tolerance_ms ?? 500, range = r.duration_range || [0, 1e9];
let meta = null;
try { meta = ($json.data || $json); if (!meta || typeof meta.title !== 'string') meta = null; } catch (e) { meta = null; }
const [w, h] = v.format === 'short' ? [1080, 1920] : [1920, 1080];
const checks = [], add = (c) => { checks.push(c); return c.passed; };
add({ name: 'dimensions', technical: true, passed: p.width === w && p.height === h, expected: `${w}x${h}`, actual: `${p.width}x${p.height}` });
add({ name: 'duration', technical: true, passed: p.duration_ms >= range[0] * 1000 && p.duration_ms <= range[1] * 1000,
  expected: `${range[0] * 1000}-${range[1] * 1000} ms`, actual: p.duration_ms });
add({ name: 'audio_present', technical: true, passed: !!p.has_audio && p.integrated_lufs != null && p.integrated_lufs >= th.min_loudness_lufs
  && (p.max_silence_ms ?? 0) <= th.max_silence_ms, integrated_lufs: p.integrated_lufs ?? null, max_silence_ms: p.max_silence_ms ?? null,
  min_loudness_lufs: th.min_loudness_lufs, max_allowed_silence_ms: th.max_silence_ms });
const voice = r.voiceover_ms ?? p.audio_duration_ms;
const avDiff = Math.max(Math.abs(p.duration_ms - voice), Math.abs((p.audio_duration_ms ?? 0) - voice), Math.abs(p.duration_ms - (p.audio_duration_ms ?? 0)));
add({ name: 'av_length_match', technical: true, passed: p.has_audio && avDiff <= tol, tolerance_ms: tol, actual: avDiff, voiceover_ms: voice });
add({ name: 'plays_fully', technical: true, passed: p.decodes_fully === true });
add({ name: 'caption_timing', passed: r.caption_error_ms != null && r.caption_error_ms <= r.caption_tolerance_ms, tolerance_ms: r.caption_tolerance_ms, actual: r.caption_error_ms });
add({ name: 'artifacts_complete', passed: (r.missing || []).length === 0, missing: r.missing || [] });
add({ name: 'script_check', passed: !!(r.script_check && r.script_check.passed === true) });
add({ name: 'sources', passed: (r.domains ?? 0) >= 2, independent_domains: r.domains ?? 0 });
const tagLen = (ts) => ts.reduce((a, t) => a + t.length + (t.includes(' ') ? 2 : 0), 0) + Math.max(ts.length - 1, 0);
add({ name: 'metadata_limits', passed: !!meta && meta.title.length > 0 && meta.title.length <= 100 && String(meta.description || '').length <= 5000
  && tagLen(meta.tags || []) <= 500 && (v.format !== 'short' || (meta.hashtags || []).some(x => x.toLowerCase() === '#shorts')),
  title_chars: meta ? meta.title.length : null, description_chars: meta ? String(meta.description || '').length : null, tag_chars: meta ? tagLen(meta.tags || []) : null });
const sim = r.max_similarity == null ? 0 : Number(r.max_similarity);
add({ name: 'duplicate_topic', passed: sim < Number(r.similarity_threshold), max_similarity: sim, threshold: Number(r.similarity_threshold) });
const flags = (r.script_check && (r.script_check.policy_flags || [])) || [];
add({ name: 'policy_flags', passed: flags.length === 0, flags });
add({ name: 'clip_limit', passed: r.clip_count <= r.clip_limit, limit: r.clip_limit, actual: r.clip_count });
const failed = checks.filter(c => !c.passed);
const technical = failed.filter(c => c.technical);
const decision = !failed.length ? 'passed' : (technical.length === failed.length && r.auto_fixes === 0 ? 'auto_fix' : 'failed');
const report = { schema_version: 1, video_id: v.video_id, passed: !failed.length, checked_at: new Date().toISOString(),
  checks: checks.map(({ technical, ...c }) => c), auto_fix_attempted: r.auto_fixes > 0 || decision === 'auto_fix',
  final_video_sha256: p.sha256 || null };
return [{ json: { path: `${r.work_dir}/quality_report.json`, json: report, asset_type: 'quality_report', relative_path: 'quality_report.json',
  decision, failed: failed.map(c => c.name) } }];
""")
w.code("Decide", r"""
const c = $('Check').first().json, assets = $('Stored').first().json.assets;
const outputs = { passed: c.json.passed, failed_checks: c.failed, auto_fix_attempted: c.json.auto_fix_attempted, final_video_sha256: c.json.final_video_sha256 };
if (c.decision === 'passed') return [{ json: { out: { outcome: 'succeeded', error: null, assets, outputs } } }];
if (c.decision === 'auto_fix') return [{ json: { out: { outcome: 'send_back', send_back_to: 'render', error: null, assets, outputs,
  feedback: { issues: c.failed.map(n => `quality check ${n} failed`), from_stage: 'validate' } } } }];
return [{ json: { out: { outcome: 'failed', assets, outputs, error: { retryable: false, code: 'quality_failed',
  message: `failed quality checks: ${c.failed.join(', ')}${c.json.auto_fix_attempted ? ' (after one re-render)' : ''}`, provider: null, http_status: null } } } }];
""")
store_files(w, "", "Check", "Decide")
tail(w, cap=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Probe", "Output")
w.link("Probe", "Probed?")
w.link("Probed?", "Read metadata", "Step failed")
w.link("Read metadata", "Metadata")
w.link("Metadata", "Check")
w.link("Decide", "Output")
w.write("workflows/stage/stage-validate.json")

# ================================================================================================ package
DESC = ("Stage package (FR-1101-FR-1105, FR-1408, FR-906; T084). Stage contract in/out. Builds cost_report.json from "
        "the video's settled cost entries (video_cost_report) and fails with cost_mismatch when its total and the "
        "video's ledger (videos.spent_usd) differ by a cent or more (AC-1402); fails with artifacts_missing when any "
        "FR-1101 file other than the cost report has no Drive record. Stores cost_report.json, rewrites the channel's "
        "manifest.json for the production date (int-manifest), then deletes the renderer scratch "
        "(intermediate/render) since everything is stored. The video stays producing; stage-review-request makes it "
        "ready_for_review. Outputs: total_usd, by_provider, manifest_file_id, scratch_files_removed.")
w = Wf("StagePackage0001", "stage-package", DESC)
head(w, "package")
w.pg("Load", load_sql("""video_work_dir(v.id) AS work_dir, to_char(v.production_date, 'YYYY-MM-DD') AS production_date,
       video_cost_report(v.id) AS report, to_jsonb(video_missing_files(v.id, ARRAY['cost_report.json'])) AS missing"""),
     alwaysOutputData=True)
w.code("Plan", r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if ((r.missing || []).length) return fail('artifacts_missing', `files not stored in Drive: ${r.missing.join(', ')}`);
const rep = r.report, total = Number(rep.total_usd), ledger = Number(rep.ledger_usd);
if (Math.abs(total - ledger) >= 0.01) return fail('cost_mismatch', `cost report total ${total.toFixed(4)} USD differs from the ledger ${ledger.toFixed(4)} USD`);
const { ledger_usd, ...report } = rep;
return [{ json: { path: `${r.work_dir}/cost_report.json`, json: report, asset_type: 'cost_report', relative_path: 'cost_report.json' } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.code("Manifest request", r"""
const v = $('Validate input').first().json;
return [{ json: { channel_id: v.channel_id, date: $('Load').first().json.production_date } }];
""")
w.call("Manifest", MANIFEST, onError="continueRegularOutput")
w.if_("Manifest ok?", "={{ $json.ok === true }}")
w.code("Scratch request", "return [{ json: { operation: 'remove_scratch', path: $('Load').first().json.work_dir + '/intermediate/render' } }];")
w.call("Remove scratch", RENDERER, onError="continueRegularOutput")
w.if_("Removed?", "={{ $json.ok === true }}")
w.code("Succeeded", r"""
const rep = $('Plan').first().json.json;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $('Stored').first().json.assets, outputs: { total_usd: Number(rep.total_usd),
  by_provider: rep.by_provider, entries: rep.entries.length, open_reservations: rep.open_reservations,
  manifest_file_id: $('Manifest').first().json.drive_file_id, scratch_files_removed: $json.result.files } } } }];
""")
store_files(w, "", "Plan", "Manifest request")
tail(w, cap=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Write files", "Output")
w.link("Manifest request", "Manifest")
w.link("Manifest", "Manifest ok?")
w.link("Manifest ok?", "Scratch request", "Step failed")
w.link("Scratch request", "Remove scratch")
w.link("Remove scratch", "Removed?")
w.link("Removed?", "Succeeded", "Step failed")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-package.json")

# ================================================================================================ review_request
DESC = ("Stage review_request (FR-1202; T086). Stage contract in/out. Sends the review notification through int-notify "
        "(kind review_request): channel, title, format, cost against the cap, the quality summary, Drive links to the "
        "video folder, final video, thumbnail and reports, and the review address <settings.web_base_url>/review/videos/"
        "<video_id>. The stage succeeds once the request is recorded even if the email fails (a notification_failed "
        "event records it for a later retry); stage_finish then sets the video to ready_for_review. Outputs: notified, "
        "review_url.")
w = Wf("StageReviewReq01", "stage-review-request", DESC)
head(w, "review_request")
w.pg("Load", load_sql(f"""c.display_name, coalesce(v.title, t.title) AS title, v.spent_usd, v.drive_folder_id,
       (setting('cap_per_video_usd') ->> v.format::text)::numeric AS cap_usd, setting('web_base_url') #>> '{{}}' AS web_base_url,
       {last_out('validate')} AS quality,
       (SELECT coalesce(jsonb_object_agg(relative_path, drive_file_id), '{{}}') FROM assets
         WHERE video_id = v.id AND stored_at IS NOT NULL
           AND relative_path IN ('final_video.mp4', 'thumbnail.png', 'quality_report.json', 'cost_report.json', 'metadata.json')) AS files"""),
     alwaysOutputData=True)
w.code("Compose", r"""
const r = $json;
if (!r.input) return [{ json: { out: { outcome: 'failed', error: { retryable: false, code: 'invalid_input', message: 'the video does not exist on this channel', provider: null, http_status: null } } } }];
const j = r.input, q = r.quality || {};
if (q.passed !== true) return [{ json: { out: { outcome: 'failed', error: { retryable: false, code: 'quality_not_passed', message: 'the video has no passing quality report (BR-1001)', provider: null, http_status: null } } } }];
const url = `${String(r.web_base_url).replace(/\/$/, '')}/review/videos/${j.video_id}`;
const file = (id) => id ? `https://drive.google.com/file/d/${id}/view` : '(not stored)';
const f = r.files || {};
const body = [
  `A video is ready for your review.`, ``,
  `Channel: ${r.display_name}`, `Title: ${r.title}`, `Format: ${j.format === 'short' ? 'Short' : 'Long-form'}`,
  `Cost: ${Number(r.spent_usd).toFixed(2)} USD of the ${Number(r.cap_usd).toFixed(2)} USD cap`,
  `Quality: all checks passed${q.auto_fix_attempted ? ' (after one automatic re-render)' : ''}`, ``,
  `Review and decide: ${url}`, ``,
  `Drive folder: ${r.drive_folder_id ? `https://drive.google.com/drive/folders/${r.drive_folder_id}` : '(unknown)'}`,
  `Final video: ${file(f['final_video.mp4'])}`, `Thumbnail: ${file(f['thumbnail.png'])}`, `Metadata: ${file(f['metadata.json'])}`,
  `Quality report: ${file(f['quality_report.json'])}`, `Cost report: ${file(f['cost_report.json'])}`, ``,
  `Nothing is published until you approve it.`,
].join('\n');
return [{ json: { subject: `Ready for review: ${r.title} (${r.display_name})`, body_text: body, channel_id: j.channel_id, video_id: j.video_id,
  kind: 'review_request', review_url: url } }];
""")
w.if_("Composed?", "={{ !$json.out }}")
w.call("Notify", NOTIFY, onError="continueRegularOutput")
w.if_("Notified?", "={{ $json.ok === true }}")
w.code("Failure event", r"""
const c = $('Compose').first().json, e = $json.error || {};
return [{ json: { level: 'warning', type: 'notification_failed', video_id: c.video_id, channel_id: c.channel_id, stage: 'review_request',
  message: `The review notification could not be sent: ${e.code || 'error'} ${String(e.message || '').slice(0, 300)}`,
  data: { kind: 'review_request', subject: c.subject, review_url: c.review_url, code: e.code || null } } }];
""")
w.call("Log failure", EVENTLOG, onError="continueRegularOutput")
w.code("Succeeded", r"""
const c = $('Compose').first().json, n = $('Notify').first().json;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: [], outputs: { notified: n.ok === true, review_url: c.review_url,
  notification_error: n.ok === true ? null : ((n.error || {}).code || 'notify_failed') } } } }];
""")
tail(w, cap=False, step=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Compose", "Normalize db error")
w.link("Compose", "Composed?")
w.link("Composed?", "Notify", "Output")
w.link("Notify", "Notified?")
w.link("Notified?", "Succeeded", "Failure event")
w.link("Failure event", "Log failure")
w.link("Log failure", "Succeeded")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-review-request.json")

# ================================================================================================ int-manifest
DESC = ("Channel manifest (FR-1104; T084, T085). Input {channel_id, date: YYYY-MM-DD}. Builds manifest.json for the "
        "channel and production date from the database (channel_manifest: every video's sequence number, format, title, "
        "status, Drive folder, YouTube URL, cost, reason) and stores it in Channels/<Name>/Daily-Production/<date>/ "
        "through int-drive-file store_channel_file, replacing the previous version in place. Returns {ok, drive_file_id, "
        "videos, error}. The _global channel has no manifest (invalid_input).")
w = Wf("IntManifest00001", "int-manifest", DESC)
w.start()
w.code("Check input", r"""
const j = $json;
const bad = (message) => [{ json: { invalid: true, ok: false, error: { retryable: false, code: 'invalid_input', message, provider: null, http_status: null } } }];
if (!Number.isSafeInteger(j.channel_id)) return bad('channel_id must be an integer');
if (typeof j.date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(j.date)) return bad('date must be YYYY-MM-DD');
return [{ json: { channel_id: j.channel_id, date: j.date } }];
""")
w.if_("Valid?", "={{ !$json.invalid }}")
w.pg("Load", """
WITH i AS (SELECT $1::jsonb AS j)
SELECT c.id AS channel_id, c.slug, c.status::text AS status, channel_manifest(c.id, (j ->> 'date')::date) AS manifest, j ->> 'date' AS date
  FROM i JOIN channels c ON c.id = (j ->> 'channel_id')::bigint;""", alwaysOutputData=True)
w.code("File", r"""
const r = $json;
if (!r.channel_id || r.status === 'system') return [{ json: { ok: false, error: { retryable: false, code: 'invalid_input', message: 'unknown channel or the _global channel', provider: null, http_status: null } } }];
return [{ json: { path: `/work/${r.slug}/${r.date}/manifest.json`, json: r.manifest } }];
""")
w.if_("File ok?", "={{ $json.ok !== false }}")
w.call("Write", WORKFILE, onError="continueRegularOutput")
w.if_("Written?", "={{ $json.ok === true }}")
w.code("Store request", r"""
const r = $('Load').first().json;
return [{ json: { operation: 'store_channel_file', channel_id: r.channel_id, folder: `Daily-Production/${r.date}`, file_name: 'manifest.json',
  local_path: $('File').first().json.path } }];
""")
w.call("Store", DRIVEFILE, onError="continueRegularOutput")
w.code("Result", r"""
const o = $json;
if (o.ok !== true) return [{ json: { ok: false, drive_file_id: null, videos: null, error: o.error || { retryable: true, code: 'drive_error', message: 'manifest not stored', provider: 'google_drive', http_status: null } } }];
return [{ json: { ok: true, drive_file_id: o.drive_file_id, videos: $('Load').first().json.manifest.videos.length, error: null } }];
""")
w.code("Return error", "return [{ json: { ok: false, drive_file_id: null, videos: null, error: $json.error } }];")
w.db_error()
w.link("Start", "Check input")
w.link("Check input", "Valid?")
w.link("Valid?", "Load", "Return error")
w.link("Load", "File", "Normalize db error")
w.link("File", "File ok?")
w.link("File ok?", "Write", "Return error")
w.link("Write", "Written?")
w.link("Written?", "Store request", "Return error")
w.link("Store request", "Store")
w.link("Store", "Result")
w.write("workflows/int/int-manifest.json")

# ================================================================================================ ops-daily-summary
DESC = ("Daily summary (FR-1104, FR-1408, FR-1409, SC-012; T085). Runs once a day at 23:55 in settings.timezone (a 5-minute "
        "tick claims the day with claim_daily_run('daily_summary', '23:55'); only while settings.scheduler_enabled is true; the test stack calls it through Execute Workflow with {date?}). For the "
        "date (default: today in settings.timezone) it rewrites the manifest of every channel with videos on that date "
        "(int-manifest, finalizing them) and stores Daily-Summaries/<date>.json (daily_summary: planned, produced, "
        "skipped with reasons, failed, awaiting review, published, spend by provider, model, channel and video against "
        "the daily cap, 7-day average cost per video per format, 7-day approval rate, warnings) through int-drive-file "
        "for the _global channel. When the 7-day average cost of a format is above its target (estimated_cost_usd) the "
        "Operator is notified (kind cost_warning). Returns {ok, date, manifests, summary_file_id, warnings, error}.")
w = Wf("OpsDailySummary1", "ops-daily-summary", DESC)
w.start()
w.add("Every 5 minutes", "n8n-nodes-base.scheduleTrigger", 1.2,
      {"rule": {"interval": [{"field": "minutes", "minutesInterval": 5}]}})
# n8n runs in UTC; the local time of day comes from settings.timezone (one time zone, 2026-12-06).
w.pg("Scheduler on?", "SELECT CASE WHEN coalesce((setting('scheduler_enabled') #>> '{}')::boolean, false)\n"
     "            THEN claim_daily_run('daily_summary', '23:55') ELSE false END AS enabled;", replacement="")
w.if_("Enabled?", "={{ $json.enabled === true }}")
w.code("Schedule input", "return [{ json: { date: null } }];")
w.pg("Load", r"""
WITH i AS (SELECT $1::jsonb AS j),
d AS (SELECT coalesce(nullif(j ->> 'date', '')::date, budget_today()) AS day FROM i)
SELECT to_char(d.day, 'YYYY-MM-DD') AS date, daily_summary(d.day) AS summary,
       (SELECT id FROM channels WHERE slug = '_global') AS global_id,
       (SELECT coalesce(jsonb_agg(DISTINCT v.channel_id), '[]') FROM videos v WHERE v.production_date = d.day) AS channels
  FROM d;""")
w.code("Channels", r"""
const r = $json;
if (!r.channels.length) return [{ json: { none: true } }];
return r.channels.map(c => ({ json: { channel_id: Number(c), date: r.date } }));
""")
w.if_("Any channels?", "={{ !$json.none }}")
w.call("Manifest", MANIFEST, mode="each", onError="continueRegularOutput")
w.code("Summary file", r"""
const r = $('Load').first().json;
let manifests = [];
try { manifests = $('Manifest').all().map((i, k) => ({ channel_id: r.channels[k], ok: i.json.ok === true, error: i.json.ok === true ? null : (i.json.error || {}).code })); } catch (e) { manifests = []; }
return [{ json: { path: `/work/_summaries/${r.date}.json`, json: r.summary, manifests } }];
""")
w.call("Write", WORKFILE, onError="continueRegularOutput")
w.if_("Written?", "={{ $json.ok === true }}")
w.code("Store request", r"""
const r = $('Load').first().json;
return [{ json: { operation: 'store_channel_file', channel_id: Number(r.global_id), folder: '', file_name: `${r.date}.json`, local_path: $('Summary file').first().json.path } }];
""")
w.call("Store", DRIVEFILE, onError="continueRegularOutput")
w.if_("Stored?", "={{ $json.ok === true }}")
w.if_("Warnings?", "={{ ($('Load').first().json.summary.warnings || []).length > 0 }}")
w.code("Warning notice", r"""
const r = $('Load').first().json;
return [{ json: { kind: 'cost_warning', subject: `Cost warning for ${r.date}`, body_text: ['The daily summary found:', '', ...r.summary.warnings.map(x => `- ${x}`)].join('\n') } }];
""")
w.call("Notify", NOTIFY, onError="continueRegularOutput")
w.code("Result", r"""
const r = $('Load').first().json, f = $('Summary file').first().json;
return [{ json: { ok: true, date: r.date, manifests: f.manifests, summary_file_id: $('Store').first().json.drive_file_id,
  warnings: r.summary.warnings || [], error: null } }];
""")
w.code("Failed", "return [{ json: { ok: false, date: $('Load').first().json.date, error: $json.error || { retryable: true, code: 'summary_failed', message: 'the daily summary was not stored', provider: null, http_status: null } } }];")
w.db_error()
w.link("Start", "Load")
w.link("Every 5 minutes", "Scheduler on?")
w.link("Scheduler on?", "Enabled?", "Normalize db error")
w.link("Enabled?", "Schedule input")
w.link("Schedule input", "Load")
w.link("Load", "Channels", "Normalize db error")
w.link("Channels", "Any channels?")
w.link("Any channels?", "Manifest", "Summary file")
w.link("Manifest", "Summary file")
w.link("Summary file", "Write")
w.link("Write", "Written?")
w.link("Written?", "Store request", "Failed")
w.link("Store request", "Store")
w.link("Store", "Stored?")
w.link("Stored?", "Warnings?", "Failed")
w.link("Warnings?", "Warning notice", "Result")
w.link("Warning notice", "Notify")
w.link("Notify", "Result")
w.write("workflows/ops/ops-daily-summary.json")
