"""ElevenLabs images and clips (operator request 2026-12-07): int-elevenlabs-flows, the one workflow that calls the
ElevenLabs image and video API for cap-image and cap-video-clip, and test-elevenlabs-mock, a stand-in for that API
in the test stack. Run: .venv/bin/python scripts/wfgen/elevenlabs_flows.py"""
from wfgen import Wf

ELEVENLABS = {"id": "ElevenLabsCred01", "name": "elevenlabs-api"}
# The test stack's stand-in (test-elevenlabs-mock) is the only other address a configuration may name.
MOCK_BASE = "http://localhost:5678/webhook/test-elevenlabs"

# ---- int-elevenlabs-flows -------------------------------------------------------------------------
w = Wf("IntElevenFlows01", "int-elevenlabs-flows",
       "ElevenLabs image and video generation (Flows API, Pro plan or above) for cap-image and cap-video-clip; "
       "credential elevenlabs-api (Header Auth xi-api-key, needs image and video access as well as text to speech). "
       "Input {operation: submit | status, kind: image | video, base_url? (default https://api.elevenlabs.io; a "
       "regional api.*.elevenlabs.io host, or the test stack's " + MOCK_BASE + "), body (submit: the "
       "request with model_id, prompt, aspect_ratio ...), image_path? (submit: a file under /work sent as start_frame, "
       "inline base64), id (status)}. submit: POST /v1/flows/<kind> -> {ok: true, id, status}. status: GET "
       "/v1/flows/<kind>/<id> -> {ok: true, state: running | done | failed, content_url, image_url | video_url, "
       "content_mime_type, error}; a status request that fails with a timeout, 429 or 5xx is state running (ask again "
       "later), any other failure state failed. A failed generation maps failure_reason moderated to provider_refused, "
       "invalid_parameters to provider_error, others to provider_failed (timeout, model_error and internal_error "
       "retryable). ElevenLabs charges nothing for a failed generation. Errors {retryable, code, message, provider: "
       "elevenlabs, http_status}. The live API has not been called from this installation.",
       error_workflow=False)
w.start()
w.code("Check input", r"""
const j = $json;
const fail = (code, message) => [{ json: { route: 0, op: j.operation, error: { retryable: false, code, message, provider: 'elevenlabs', http_status: null } } }];
const base = String(j.base_url || 'https://api.elevenlabs.io').replace(/\/+$/, '');
if (!/^https:\/\/api(\.[a-z]+)*\.elevenlabs\.io$/.test(base) && base !== '""" + MOCK_BASE + r"""') return fail('invalid_input', 'base_url must be an ElevenLabs API host');
if (!['image', 'video'].includes(j.kind)) return fail('invalid_input', 'kind must be image or video');
if (j.operation === 'status') {
  if (typeof j.id !== 'string' || !/^[A-Za-z0-9._:-]{1,200}$/.test(j.id)) return fail('invalid_input', 'id is not a generation ID');
  return [{ json: { route: 3, op: 'status', kind: j.kind, url: `${base}/v1/flows/${j.kind}/${encodeURIComponent(j.id)}` } }];
}
if (j.operation !== 'submit') return fail('invalid_input', 'operation must be submit or status');
if (!j.body || typeof j.body !== 'object' || typeof j.body.model_id !== 'string' || !j.body.model_id) return fail('invalid_input', 'body.model_id is required');
const out = { op: 'submit', kind: j.kind, url: `${base}/v1/flows/${j.kind}`, body: j.body };
if (j.image_path === undefined || j.image_path === null) return [{ json: { ...out, route: 2 } }];
if (typeof j.image_path !== 'string' || !/^\/work\/[A-Za-z0-9._\/-]+$/.test(j.image_path) || /(^|\/)\.\.?(\/|$)/.test(j.image_path)) return fail('invalid_path', 'image_path must be a file under /work/');
return [{ json: { ...out, route: 1, image_path: j.image_path } }];""")
w.switch("Route", 4, "={{ $json.route }}")
w.read_file("Read image", "={{ $json.image_path }}", onError="continueErrorOutput")
w.code("Encode image", r"""
// The start frame goes inline (at most 25 MB decoded); ElevenLabs keeps it only for this generation.
const c = $('Check input').first().json;
const buf = await this.helpers.getBinaryDataBuffer(0, 'data');
const mime = /\.jpe?g$/i.test(c.image_path) ? 'image/jpeg' : 'image/png';
return [{ json: { body: { ...c.body, start_frame: { type: 'inline_base64', content_base64: buf.toString('base64'), mime_type: mime } } } }];""")
w.http("Submit", "POST", "={{ $('Check input').first().json.url }}", ELEVENLABS, body="={{ JSON.stringify($json.body) }}",
       onError="continueErrorOutput")
w.nodes[-1]["parameters"]["options"]["timeout"] = 60000
w.code("Submitted", r"""
const r = $json;
if (typeof r.id !== 'string' || !r.id) return [{ json: { ok: false, error: { retryable: true, code: 'invalid_output', message: 'ElevenLabs returned no generation ID', provider: 'elevenlabs', http_status: 200 } } }];
return [{ json: { ok: true, id: r.id, status: r.status || 'pending' } }];""")
w.http("Status", "GET", "={{ $json.url }}", ELEVENLABS, onError="continueErrorOutput")
w.code("State", r"""
const r = $json, kind = $('Check input').first().json.kind;
const err = (retryable, code, message) => ({ retryable, code, message: String(message || code).slice(0, 500), provider: 'elevenlabs', http_status: 200 });
if (r.status === 'pending' || r.status === 'generating') return [{ json: { ok: true, state: 'running', id: r.id, error: null } }];
if (r.status === 'completed') {
  if (!r.content_url) return [{ json: { ok: true, state: 'failed', error: err(true, 'invalid_output', 'the generation has no file') } }];
  return [{ json: { ok: true, state: 'done', id: r.id, content_url: r.content_url, content_mime_type: r.content_mime_type || null,
    [kind === 'image' ? 'image_url' : 'video_url']: r.content_url, error: null } }];
}
if (r.status === 'failed') {
  const why = r.failure_reason || 'model_error';
  const code = why === 'moderated' ? 'provider_refused' : why === 'invalid_parameters' ? 'provider_error' : 'provider_failed';
  return [{ json: { ok: true, state: 'failed', error: err(['timeout', 'model_error', 'internal_error'].includes(why), code, `${why}: ${r.error_message || 'the generation failed'}`) } }];
}
return [{ json: { ok: true, state: 'failed', error: err(true, 'invalid_output', `unknown generation status ${r.status}`) } }];""")
w.code("HTTP error", r"""
const e = $json.error || {};
const text = String(e.message || e.description || JSON.stringify(e));
const status = Number(e.httpCode || e.status || (text.match(/\b(4\d\d|5\d\d)\b/) || [])[1]) || null;
const retryable = status === null || status === 429 || status >= 500;
const code = status === null ? 'provider_timeout' : status === 429 ? 'provider_rate_limited' : status === 401 || status === 403 ? 'auth_failed'
  : status === 422 && /moderat|safety|policy/i.test(text) ? 'provider_refused' : status >= 500 ? 'provider_unavailable' : 'provider_error';
const error = { retryable: code !== 'provider_refused' && retryable, code, message: text.slice(0, 500), provider: 'elevenlabs', http_status: status };
// A status request that failed is not a failed generation: a passing problem is asked about again later.
if ($('Check input').first().json.op === 'status') return [{ json: { ok: true, state: retryable ? 'running' : 'failed', error } }];
return [{ json: { ok: false, error } }];""")
w.code("Return error", r"""
const j = $json;
const error = j.error && j.error.code ? j.error : { retryable: true, code: 'missing_input', message: 'the start image could not be read', provider: null, http_status: null };
let op = null;
try { op = $('Check input').first().json.op; } catch (e) { op = null; }
return [{ json: op === 'status' ? { ok: true, state: 'failed', error } : { ok: false, error } }];""")
w.link("Start", "Check input")
w.link("Check input", "Route")
w.link("Route", "Return error", "Read image", "Submit", "Status")
w.link("Read image", "Encode image", "Return error")
w.link("Encode image", "Submit")
w.link("Submit", "Submitted", "HTTP error")
w.link("Status", "State", "HTTP error")
w.write("workflows/int/int-elevenlabs-flows.json")

# ---- test-elevenlabs-mock -------------------------------------------------------------------------
t = Wf("TestElevenMock01", "test-elevenlabs-mock",
       "TEST STACK ONLY. A stand-in for the ElevenLabs image and video API at " + MOCK_BASE + " (a provider "
       "configuration's params.base_url): POST /v1/flows/<kind> checks the request the way the tests need it "
       "(model_id, prompt, aspect_ratio 9:16 or 16:9; video: duration_secs 4, 6 or 8, generate_audio false, an inline "
       "base64 start_frame) and answers {id, status: pending}, or 422 with detail; GET /v1/flows/<kind>/<id> answers "
       "completed with a content_url on this mock, or generating when the prompt held el:pending, or failed "
       "(moderated) when it held el:moderated; GET /files/<kind>-<9x16|16x9> serves fixtures/image/provider-*.jpg "
       "(an aspect-ratio provider's own size, JPEG) or fixtures/video_clip/*.mp4. Never imported into production "
       "(scripts/import-workflows.sh skips test/).", error_workflow=False)


def hook(name, method, path):
    t.add(name, "n8n-nodes-base.webhook", 2,
          {"httpMethod": method, "options": {}, "path": path, "responseMode": "responseNode"},
          webhookId="test-elevenlabs")


def respond(name, kind="json"):
    p = {"options": {"responseCode": "={{ $json.code || 200 }}"}, "respondWith": "json", "responseBody": "={{ JSON.stringify($json.answer) }}"}
    if kind == "binary":
        p = {"options": {}, "respondWith": "binary"}
    t.add(name, "n8n-nodes-base.respondToWebhook", 1.1, p)


hook("Create", "POST", "v1/flows/:kind")
t.code("Create answer", r"""
const kind = $json.params.kind, b = $json.body || {};
const bad = (msg) => [{ json: { code: 422, answer: { detail: [{ loc: ['body'], msg, type: 'value_error' }] } } }];
if (!['image', 'video'].includes(kind)) return [{ json: { code: 404, answer: { detail: 'Not Found' } } }];
if (typeof b.model_id !== 'string' || !b.model_id) return bad('model_id is required');
if (typeof b.prompt !== 'string' || !b.prompt) return bad('prompt is required');
if (!['9:16', '16:9'].includes(b.aspect_ratio)) return bad('aspect_ratio must be 9:16 or 16:9 here');
if (kind === 'video') {
  if (![4, 6, 8].includes(b.duration_secs)) return bad('duration_secs must be 4, 6 or 8');
  if (b.generate_audio !== false) return bad('the mock expects generate_audio false');
  const f = b.start_frame || {};
  if (f.type !== 'inline_base64' || !f.content_base64 || !['image/png', 'image/jpeg'].includes(f.mime_type)) return bad('start_frame must be an inline base64 PNG or JPEG');
}
if (/el:error500/.test(b.prompt)) return [{ json: { code: 500, answer: { detail: 'mock server error' } } }];
const variant = /el:moderated/.test(b.prompt) ? 'moderated' : /el:pending/.test(b.prompt) ? 'pending' : 'done';
const id = `${kind}.${variant}.${b.aspect_ratio.replace(':', 'x')}.${kind === 'video' ? b.duration_secs : 0}`;
return [{ json: { code: 200, answer: { id, status: 'pending' } } }];""")
respond("Answer create")
hook("Get", "GET", "v1/flows/:kind/:id")
t.code("Status answer", r"""
const [kind, variant, aspect] = String($json.params.id || '').split('.');
const id = $json.params.id;
if (!['image', 'video'].includes(kind) || kind !== $json.params.kind) return [{ json: { code: 404, answer: { detail: 'generation not found' } } }];
if (variant === 'pending') return [{ json: { code: 200, answer: { status: 'generating', id } } }];
if (variant === 'moderated') return [{ json: { code: 200, answer: { status: 'failed', id, error_message: 'The prompt was blocked by moderation', failure_reason: 'moderated' } } }];
return [{ json: { code: 200, answer: { status: 'completed', id, content_mime_type: kind === 'image' ? 'image/jpeg' : 'video/mp4',
  content_url: `""" + MOCK_BASE + r"""/files/${kind}-${aspect}` } } }];""")
respond("Answer status")
hook("File", "GET", "files/:name")
t.code("File path", r"""
const m = String($json.params.name || '').match(/^(image|video)-(9x16|16x9)$/);
if (!m) return [{ json: { path: '/data/fixtures/none' } }];
return [{ json: { path: m[1] === 'image' ? `/data/fixtures/image/provider-${m[2]}.jpg` : `/data/fixtures/video_clip/${m[2]}.mp4` } }];""")
t.read_file("Read file", "={{ $json.path }}")
respond("Send file", "binary")
t.link("Create", "Create answer")
t.link("Create answer", "Answer create")
t.link("Get", "Status answer")
t.link("Status answer", "Answer status")
t.link("File", "File path")
t.link("File path", "Read file")
t.link("Read file", "Send file")
t.write("workflows/test/test-elevenlabs-mock.json")
