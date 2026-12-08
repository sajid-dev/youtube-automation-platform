"""A niche's channel workflow, made in n8n from the web app (Operator decision 2026-12-07, FR-209, FR-210):
ui-channel-adapter. The YouTube adapter template (workflows/templates/int-youtube-adapter.template.json) is
embedded in the "Build workflow" Code node, so regenerate after changing the template:
  .venv/bin/python scripts/wfgen/channel_adapter.py           (writes workflows/ui/ui-channel-adapter.json)
  .venv/bin/python scripts/wfgen/channel_adapter.py --check   (exit 1 when the file is out of date)"""
import json

from wfgen import REPO, Wf

API = "http://127.0.0.1:5678/api/v1"  # n8n's own public API, inside its container (single process)
N8N_API = {"id": "N8nApiKeyCred01", "name": "n8n-api"}
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl"

template = json.loads((REPO / "workflows/templates/int-youtube-adapter.template.json").read_text())
TEMPLATE_JS = json.dumps({k: template[k] for k in ("nodes", "connections", "settings", "description")},
                         separators=(",", ":"), ensure_ascii=False)

w = Wf("UiChannelAdapter", "ui-channel-adapter",
       "Makes a niche's channel workflow in n8n (FR-209, FR-210). Called by ui-review-decision for the web actions "
       "create_channel_workflow (input {mode: create, niche_id}) and force_channel_name ({mode: force, niche_id, "
       "channel_name}). channel_workflow_plan() checks the request; then, through n8n's public API with the scoped "
       "n8n-api key: creates the placeholder YouTube credential youtube-<slug> when the niche has none (a forced rename "
       "keeps the existing one, so no new sign-in), creates int-youtube-adapter--<slug> from the adapter template bound "
       "to it, and publishes it. record_channel_workflow() stores it on the niche (and, when forced, renames the niche's "
       "channel: display name, slug, workflow) and logs channel_workflow_created or channel_renamed. A replaced "
       "workflow is archived (which unpublishes it). On any failure the new workflow is archived, a new credential "
       "deleted, and channel_workflow_failed logged. Input field actor (the signed-in web account) is stamped on the "
       "events (FR-1720). Answers {http_status, body}.")
# FR-1720: ui-review-decision passes the signed-in web account (the X-Ytauto-Actor header) as input field actor.
ACTOR = "($('Start').first().json.actor ?? '')"
w.start()
w.pg("Plan", """
SELECT channel_workflow_plan(j ->> 'mode', (j ->> 'niche_id')::bigint, j ->> 'channel_name') AS p
  FROM (SELECT $1::jsonb AS j) i;""")
w.if_("Refused?", "={{ $json.p.refuse !== undefined }}")
w.code("Refused", r"""
const [http_status, code, message] = $json.p.refuse;
return [{ json: { http_status, body: { ok: false, retryable: false, code, message } } }];""")
w.if_("Has credential?", "={{ !!$json.p.credential_id }}")
w.http("Create credential", "POST", f"{API}/credentials", N8N_API,
       "={{ JSON.stringify({ name: $json.p.credential_name, type: 'youTubeOAuth2Api', data: { clientId: '', "
       f"clientSecret: '', customScopes: true, enabledScopes: '{SCOPES}' }} }}) }}}}",
       onError="continueErrorOutput")
w.code("Build workflow", f"""
// The adapter template (generated from workflows/templates/int-youtube-adapter.template.json; do not edit here).
const TEMPLATE = {TEMPLATE_JS};
const p = $('Plan').first().json.p;
let made = null;
try {{ made = $('Create credential').first().json.id || null; }} catch (e) {{ made = null; }}
const credential_id = p.credential_id || made;
const text = JSON.stringify({{ nodes: TEMPLATE.nodes, connections: TEMPLATE.connections }})
  .split('__CREDENTIAL_ID__').join(credential_id).split('__CREDENTIAL_NAME__').join(p.credential_name);
const wf = JSON.parse(text);
return [{{ json: {{ credential_id, credential_new: !p.credential_id, body: {{
  name: p.workflow_name, nodes: wf.nodes, connections: wf.connections, settings: TEMPLATE.settings,
  description: TEMPLATE.description.split(' TEMPLATE:')[0] + ` Channel: ${{p.slug}}; credential: ${{p.credential_name}}.` }} }} }}];""")
w.http("Create workflow", "POST", f"{API}/workflows", N8N_API, "={{ JSON.stringify($json.body) }}",
       onError="continueErrorOutput")
w.http("Publish", "POST", f"={API}/workflows/{{{{ $json.id }}}}/publish", N8N_API, onError="continueErrorOutput")
w.pg("Record", """
SELECT record_channel_workflow(j ->> 'mode', (j ->> 'niche_id')::bigint, j ->> 'channel_name', j ->> 'workflow_id',
                               j ->> 'credential_id', j ->> 'execution_id') AS r
  FROM (SELECT $1::jsonb AS j) i;""",
     replacement="={{ [ JSON.stringify({ mode: $('Plan').first().json.p.mode, niche_id: $('Plan').first().json.p.niche_id, "
                 "channel_name: $('Plan').first().json.p.channel_name, workflow_id: $('Create workflow').first().json.id, "
                 "credential_id: $('Build workflow').first().json.credential_id, execution_id: String($execution.id) }) ] }}",
     actor=ACTOR)
w.if_("Recorded?", "={{ $json.r.ok === true }}")
w.if_("Old workflow?", "={{ !!$json.r.old_workflow_id }}")
w.http("Archive old", "POST", f"={API}/workflows/{{{{ $json.r.old_workflow_id }}}}/archive", N8N_API,
       onError="continueRegularOutput")
w.code("Done", r"""
const r = $('Record').first().json.r, b = $('Build workflow').first().json, p = $('Plan').first().json.p;
const warnings = [];
if (r.old_workflow_id) {
  let a = null;
  try { a = $('Archive old').first().json; } catch (e) { a = null; }
  if (!a || a.error) warnings.push(`The old channel workflow ${r.old_workflow_id} could not be archived; archive it in n8n.`);
}
const message = p.mode === 'create'
  ? `Channel workflow ${r.workflow_id} created and published.`
  : `Channel renamed to ${r.channel_name}; workflow ${r.workflow_id} replaces ${r.old_workflow_id || 'none'}.`;
return [{ json: { http_status: 200, body: { ok: true, mode: p.mode, channel_name: r.channel_name, slug: r.slug,
  workflow_id: r.workflow_id, old_workflow_id: r.old_workflow_id || null, credential_id: b.credential_id,
  credential_new: b.credential_new, event_id: r.event_id, warnings, message } } }];""")
w.code("Undo", r"""
// What failed, and what this run made that must go again.
const j = $json;
const text = (e) => typeof e === 'string' ? e : (e && (e.message || e.description)) || JSON.stringify(e || {});
let workflow_id = null, credential_id = null;
try { workflow_id = $('Create workflow').first().json.id || null; } catch (e) { workflow_id = null; }
try { credential_id = $('Create credential').first().json.id || null; } catch (e) { credential_id = null; }
let error;
if (j.r && j.r.refuse) {
  const [http_status, code, message] = j.r.refuse;
  error = { http_status, retryable: false, code, message };
} else {
  error = { http_status: 502, retryable: true, code: 'n8n_api_error',
            message: `n8n could not make the channel workflow: ${String(text(j.error)).slice(0, 300)}` };
}
return [{ json: { workflow_id, credential_id, error } }];""")
w.if_("Made workflow?", "={{ !!$json.workflow_id }}")
w.http("Archive new", "POST", f"={API}/workflows/{{{{ $json.workflow_id }}}}/archive", N8N_API,
       onError="continueRegularOutput")
w.if_("Made credential?", "={{ !!$('Undo').first().json.credential_id }}")
w.http("Delete credential", "DELETE", f"={API}/credentials/{{{{ $('Undo').first().json.credential_id }}}}", N8N_API,
       onError="continueRegularOutput")
w.pg("Log failure", """
SELECT log_event('error', 'channel_workflow_failed', NULL, NULL, NULL,
                 format('Channel workflow for niche %s failed: %s', j ->> 'niche_id', j #>> '{error,message}'),
                 jsonb_build_object('source', 'web', 'niche_id', (j ->> 'niche_id')::bigint, 'mode', j ->> 'mode',
                                    'error', j -> 'error', 'n8n_execution_id', j ->> 'execution_id')) AS event_id
  FROM (SELECT $1::jsonb AS j) i;""",
     replacement="={{ [ JSON.stringify({ niche_id: $('Start').first().json.niche_id, mode: $('Start').first().json.mode, "
                 "error: $('Undo').first().json.error, execution_id: String($execution.id) }) ] }}", actor=ACTOR,
     errors=False, onError="continueRegularOutput")
w.code("Failed", r"""
const e = $('Undo').first().json.error;
return [{ json: { http_status: e.http_status, body: { ok: false, retryable: e.retryable, code: e.code, message: e.message } } }];""")
w.code("Database down", r"""
return [{ json: { http_status: 503, body: { ok: false, retryable: true, code: 'database_unavailable',
  message: 'The database could not be reached; nothing was changed.' } } }];""")

w.link("Start", "Plan")
w.link("Plan", "Refused?", "Database down")
w.link("Refused?", "Refused", "Has credential?")
w.link("Has credential?", "Build workflow", "Create credential")
w.link("Create credential", "Build workflow", "Undo")
w.link("Build workflow", "Create workflow")
w.link("Create workflow", "Publish", "Undo")
w.link("Publish", "Record", "Undo")
w.link("Record", "Recorded?", "Undo")
w.link("Recorded?", "Old workflow?", "Undo")
w.link("Old workflow?", "Archive old", "Done")
w.link("Archive old", "Done")
w.link("Undo", "Made workflow?")
w.link("Made workflow?", "Archive new", "Made credential?")
w.link("Archive new", "Made credential?")
w.link("Made credential?", "Delete credential", "Log failure")
w.link("Delete credential", "Log failure")
w.link("Log failure", "Failed")
w.write("workflows/ui/ui-channel-adapter.json")
