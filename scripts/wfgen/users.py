"""Web application accounts: the ui-users webhook (FR-1719; plan D13).
Run: .venv/bin/python scripts/wfgen/users.py"""
import uuid

from wfgen import Wf, actor_from

w = Wf("UiUsers000000001", "ui-users",
       "Web application accounts (FR-1719; plan D13; contracts/review-webhooks.md). Webhook POST /webhook/ui/users with "
       "Header Auth credential web-api-auth; JSON {kind: sign_up, username, display_name, password_hash} from the sign-up "
       "page, {kind: update, user_id, permissions?, status?, display_name?} from the Operator's Users page, or {kind: "
       "profile, account, display_name, first_name, last_name, date_of_birth, phone, address_line1, address_line2, city, "
       "region, postal_code, country} from an account's own Profile page (FR-1721; account comes from the web session). "
       "web_user_sign_up() creates a viewer (no permissions; 201, or 409 username_taken); web_user_update() sets the "
       "tasks an account may carry out and whether it is active, recording old and new values in web_user_changed; "
       "web_profile_update() replaces the account's profile (the username cannot change), logging web_profile_changed "
       "with the names of the changed fields only. The signed-in web account (X-Ytauto-Actor) is stamped on the events "
       "(FR-1720). "
       "The web application hashes the password with scrypt; no password reaches n8n. No execution data is kept: "
       "n8n deletes each execution when it ends (pruned within about an hour).",
       settings={"saveDataSuccessExecution": "none", "saveDataErrorExecution": "none", "saveManualExecutions": False})
w.add("Users", "n8n-nodes-base.webhook", 2,
      {"authentication": "headerAuth", "httpMethod": "POST", "options": {}, "path": "ui/users", "responseMode": "responseNode"},
      credentials={"httpHeaderAuth": {"id": "WebApiAuthCred01", "name": "web-api-auth"}},
      webhookId=str(uuid.uuid5(w.ns, "webhook/ui/users")))
w.code("Check body", r"""
const b = $json.body;
const answer = (message) => [{ json: { route: 'answer', http_status: 400, body: { ok: false, retryable: false, code: 'invalid_input', message } } }];
if (b === null || typeof b !== 'object' || Array.isArray(b)) return answer('The body must be a JSON object.');
const PROFILE = ['display_name', 'first_name', 'last_name', 'date_of_birth', 'phone', 'address_line1', 'address_line2', 'city', 'region', 'postal_code', 'country'];
const allowed = { sign_up: ['kind', 'username', 'display_name', 'password_hash'], update: ['kind', 'user_id', 'permissions', 'status', 'display_name'],
  profile: ['kind', 'account', ...PROFILE] }[b.kind];
if (!allowed) return answer('kind must be sign_up, update or profile.');
const extra = Object.keys(b).filter(k => !allowed.includes(k));
if (extra.length) return answer(`Unexpected field: ${extra[0]}.`);
if (b.kind === 'sign_up') {
  for (const k of ['username', 'display_name', 'password_hash']) if (typeof b[k] !== 'string' || !b[k]) return answer(`${k} is required.`);
  if (!/^scrypt:/.test(b.password_hash)) return answer('password_hash must be an scrypt hash.');
} else if (b.kind === 'profile') {
  if (typeof b.account !== 'string' || !/^(operator|user:[1-9][0-9]{0,17})$/.test(b.account)) return answer('account is not valid.');
  const notText = PROFILE.find(k => b[k] !== undefined && b[k] !== null && (typeof b[k] !== 'string' || b[k].length > 200));
  if (notText) return answer(`${notText} must be text of at most 200 characters.`);
} else {
  if (!Number.isSafeInteger(b.user_id) || b.user_id < 1) return answer('user_id must be a positive integer.');
  if (b.permissions !== undefined && (!Array.isArray(b.permissions) || b.permissions.some(p => typeof p !== 'string'))) return answer('permissions must be a list of names.');
  if (b.status !== undefined && !['active', 'disabled'].includes(b.status)) return answer('status must be active or disabled.');
  if (b.permissions === undefined && b.status === undefined && b.display_name === undefined) return answer('Nothing to change.');
}
return [{ json: { route: 'apply', payload: b } }];
""")
w.if_("Valid?", "={{ $json.route === 'apply' }}")
w.pg("Apply", """
-- One function call in one transaction: web_user_sign_up(), web_user_update() or web_profile_update().
SELECT CASE $1::jsonb ->> 'kind' WHEN 'sign_up' THEN web_user_sign_up($1::jsonb)
                                 WHEN 'profile' THEN web_profile_update($1::jsonb)
                                 ELSE web_user_update($1::jsonb) END AS r;""",
     replacement="={{ [ JSON.stringify({ ...$json.payload, execution_id: String($execution.id) }) ] }}", actor=actor_from("Users"))
w.code("Answer", r"""
const r = $input.first().json.r;
return [{ json: { http_status: r.http_status, body: r.body } }];
""")
w.code("Error answer", r"""
return [{ json: { http_status: 503, body: { ok: false, retryable: true, code: 'database_unavailable',
  message: 'The database did not complete the change. Nothing was saved; try again.' } } }];
""")
w.add("Respond", "n8n-nodes-base.respondToWebhook", 1.1,
      {"options": {"responseCode": "={{ $json.http_status }}"}, "respondWith": "json", "responseBody": "={{ $json.body }}"})
w.link("Users", "Check body")
w.link("Check body", "Valid?")
w.link("Valid?", "Apply", "Respond")
w.link("Apply", "Answer", "Error answer")
w.link("Answer", "Respond")
w.link("Error answer", "Respond")
w.write("workflows/ui/ui-users.json")
