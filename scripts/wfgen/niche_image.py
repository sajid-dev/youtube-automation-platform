"""The image of an approved niche (spec 027): main-niche-image.
Run: .venv/bin/python scripts/wfgen/niche_image.py"""
from wfgen import Wf

CAP_IMAGE = "CapImage00000001"
INT_PROMPT = "IntPrompt0000001"

w = Wf("MainNicheImage01", "main-niche-image",
       "The image of one approved niche (spec 027, FR-2705). Started without waiting by ui-review-decision after a niche "
       "approval or the web action generate_niche_image, after start_niche_image() checked the niche and logged "
       "niche_image_started. Input {niche_id, run_key, dry_run?}. Output {ok, niche_id, image_path, error}. cap-image for "
       "channel _global (prompt niche/image, 16:9, 1280x720) writes /work/niches/<id>.png; sets niches.image_path and "
       "logs niche_image_created; any failure is logged as niche_image_failed and leaves the approval as it is.")
w.start()
w.pg("Load", """
WITH i AS (SELECT $1::jsonb AS j)
SELECT i.j AS input, n.id AS niche_id, n.name, n.status::text AS status, n.image_path,
       (SELECT id FROM channels WHERE slug = '_global') AS global_id
  FROM i LEFT JOIN niches n ON n.id = (i.j ->> 'niche_id')::bigint;""")
w.code("Plan", r"""
const b = $json, j = b.input || {};
const stop = (code, message) => [{ json: { stop: { retryable: false, code, message } } }];
if (!b.niche_id) return stop('invalid_input', `no niche with ID ${j.niche_id}`);
if (b.status !== 'approved') return stop('not_approved', `the niche is ${b.status}`);
if (b.image_path) return stop('image_exists', 'the niche already has an image');
return [{ json: { name: 'niche/image', variables: { niche: b.name } } }];""")
w.if_("Plan ok?", "={{ $json.stop === undefined }}")
w.call("Prompt", INT_PROMPT, onError="continueRegularOutput")
w.if_("Prompt ok?", "={{ $json.ok === true }}")
w.code("Image input", r"""
const b = $('Load').first().json, j = b.input;
return [{ json: { channel_id: Number(b.global_id), video_id: null, stage_run_id: null, run_key: j.run_key || null,
  step: 'niche/image', dry_run: !!j.dry_run, prompt: String($json.text).slice(0, 2000), aspect_ratio: '16:9',
  width: 1280, height: 720, output_path: `/work/niches/${Number(b.niche_id)}.png` } }];""")
w.call("Draw", CAP_IMAGE, onError="continueRegularOutput")
w.if_("Draw ok?", "={{ $json.ok === true }}")
w.pg("Save", """
WITH i AS (SELECT $1::jsonb AS j),
u AS (UPDATE niches n SET image_path = j ->> 'path' FROM i WHERE n.id = (j ->> 'niche_id')::bigint RETURNING n.id)
SELECT log_event('info', 'niche_image_created', NULL, NULL, NULL, format('Image made for niche %s', j ->> 'niche_id'),
                 jsonb_build_object('run_key', j ->> 'run_key', 'niche_id', (j ->> 'niche_id')::bigint,
                                    'cost_usd', (j ->> 'cost_usd')::numeric)) AS event_id
  FROM i, u;""",
     replacement="={{ [ JSON.stringify({ niche_id: $('Load').first().json.niche_id, run_key: $('Load').first().json.input.run_key, "
                 "path: $json.result.path, cost_usd: Number(($json.cost || {}).actual_usd || 0) }) ] }}")
w.code("Result", r"""
const b = $('Load').first().json;
return [{ json: { ok: true, niche_id: b.niche_id, image_path: $('Draw').first().json.result.path, error: null } }];""")
w.db_error()
w.code("Failure", r"""
// Every failure after the start event is logged as niche_image_failed; the niche page shows it.
const j = $json, e = j.stop || j.error || { retryable: true, code: 'image_failed', message: 'the image request failed' };
let input = {};
try { input = $('Start').first().json || {}; } catch (x) { input = {}; }
return [{ json: { niche_id: Number(input.niche_id) || null, run_key: input.run_key || null,
  error: { retryable: !!e.retryable, code: e.code, message: String(e.message || '').slice(0, 500), provider: e.provider || null, http_status: e.http_status ?? null } } }];""")
w.pg("Log failed", """
SELECT log_event('error', 'niche_image_failed', NULL, NULL, NULL,
                 format('Image for niche %s failed: %s', j ->> 'niche_id', j #>> '{error,message}'),
                 jsonb_build_object('run_key', j ->> 'run_key', 'niche_id', (j ->> 'niche_id')::bigint, 'error', j -> 'error')) AS event_id
  FROM (SELECT $1::jsonb AS j) i;""")
w.code("Failed result", r"""
const f = $('Failure').first().json;
return [{ json: { ok: false, niche_id: f.niche_id, image_path: null, error: f.error } }];""")

w.link("Start", "Load")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Plan ok?")
w.link("Plan ok?", "Prompt", "Failure")
w.link("Prompt", "Prompt ok?")
w.link("Prompt ok?", "Image input", "Failure")
w.link("Image input", "Draw")
w.link("Draw", "Draw ok?")
w.link("Draw ok?", "Save", "Failure")
w.link("Save", "Result", "Normalize db error")
w.link("Normalize db error", "Failure")
w.link("Failure", "Log failed")
w.link("Log failed", "Failed result", "Failed result")
w.write("workflows/main/main-niche-image.json")
