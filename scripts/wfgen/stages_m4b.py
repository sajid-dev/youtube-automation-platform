"""Milestone 4 stages: images (with its per-scene worker) and video_clips (T070, T071).
Run: .venv/bin/python scripts/wfgen/stages_m4b.py"""
from stage_common import Wf, IMAGE, CLIP, RENDERER, DRIVEFILE, ALL_OK, head, tail, last_out, load_sql

# ================================================================================================ images: scene worker
DESC = ("Images stage worker: one scene (T070). Input {channel_id, video_id, stage_run_id, dry_run, scene_id, scene_no, "
        "prompt, style, aspect_ratio, width, height, output_path, relative_path, regen_limit}. Generates the image with "
        "cap-image, checks it with the renderer (POST /image-check: decodes, expected size, not blank), generates again "
        "up to regen_limit times while it is unusable, then stores it in Drive (asset image, linked to the scene). "
        "Returns {ok, asset_type, relative_path, drive_file_id, asset_id, version, regenerations, error}; still unusable "
        "-> image_unusable (retryable). Called by stage-images only.")
w = Wf("StageImagesScene", "stage-images-scene", DESC)
w.start()
w.code("Attempt", "return [{ json: { ...$json, try_no: $json.try_no || 0 } }];")
w.call("Generate", IMAGE, onError="continueRegularOutput")
w.if_("Generated?", "={{ $json.ok === true }}")
w.code("Check input", r"""
const a = $('Attempt').first().json;
return [{ json: { operation: 'image_check', path: a.output_path, expected_width: a.width, expected_height: a.height } }];
""")
w.call("Image check", RENDERER, onError="continueRegularOutput")
w.if_("Usable?", "={{ $json.ok === true && $json.result && $json.result.ok === true }}")
w.code("Store input", r"""
const a = $('Attempt').first().json, g = $('Generate').first().json;
return [{ json: { operation: 'store', channel_id: a.channel_id, video_id: a.video_id, asset_type: 'image', relative_path: a.relative_path,
  scene_id: a.scene_id, provider: g.provider, model: g.model, width: g.result.width, height: g.result.height } }];
""")
w.call("Store", DRIVEFILE, onError="continueRegularOutput")
w.code("Retry", r"""
// Unusable image: generate again (a fresh request) while regenerations remain; then image_unusable.
const a = $('Attempt').first().json, c = $json;
const issues = c.ok ? (c.result.issues || []) : [c.error ? c.error.message : 'the image check failed'];
if (a.try_no < a.regen_limit) return [{ json: { ...a, try_no: a.try_no + 1, last_issues: issues } }];
return [{ json: { error: { retryable: true, code: 'image_unusable', message: `scene ${a.scene_no}: the image is still unusable after ${a.try_no} regeneration(s): ${issues.join('; ')}`.slice(0, 500), provider: null, http_status: null } } }];
""")
w.if_("Again?", "={{ !$json.error }}")
w.code("Return", r"""
const a = $('Attempt').first().json, r = $json;
if (r.ok !== true) return [{ json: { ok: false, scene_no: a.scene_no, error: r.error || { retryable: true, code: 'stage_failed', message: 'the step returned no result', provider: null, http_status: null } } }];
return [{ json: { ok: true, scene_no: a.scene_no, asset_type: 'image', relative_path: a.relative_path, drive_file_id: r.drive_file_id, asset_id: r.asset_id,
  version: r.version, regenerations: a.try_no, error: null } }];
""")
w.link("Start", "Attempt")
w.link("Attempt", "Generate")
w.link("Generate", "Generated?")
w.link("Generated?", "Check input", "Return")
w.link("Check input", "Image check")
w.link("Image check", "Usable?")
w.link("Usable?", "Store input", "Retry")
w.link("Store input", "Store")
w.link("Store", "Return")
w.link("Retry", "Again?")
w.link("Again?", "Attempt", "Return")
w.write("workflows/stage/stage-images-scene.json")

# ================================================================================================ images
DESC = ("Stage images (FR-603, FR-604, FR-606; T070). Stage contract in/out. One image per scene (clip scenes too: "
        "the image is the clip's first frame), 1080x1920 for Shorts and 1920x1080 for long-form, in the storyboard's "
        "look. Scenes are done one at a time by stage-images-scene (generate with cap-image, renderer image check, up to "
        "settings.image_regenerate_limit regenerations, store images/scene-NN.png as asset image). A scene whose stored "
        "image is newer than the scene's content (scenes.content_updated_at) is kept, so a retry or a rerun after an unchanged storyboard resumes where it "
        "stopped. The first scene that fails decides the outcome (budget refusal -> budget_blocked).")
w = Wf("StageImages00001", "stage-images", DESC)
head(w, "images")
w.pg("Load", load_sql(f"""video_work_dir(v.id) AS work_dir, (setting('image_regenerate_limit') #>> '{{}}')::int AS regen_limit,
       {last_out('storyboard')} AS storyboard,
       (SELECT coalesce(jsonb_agg(jsonb_build_object('scene_id', s.id, 'scene_no', s.scene_no, 'visual_prompt', s.visual_prompt,
                 'fresh', a.stored_at IS NOT NULL AND a.stored_at > s.content_updated_at) ORDER BY s.scene_no), '[]')
          FROM scenes s LEFT JOIN assets a ON a.scene_id = s.id AND a.asset_type = 'image'
         WHERE s.video_id = v.id) AS scenes"""), alwaysOutputData=True)
w.code("Plan", r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if (!r.scenes.length) return fail('storyboard_missing', 'the video has no scenes; storyboard must run first');
const j = r.input, short = j.format === 'short', todo = r.scenes.filter(s => !s.fresh);
if (!todo.length) return [{ json: { out: { outcome: 'succeeded', error: null, assets: [], outputs: { scene_count: r.scenes.length, generated: 0, reused: r.scenes.length, regenerations: 0 } } } }];
const look = r.storyboard && r.storyboard.style ? r.storyboard.style.look : '';
return todo.map(s => {
  const nn = String(s.scene_no).padStart(2, '0');
  return { json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, dry_run: j.dry_run, scene_id: s.scene_id, scene_no: s.scene_no,
    prompt: `${s.visual_prompt}. No text, letters or logos in the picture.`, style: look, aspect_ratio: short ? '9:16' : '16:9',
    width: short ? 1080 : 1920, height: short ? 1920 : 1080, output_path: `${r.work_dir}/images/scene-${nn}.png`, relative_path: `images/scene-${nn}.png`,
    regen_limit: r.regen_limit } };
});
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Scenes", "StageImagesScene", mode="each", onError="continueRegularOutput")
w.code("Collected", ALL_OK)
w.if_("All usable?", "={{ !$json.out }}")
w.code("Succeeded", r"""
const done = $('Scenes').all().map(i => i.json), total = $('Load').first().json.scenes.length;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $json.assets, outputs: { scene_count: total, generated: done.length,
  reused: total - done.length, regenerations: done.reduce((a, d) => a + (d.regenerations || 0), 0) } } } }];
""")
tail(w, cap=False, step=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Scenes", "Output")
w.link("Scenes", "Collected")
w.link("Collected", "All usable?")
w.link("All usable?", "Succeeded", "Output")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-images.json")

# ================================================================================================ video_clips
DESC = ("Stage video_clips (FR-607, FR-608; T071). Stage contract in/out, asynchronous. First call: submits one "
        "image-to-video job per clip scene that has no clip newer than the scene (cap-video-clip submit: the scene image, "
        "its prompt and motion, settings.clip_duration_s) and returns waiting with external_job_id = {jobs: {scene_no: "
        "job_id}} and poll_after_seconds = settings.clip_poll_seconds. Each resume polls the open jobs: finished clips are "
        "stored (video_clips/scene-NN.mp4, asset clip, linked to the scene); a job that failed, was refused, or could not "
        "be submitted (including a budget refusal) turns its scene into image_motion (the renderer animates the still), "
        "so a clip never blocks the video; jobs still running keep the stage waiting. Succeeds when no job is open.")
w = Wf("StageVideoClips1", "stage-video-clips", DESC)
head(w, "video_clips")
w.pg("Load", load_sql(f"""video_work_dir(v.id) AS work_dir, (setting('clip_duration_s') #>> '{{}}')::int AS clip_duration_s,
       (setting('clip_poll_seconds') #>> '{{}}')::int AS poll_seconds,
       (SELECT coalesce(jsonb_agg(jsonb_build_object('scene_id', s.id, 'scene_no', s.scene_no, 'visual_prompt', s.visual_prompt,
                 'motion', s.motion, 'image_path', ia.relative_path, 'image_ok', ia.stored_at IS NOT NULL,
                 'fresh', ca.stored_at IS NOT NULL AND ca.stored_at > s.content_updated_at) ORDER BY s.scene_no), '[]')
          FROM scenes s LEFT JOIN assets ia ON ia.scene_id = s.id AND ia.asset_type = 'image'
          LEFT JOIN assets ca ON ca.scene_id = s.id AND ca.asset_type = 'clip'
         WHERE s.video_id = v.id AND s.visual_type = 'clip') AS clips"""), alwaysOutputData=True)
w.code("Plan", r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
const j = r.input, nn = (n) => String(n).padStart(2, '0');
const ctx = { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, dry_run: j.dry_run };
if (j.external_job_id) {
  let st;
  try { st = JSON.parse(j.external_job_id); } catch (e) { st = null; }
  if (!st || typeof st.jobs !== 'object') return fail('invalid_input', 'external_job_id is not a clip job map');
  const open = Object.entries(st.jobs);
  if (!open.length) return [{ json: { out: { outcome: 'succeeded', error: null, assets: [], outputs: { pending: [] } } } }];
  return open.map(([no, job]) => ({ json: { ...ctx, phase: 'poll', operation: 'poll', job_id: job, scene_no: Number(no),
    scene_id: (r.clips.find(c => c.scene_no === Number(no)) || {}).scene_id || null, output_path: `${r.work_dir}/video_clips/scene-${nn(no)}.mp4` } }));
}
const todo = r.clips.filter(c => !c.fresh);
if (!todo.length) return [{ json: { out: { outcome: 'succeeded', error: null, assets: [], outputs: { clip_scenes: r.clips.length, submitted: 0, fallback: [] } } } }];
const missing = todo.filter(c => !c.image_ok).map(c => c.scene_no);
if (missing.length) return [{ json: { out: { outcome: 'failed', error: { retryable: false, code: 'image_missing', message: `clip scenes without a stored image: ${missing.join(', ')}; images must run first`, provider: null, http_status: null } } } }];
return todo.map(c => ({ json: { ...ctx, phase: 'submit', operation: 'submit', scene_no: c.scene_no, scene_id: c.scene_id,
  image_path: `${r.work_dir}/${c.image_path}`, prompt: `${c.visual_prompt}. Camera: ${(c.motion || 'gentle').replace('_', ' ')} motion.`,
  duration_s: r.clip_duration_s, aspect_ratio: j.format === 'short' ? '9:16' : '16:9' } }));
""")
w.if_("Planned?", "={{ !$json.out }}")
w.if_("Submit?", "={{ $json.phase === 'submit' }}")
w.call("Submit", CLIP, mode="each", onError="continueRegularOutput")
w.call("Poll", CLIP, mode="each", onError="continueRegularOutput")
w.code("Sort", r"""
// Pairs each request with its answer: open jobs, finished clips to store, scenes that fall back to image_motion.
const reqs = $('Plan').all().map(i => i.json), outs = $input.all().map(i => i.json);
const jobs = {}, store = [], fallback = [];
reqs.forEach((q, k) => {
  const o = outs[k] || {};
  if (q.phase === 'submit') {
    if (o.ok === true && o.result && o.result.job_id) jobs[q.scene_no] = o.result.job_id;
    else fallback.push({ scene_no: q.scene_no, reason: (o.error && o.error.code) || 'submit_failed' });
    return;
  }
  const st = o.ok === true && o.result ? o.result.status : 'failed';
  if (st === 'running') jobs[q.scene_no] = q.job_id;
  else if (st === 'done') store.push({ scene_no: q.scene_no, scene_id: q.scene_id, relative_path: q.output_path.split('/').slice(-2).join('/'),
    provider: o.provider, model: o.model, duration_ms: o.result.duration_ms, width: o.result.width, height: o.result.height });
  else fallback.push({ scene_no: q.scene_no, reason: (o.result && o.result.error && o.result.error.code) || (o.error && o.error.code) || 'clip_failed' });
});
return [{ json: { video_id: reqs[0].video_id, jobs, store, fallback } }];
""")
w.pg("Fall back", """
-- Scenes whose clip failed are animated from their image instead.
WITH i AS (SELECT $1::jsonb AS j)
UPDATE scenes s SET visual_type = 'image_motion'
  FROM i
 WHERE s.video_id = (j ->> 'video_id')::bigint AND s.visual_type = 'clip'
   AND s.scene_no IN (SELECT (x ->> 'scene_no')::int FROM jsonb_array_elements(j -> 'fallback') x)
RETURNING s.scene_no;""", alwaysOutputData=True)
w.code("Store list", r"""
const s = $('Sort').first().json, v = $('Validate input').first().json;
if (!s.store.length) return [{ json: { none: true } }];
return s.store.map(c => ({ json: { operation: 'store', channel_id: v.channel_id, video_id: v.video_id, asset_type: 'clip', relative_path: c.relative_path,
  scene_id: c.scene_id, provider: c.provider, model: c.model, duration_ms: c.duration_ms, width: c.width, height: c.height } }));
""")
w.if_("Any to store?", "={{ !$json.none }}")
w.call("Store", DRIVEFILE, mode="each", onError="continueRegularOutput")
w.code("Stored", ALL_OK)
w.if_("Stored?", "={{ !$json.out }}")
w.code("Finish", r"""
const s = $('Sort').first().json, assets = $json.assets || [];
const outputs = { stored: s.store.map(c => c.scene_no), fallback: s.fallback, pending: Object.keys(s.jobs).map(Number) };
if (outputs.pending.length) return [{ json: { out: { outcome: 'waiting', external_job_id: JSON.stringify({ jobs: s.jobs }),
  poll_after_seconds: Math.max($('Load').first().json.poll_seconds || 30, 10), error: null, assets, outputs } } }];
return [{ json: { out: { outcome: 'succeeded', error: null, assets, outputs } } }];
""")
tail(w, cap=False, step=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Submit?", "Output")
w.link("Submit?", "Submit", "Poll")
w.link("Submit", "Sort")
w.link("Poll", "Sort")
w.link("Sort", "Fall back")
w.link("Fall back", "Store list", "Normalize db error")
w.link("Store list", "Any to store?")
w.link("Any to store?", "Store", "Finish")
w.link("Store", "Stored")
w.link("Stored", "Stored?")
w.link("Stored?", "Finish", "Output")
w.link("Finish", "Output")
w.write("workflows/stage/stage-video-clips.json")
