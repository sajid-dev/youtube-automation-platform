"""Milestone 4 stages: voiceover, captions, thumbnail, metadata (T072-T076).
Run: .venv/bin/python scripts/wfgen/stages_m4c.py"""
from stage_common import (Wf, LLM, IMAGE, TTS, RENDERER, DRIVEFILE, ALL_OK, CAP_FAIL, FORMAT_JS, head, tail,
                          last_out, load_sql, store_files)

def reusable(stage):
    """The stage's latest result if it is newer than the last storyboard run: its inputs have not changed, so a redo
    (spec 028: a compliance fix) returns it instead of paying the provider again."""
    return (f"(SELECT s.outputs FROM stage_runs s WHERE s.video_id = v.id AND s.stage = '{stage}' AND s.status = 'succeeded' "
            "AND NOT s.outputs ? 'send_back_to' AND s.id > coalesce((SELECT max(x.id) FROM stage_runs x WHERE x.video_id = v.id "
            f"AND x.stage = 'storyboard' AND x.status = 'succeeded'), 0) ORDER BY s.id DESC LIMIT 1)")


REUSE_JS = "if (r.reuse) return [{ json: { out: { outcome: 'succeeded', error: null, assets: [], outputs: r.reuse } } }];\n"

NN = "const nn = (n) => String(n).padStart(2, '0');"


def store_each(w, list_node, success_node):
    """list_node outputs int-drive-file store items (already shaped); they are stored and checked."""
    w.call("Store", DRIVEFILE, mode="each", onError="continueRegularOutput")
    w.code("Stored", ALL_OK)
    w.if_("Stored?", "={{ !$json.out }}")
    w.link(list_node, "Store")
    w.link("Store", "Stored")
    w.link("Stored", "Stored?")
    w.link("Stored?", success_node, "Output")


# ================================================================================================ voiceover
DESC = ("Stage voiceover (FR-701-FR-704; T072). Stage contract in/out. One cap-tts call per scene (the channel's "
        "voice, previous/next scene text for continuity) writing audio/scene-NN.mp3 and its character alignment. If the "
        "total is outside settings.duration_range_s by at most 15 %, every scene is generated again once at the speed "
        "that brings it to 95 % of the maximum (or 105 % of the minimum), if that speed is inside "
        "settings.voice_speed_range; otherwise the script goes back to script_write with feedback {issues, "
        "word_target}. The scene files are joined and loudness-normalized by the renderer (POST /audio/concat -> "
        "voiceover.mp3, scene offsets), scenes.audio_duration_ms is set, and the scene audio (scene_audio), alignments "
        "(alignment) and voiceover.mp3 (voiceover) are stored. Outputs: duration_ms, scene_offsets_ms, "
        "scene_durations_ms, alignments, speed, passes. Mock: settings.mock_media.tts slow | very_slow for the length paths.")
w = Wf("StageVoiceover01", "stage-voiceover", DESC)
head(w, "voiceover")
w.pg("Load", load_sql(f"""video_work_dir(v.id) AS work_dir, c.voice, setting('duration_range_s') AS duration_range,
       setting('voice_speed_range') AS speed_range, {reusable('voiceover')} AS reuse,
       ({last_out('script_write')} ->> 'word_count')::int AS words,
       (SELECT coalesce(jsonb_agg(jsonb_build_object('scene_id', s.id, 'scene_no', s.scene_no, 'narration', s.narration) ORDER BY s.scene_no), '[]')
          FROM scenes s WHERE s.video_id = v.id) AS scenes"""), alwaysOutputData=True)
w.code("Plan", r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if (!r.scenes.length) return fail('storyboard_missing', 'the video has no scenes; storyboard must run first');
""" + REUSE_JS + r"""
return [{ json: { speed: 1, pass: 1 } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.code("Requests", NN + r"""
const load = $('Load').first().json, j = load.input, sc = load.scenes, speed = $json.speed, pass = $json.pass;
return sc.map((s, k) => ({ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, dry_run: j.dry_run,
  text: s.narration, voice: load.voice, speed, previous_text: k ? sc[k - 1].narration : null, next_text: sc[k + 1] ? sc[k + 1].narration : null,
  output_path: `${load.work_dir}/audio/scene-${nn(s.scene_no)}.mp3`, scene_no: s.scene_no, scene_id: s.scene_id, pass } }));
""")
w.call("Speak", TTS, mode="each", onError="continueRegularOutput")
w.code("Measure", r"""
// In range -> join. Out by <= 15 % on the first pass and a speed in range fixes it -> speak again. Else back to the script.
const reqs = $('Requests').all().map(i => i.json), outs = $input.all().map(i => i.json), load = $('Load').first().json, j = load.input;
const bad = outs.find(o => o.ok !== true);
if (bad) {
  const e = bad.error || { retryable: true, code: 'capability_failed', message: 'the voiceover returned no result' };
  const budget = /^budget_exceeded_|^pricing_missing$/.test(e.code || '');
  return [{ json: { out: { outcome: budget ? 'budget_blocked' : 'failed', error: { retryable: !budget && e.retryable !== false, code: e.code,
    message: String(e.message || '').slice(0, 500), provider: e.provider ?? null, http_status: e.http_status ?? null } } } }];
}
const total = outs.reduce((a, o) => a + o.result.duration_ms, 0), [min, max] = load.duration_range[j.format].map(x => x * 1000);
const pass = reqs[0].pass, speed = reqs[0].speed;
if (total >= min && total <= max) return [{ json: { next: 'join', total, speed, pass } }];
const long = total > max, target = long ? max * 0.95 : min * 1.05, dev = long ? (total - max) / max : (min - total) / min;
const newSpeed = Math.round(speed * total / target * 100) / 100, [lo, hi] = load.speed_range;
if (pass === 1 && dev <= 0.15 && newSpeed >= lo && newSpeed <= hi) return [{ json: { next: 'again', speed: newSpeed, pass: 2 } }];
const words = load.words || null, wordTarget = words ? Math.round(words * target / total) : null;
const reason = `the voiceover lasts ${(total / 1000).toFixed(1)} s at speed ${speed}; the format needs ${min / 1000}-${max / 1000} s`;
return [{ json: { out: { outcome: 'send_back', send_back_to: 'script_write', outputs: { total_ms: total, speed, passes: pass },
  feedback: { issues: [{ kind: 'length', detail: reason }], word_target: wordTarget, reason } } } }];
""")
w.if_("Again?", "={{ $json.next === 'again' }}")
w.if_("Join?", "={{ $json.next === 'join' }}")
w.code("Join input", r"""
const load = $('Load').first().json;
return [{ json: { operation: 'audio_concat', inputs: $('Speak').all().map(i => i.json.result.path), output_path: `${load.work_dir}/voiceover.mp3` } }];
""")
w.call("Join", RENDERER, onError="continueRegularOutput")
w.if_("Joined?", "={{ $json.ok === true }}")
w.pg("Durations", """
WITH i AS (SELECT $1::jsonb AS j)
UPDATE scenes s SET audio_duration_ms = (x ->> 'ms')::int
  FROM i, jsonb_array_elements(j -> 'scenes') x
 WHERE s.id = (x ->> 'scene_id')::bigint AND s.video_id = (j ->> 'video_id')::bigint
RETURNING s.id;""",
     replacement="={{ [ JSON.stringify({ video_id: $('Validate input').first().json.video_id, scenes: $('Requests').all().map((r, k) => ({ scene_id: r.json.scene_id, ms: $json.result.scene_durations_ms[k] })) }) ] }}")
w.code("Store list", NN + r"""
const v = $('Validate input').first().json, speak = $('Speak').all().map(i => i.json), reqs = $('Requests').all().map(i => i.json);
const join = $('Join').first().json.result, base = { operation: 'store', channel_id: v.channel_id, video_id: v.video_id };
const items = [];
reqs.forEach((q, k) => {
  const o = speak[k];
  items.push({ ...base, asset_type: 'scene_audio', relative_path: `audio/scene-${nn(q.scene_no)}.mp3`, scene_id: q.scene_id, duration_ms: join.scene_durations_ms[k], provider: o.provider, model: o.model });
  items.push({ ...base, asset_type: 'alignment', relative_path: `audio/scene-${nn(q.scene_no)}.alignment.json`, scene_id: q.scene_id, provider: o.provider, model: o.model });
});
items.push({ ...base, asset_type: 'voiceover', relative_path: 'voiceover.mp3', duration_ms: join.duration_ms, provider: speak[0].provider, model: speak[0].model });
return items.map(json => ({ json }));
""")
w.code("Succeeded", NN + r"""
const join = $('Join').first().json.result, m = $('Measure').first().json, reqs = $('Requests').all().map(i => i.json);
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $json.assets, outputs: { duration_ms: join.duration_ms, scene_offsets_ms: join.scene_offsets_ms,
  scene_durations_ms: join.scene_durations_ms, scene_nos: reqs.map(q => q.scene_no), alignments: reqs.map(q => `audio/scene-${nn(q.scene_no)}.alignment.json`),
  speed: reqs[0].speed, passes: reqs[0].pass, measured_ms: m.total } } } }];
""")
store_each(w, "Store list", "Succeeded")
tail(w, cap=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Requests", "Output")
w.link("Requests", "Speak")
w.link("Speak", "Measure")
w.link("Measure", "Again?")
w.link("Again?", "Requests", "Join?")
w.link("Join?", "Join input", "Output")
w.link("Join input", "Join")
w.link("Join", "Joined?")
w.link("Joined?", "Durations", "Step failed")
w.link("Durations", "Store list", "Normalize db error")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-voiceover.json")

# ================================================================================================ captions
DESC = ("Stage captions (FR-801-FR-804; T073). Stage contract in/out. Builds captions from the voiceover's per-scene "
        "alignments and scene offsets with the renderer (POST /captions; long_form: up to 2 lines of 42 characters and 7 "
        "s, shorts_burn_in: 1-3 words), clamped to the voiceover length. Fails (caption_timing, not retryable) when a "
        "scene's words overrun the next scene by more than settings.caption_tolerance_ms. Stores captions.srt, "
        "captions.vtt and captions.json, and for Shorts intermediate/captions.ass (burn-in subtitles).")
w = Wf("StageCaptions001", "stage-captions", DESC)
head(w, "captions")
w.pg("Load", load_sql(f"""video_work_dir(v.id) AS work_dir, (setting('caption_tolerance_ms') #>> '{{}}')::int AS tolerance_ms,
       {last_out('voiceover')} AS voiceover"""), alwaysOutputData=True)
w.code("Plan", r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
const vo = r.voiceover;
if (!vo || !Array.isArray(vo.alignments) || !vo.alignments.length) return fail('voiceover_missing', 'the video has no voiceover; voiceover must run first');
const short = r.input.format === 'short';
const req = { operation: 'captions', alignments: vo.alignments.map(a => `${r.work_dir}/${a}`), scene_offsets_ms: vo.scene_offsets_ms, output_dir: r.work_dir,
  style: short ? 'shorts_burn_in' : 'long_form', total_duration_ms: vo.duration_ms };
if (short) req.ass_path = `${r.work_dir}/intermediate/captions.ass`;
return [{ json: req }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Captions", RENDERER, onError="continueRegularOutput")
w.if_("Built?", "={{ $json.ok === true }}")
w.code("Store list", r"""
const c = $json.result, load = $('Load').first().json, v = $('Validate input').first().json;
if (c.max_offset_error_ms > load.tolerance_ms) return [{ json: { out: { outcome: 'failed', error: { retryable: false, code: 'caption_timing',
  message: `caption timing is off by ${c.max_offset_error_ms} ms (tolerance ${load.tolerance_ms} ms)`, provider: null, http_status: null } } } }];
const rel = (p) => p.slice(load.work_dir.length + 1), base = { operation: 'store', channel_id: v.channel_id, video_id: v.video_id };
const items = [{ ...base, asset_type: 'captions_srt', relative_path: rel(c.srt) }, { ...base, asset_type: 'captions_vtt', relative_path: rel(c.vtt) },
  { ...base, asset_type: 'captions_json', relative_path: rel(c.json), duration_ms: c.duration_ms }];
if (v.format === 'short' && c.ass) items.push({ ...base, asset_type: 'captions_ass', relative_path: rel(c.ass) });
return items.map(json => ({ json }));
""")
w.if_("Timing ok?", "={{ !$json.out }}")
w.code("Succeeded", r"""
const c = $('Captions').first().json.result;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $json.assets, outputs: { cue_count: c.cue_count, max_offset_error_ms: c.max_offset_error_ms,
  duration_ms: c.duration_ms, burn_in: !!c.ass } } } }];
""")
w.call("Store", DRIVEFILE, mode="each", onError="continueRegularOutput")
w.code("Stored", ALL_OK)
w.if_("Stored?", "={{ !$json.out }}")
tail(w, cap=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Captions", "Output")
w.link("Captions", "Built?")
w.link("Built?", "Store list", "Step failed")
w.link("Store list", "Timing ok?")
w.link("Timing ok?", "Store", "Output")
w.link("Store", "Stored")
w.link("Stored", "Stored?")
w.link("Stored?", "Succeeded", "Output")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-captions.json")

# ================================================================================================ thumbnail
DESC = ("Stage thumbnail (FR-901, FR-902; T074, T075). Stage contract in/out. cap-llm (route thumbnail, prompt "
        "thumbnail/text) proposes a short text (1-40 characters) and a background prompt; cap-image draws the 16:9 "
        "background (intermediate/thumbnail-background.png) in the storyboard's look; the renderer (POST /thumbnail) sets "
        "the text in the channel's branding colours (channels.branding.primary_color, accent_color) on a darkened band: "
        "thumbnail.png 1280x720 for every video, plus thumbnail-9x16.png 1080x1920 for Shorts. Both are stored (asset "
        "thumbnail). The channel's brand logo and font (Drive Brand/, int-brand-file) are used when it has them.")
w = Wf("StageThumbnail01", "stage-thumbnail", DESC)
head(w, "thumbnail")
w.pg("Load", load_sql(f"""t.title, t.summary, c.language, c.branding, video_work_dir(v.id) AS work_dir,
       setting('duration_range_s') AS duration_range, {last_out('storyboard')} AS storyboard,
       compliance_feedback(v.id, 'thumbnail') AS feedback,
       CASE WHEN compliance_feedback(v.id, 'thumbnail') IS NULL THEN {reusable('thumbnail')} END AS reuse, violation_lessons_text(c.id) AS lessons"""), alwaysOutputData=True)
w.code("Plan", FORMAT_JS + r"""
const r = $json;
if (!r.input) return [{ json: { out: { outcome: 'failed', error: { retryable: false, code: 'invalid_input', message: 'the video does not exist on this channel', provider: null, http_status: null } } } }];
if (r.reuse) return [{ json: { out: { outcome: 'succeeded', error: null, assets: [], outputs: r.reuse } } }];
const j = r.input, look = r.storyboard && r.storyboard.style ? r.storyboard.style.look : '';
return [{ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, route: 'thumbnail', dry_run: j.dry_run,
  prompt_name: 'thumbnail/text', variables: { format_label: fmtLabel(j.format, r.duration_range[j.format]), language: r.language,
    title: r.title || '', summary: r.summary || '', look: look || 'none', feedback: r.feedback || 'none', lessons: r.lessons } } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Text", LLM, onError="continueRegularOutput")
w.if_("Text ok?", "={{ $json.ok === true }}")
w.code("Background input", r"""
const t = ($json.result || {}).json || {}, load = $('Load').first().json, j = load.input;
let text = String(t.text || '').replace(/\s+/g, ' ').trim();
if (text.length > 40) text = text.slice(0, 40).replace(/\s+\S*$/, '') || text.slice(0, 40);
if (!text || !t.background_prompt) return [{ json: { out: { outcome: 'failed', error: { retryable: true, code: 'invalid_output', message: 'the thumbnail text or background prompt is missing', provider: $json.provider, http_status: null } } } }];
return [{ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, dry_run: j.dry_run, text, text_prompt_version: $json.prompt_version,
  prompt: `${t.background_prompt}. Leave the lower third calm for a headline. No text, letters or logos.`,
  style: load.storyboard && load.storyboard.style ? load.storyboard.style.look : '', aspect_ratio: '16:9', width: 1920, height: 1080,
  output_path: `${load.work_dir}/intermediate/thumbnail-background.png` } }];
""")
w.if_("Text valid?", "={{ !$json.out }}")
w.call("Background", IMAGE, onError="continueRegularOutput")
w.if_("Background ok?", "={{ $json.ok === true }}")
w.code("Compose list", r"""
const b = $('Background input').first().json, load = $('Load').first().json, br = load.branding || {};
const branding = {};
for (const k of ['primary_color', 'accent_color']) if (typeof br[k] === 'string' && /^#[0-9A-Fa-f]{6}$/.test(br[k])) branding[k] = br[k];
const brand = $('Brand ready').first().json;
for (const k of ['logo_path', 'font_path']) if (brand[k]) branding[k] = brand[k];
const sizes = [{ file: 'thumbnail.png', width: 1280, height: 720 }];
if (load.input.format === 'short') sizes.push({ file: 'thumbnail-9x16.png', width: 1080, height: 1920 });
return sizes.map(s => ({ json: { operation: 'thumbnail', background_path: b.output_path, text: b.text, output_path: `${load.work_dir}/${s.file}`,
  width: s.width, height: s.height, branding, relative_path: s.file } }));
""")
w.call("Compose", RENDERER, mode="each", onError="continueRegularOutput")
w.code("Brand input", r"""
const channel_id = $('Validate input').first().json.channel_id;
return ['logo', 'font'].map(kind => ({ json: { channel_id, kind } }));
""")
w.call("Brand files", "IntBrandFile0001", mode="each", onError="continueRegularOutput")
w.code("Brand ready", r"""
const outs = $input.all().map(i => i.json);
const bad = outs.find(o => o.ok !== true);
if (bad) { const e = bad.error || {};
  return [{ json: { out: { outcome: 'failed', error: { retryable: e.retryable !== false, code: e.code || 'brand_file_failed', message: String(e.message || 'a brand file could not be fetched').slice(0, 500), provider: e.provider ?? null, http_status: null } } } }]; }
const path = (kind) => (outs.find(o => o.kind === kind) || {}).path || null;
return [{ json: { logo_path: path('logo'), font_path: path('font') } }];
""")
w.if_("Brand ok?", "={{ !$json.out }}")
w.code("Composed", ALL_OK)
w.if_("Composed?", "={{ !$json.out }}")
w.code("Store list", r"""
const v = $('Validate input').first().json, g = $('Background').first().json;
return $('Compose list').all().map((c, k) => ({ json: { operation: 'store', channel_id: v.channel_id, video_id: v.video_id, asset_type: 'thumbnail',
  relative_path: c.json.relative_path, width: c.json.width, height: c.json.height, provider: g.provider, model: g.model,
  prompt_version: $('Background input').first().json.text_prompt_version } }));
""")
w.code("Succeeded", r"""
const b = $('Background input').first().json;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $json.assets, outputs: { text: b.text, files: $('Compose list').all().map(c => c.json.relative_path),
  prompt_version: b.text_prompt_version, branding_colors: Object.keys($('Compose list').first().json.branding).filter(k => k.endsWith('_color')),
  logo: !!$('Brand ready').first().json.logo_path, font: !!$('Brand ready').first().json.font_path } } } }];
""")
store_each(w, "Store list", "Succeeded")
tail(w)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Text", "Output")
w.link("Text", "Text ok?")
w.link("Text ok?", "Background input", "Cap failed")
w.link("Background input", "Text valid?")
w.link("Text valid?", "Background", "Output")
w.link("Background", "Background ok?")
w.link("Background ok?", "Brand input", "Cap failed")
w.link("Brand input", "Brand files")
w.link("Brand files", "Brand ready")
w.link("Brand ready", "Brand ok?")
w.link("Brand ok?", "Compose list", "Output")
w.link("Compose list", "Compose")
w.link("Compose", "Composed")
w.link("Composed", "Composed?")
w.link("Composed?", "Store list", "Output")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-thumbnail.json")

# ================================================================================================ metadata
DESC = ("Stage metadata (FR-903-FR-905; T076). Stage contract in/out. cap-llm (route metadata, prompt metadata/write) "
        "proposes title, description, tags, hashtags and category from the checked script; the stage enforces YouTube's "
        "limits (title <= 100 characters, description <= 5000 with the research source credits appended, tags <= 500 "
        "characters counted as YouTube does), adds #Shorts for Shorts, copies made_for_kids from the channel, sets "
        "default_language and contains_synthetic_media true (final value at approval). Writes metadata.json "
        "(contracts/artifacts.md), stores it (asset metadata) and sets videos.title. Outputs list what was trimmed.")
w = Wf("StageMetadata001", "stage-metadata", DESC)
head(w, "metadata")
w.pg("Load", load_sql(f"""t.title, t.summary, c.display_name, c.language, c.made_for_kids, video_work_dir(v.id) AS work_dir,
       setting('duration_range_s') AS duration_range, {last_out('script_write')} ->> 'spoken_text' AS spoken_text,
       {last_out('research')} -> 'sources' AS sources, compliance_feedback(v.id, 'metadata') AS feedback,
       setting('compliance_blocked_domains') AS blocked, violation_lessons_text(c.id) AS lessons"""), alwaysOutputData=True)
w.code("Plan", FORMAT_JS + r"""
const r = $json;
const fail = (code, message) => [{ json: { out: { outcome: 'failed', error: { retryable: false, code, message, provider: null, http_status: null } } } }];
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
if (!r.spoken_text) return fail('script_missing', 'the video has no checked script');
const j = r.input;
return [{ json: { channel_id: j.channel_id, video_id: j.video_id, stage_run_id: j.stage_run_id, route: 'metadata', dry_run: j.dry_run,
  prompt_name: 'metadata/write', variables: { format_label: fmtLabel(j.format, r.duration_range[j.format]), channel_name: r.display_name,
    language: r.language, title: r.title || '', summary: r.summary || '', script_text: r.spoken_text, feedback: r.feedback || 'none', lessons: r.lessons } } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Write", LLM, onError="continueRegularOutput")
w.if_("Write ok?", "={{ $json.ok === true }}")
w.code("Build", r"""
const m = ($json.result || {}).json || {}, load = $('Load').first().json, v = $('Validate input').first().json, trimmed = [];
const clean = (s) => String(s || '').replace(/[<>]/g, '').trim();
const cut = (s, n) => { if (s.length <= n) return s; const t = s.slice(0, n - 1), sp = t.lastIndexOf(' '); return (sp > n * 0.6 ? t.slice(0, sp) : t).trimEnd() + '…'; };
let title = clean(m.title).replace(/\s+/g, ' ');
if (!title) return [{ json: { out: { outcome: 'failed', error: { retryable: true, code: 'invalid_output', message: 'the metadata has no title', provider: $json.provider, http_status: null } } } }];
if (title.length > 100) { title = cut(title, 100); trimmed.push('title'); }
// A source on a blocked domain is not linked (spec 028): the compliance check would refuse the description.
const host = (u) => (String(u).match(/^https?:\/\/(?:[^\/?#]*@)?([^\/?#:]+)/i) || [])[1]?.toLowerCase().replace(/\.$/, '') || '';
const linked = (load.sources || []).filter(s => !(load.blocked || []).some(d => host(s.url) === d || host(s.url).endsWith('.' + d)));
const credits = '\n\nSources:\n' + linked.map(s => `- ${s.title}: ${s.url}`).join('\n');
let desc = clean(m.description);
if (desc.length + credits.length > 5000) { desc = cut(desc, 5000 - credits.length); trimmed.push('description'); }
// YouTube counts tag characters plus a comma between tags, and two quotes around a tag with a space.
const tagLen = (ts) => ts.reduce((a, t) => a + t.length + (t.includes(' ') ? 2 : 0), 0) + Math.max(ts.length - 1, 0);
let tags = [...new Set((m.tags || []).map(t => clean(t).replace(/^#/, '').replace(/,/g, ' ').trim()).filter(t => t && t.length <= 100))];
const before = tags.length;
while (tags.length && tagLen(tags) > 500) tags.pop();
if (tags.length < before) trimmed.push('tags');
let hashtags = [...new Set((m.hashtags || []).map(h => '#' + clean(h).replace(/^#+/, '').replace(/\s+/g, '')).filter(h => h.length > 1))];
if (v.format === 'short' && !hashtags.some(h => h.toLowerCase() === '#shorts')) hashtags.unshift('#Shorts');
hashtags = hashtags.slice(0, 15);
const meta = { schema_version: 1, title, description: desc + credits, tags, hashtags, category_id: String(m.category_id || '27'),
  default_language: load.language, made_for_kids: load.made_for_kids, contains_synthetic_media: true };
return [{ json: { path: `${load.work_dir}/metadata.json`, json: meta, asset_type: 'metadata', relative_path: 'metadata.json',
  prompt_version: $json.prompt_version, provider: $json.provider, model: $json.model, trimmed } }];
""")
w.if_("Built?", "={{ !$json.out }}")
w.pg("Set title", "UPDATE videos SET title = $2 WHERE id = $1::bigint RETURNING id;",
     replacement="={{ [ String($('Validate input').first().json.video_id), $('Build').first().json.json.title ] }}")
w.code("Succeeded", r"""
const b = $('Build').first().json;
return [{ json: { out: { outcome: 'succeeded', error: null, assets: $('Stored').first().json.assets, outputs: { title: b.json.title,
  description_chars: b.json.description.length, tag_count: b.json.tags.length, hashtags: b.json.hashtags, category_id: b.json.category_id,
  trimmed: b.trimmed, prompt_version: b.prompt_version } } } }];
""")
store_files(w, "", "Build", "Set title")
tail(w)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Write", "Output")
w.link("Write", "Write ok?")
w.link("Write ok?", "Build", "Cap failed")
w.link("Build", "Built?")
w.link("Built?", "Write files", "Output")
w.link("Set title", "Succeeded", "Normalize db error")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-metadata.json")
