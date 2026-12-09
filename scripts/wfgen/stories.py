"""The Stories page's webhook: create, approve, send back or reject stories (FR-1722-FR-1726).
Run: .venv/bin/python scripts/wfgen/stories.py"""
import uuid

from wfgen import Wf, actor_from

w = Wf("UiStories0000001", "ui-stories",
       "Story approval from the web application (FR-1722-FR-1726; contracts/review-webhooks.md). Webhook POST "
       "/webhook/ui/stories with Header Auth credential web-api-auth; JSON {action: create_stories, channel_id, short, "
       "long} (1-10 stories), {action: approve_story, video_id}, {action: request_story_changes, video_id, notes} or "
       "{action: reject_story, video_id, reason}. story_action() makes the change in one transaction and stamps the "
       "signed-in web account (X-Ytauto-Actor) on its events (FR-1720). Production of an approved or sent-back story "
       "is picked up by main-production-tick. 200 {ok, message, video_ids}.")
w.add("Stories", "n8n-nodes-base.webhook", 2,
      {"authentication": "headerAuth", "httpMethod": "POST", "options": {}, "path": "ui/stories", "responseMode": "responseNode"},
      credentials={"httpHeaderAuth": {"id": "WebApiAuthCred01", "name": "web-api-auth"}},
      webhookId=str(uuid.uuid5(w.ns, "webhook/ui/stories")))
w.code("Check body", r"""
const b = $json.body;
const answer = (message) => [{ json: { route: 'answer', http_status: 400, body: { ok: false, retryable: false, code: 'invalid_input', message } } }];
if (b === null || typeof b !== 'object' || Array.isArray(b)) return answer('The body must be a JSON object.');
const ALLOWED = { create_stories: ['action', 'channel_id', 'short', 'long'], approve_story: ['action', 'video_id'],
  request_story_changes: ['action', 'video_id', 'notes'], reject_story: ['action', 'video_id', 'reason'] };
const allowed = ALLOWED[b.action];
if (!allowed) return answer('Unknown action.');
const extra = Object.keys(b).filter(k => !allowed.includes(k));
if (extra.length) return answer(`Unexpected field: ${extra[0]}.`);
const id = b.action === 'create_stories' ? b.channel_id : b.video_id;
if (!Number.isSafeInteger(id) || id < 1) return answer('The ID must be a positive integer.');
for (const k of ['short', 'long']) if (b[k] !== undefined && !(Number.isSafeInteger(b[k]) && b[k] >= 0 && b[k] <= 10)) return answer(`${k} must be 0 to 10.`);
for (const k of ['notes', 'reason']) if (b[k] !== undefined && (typeof b[k] !== 'string' || b[k].length > 2000)) return answer(`${k} must be text of at most 2000 characters.`);
return [{ json: { route: 'apply', request: b } }];
""")
w.if_("Valid?", "={{ $json.route === 'apply' }}")
w.pg("Apply", """
-- The whole change in one transaction (story_action).
SELECT x.r -> 'refuse' AS refuse, x.r ->> 'message' AS message, x.r -> 'video_ids' AS video_ids
  FROM (SELECT story_action($1::jsonb) AS r) x;""",
     replacement="={{ [ JSON.stringify($json.request) ] }}", actor=actor_from("Stories"))
w.code("Answer", r"""
const r = $input.first().json;
if (r.refuse) return [{ json: { http_status: r.refuse[0], body: { ok: false, retryable: false, code: r.refuse[1], message: r.refuse[2] } } }];
return [{ json: { http_status: 200, body: { ok: true, message: r.message, video_ids: r.video_ids || [] } } }];
""")
w.code("Error answer", r"""
return [{ json: { http_status: 503, body: { ok: false, retryable: true, code: 'database_unavailable',
  message: 'The database did not complete the change. Nothing was saved; try again.' } } }];
""")
w.add("Respond", "n8n-nodes-base.respondToWebhook", 1.1,
      {"options": {"responseCode": "={{ $json.http_status }}"}, "respondWith": "json", "responseBody": "={{ $json.body }}"})
w.link("Stories", "Check body")
w.link("Check body", "Valid?")
w.link("Valid?", "Apply", "Respond")
w.link("Apply", "Answer", "Error answer")
w.link("Answer", "Respond")
w.link("Error answer", "Respond")
w.write("workflows/ui/ui-stories.json")
