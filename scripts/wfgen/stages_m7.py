"""Milestone 7: configuration webhook and housekeeping (T095, T100).
Run: .venv/bin/python scripts/wfgen/stages_m7.py"""
import uuid

from stage_common import Wf, RENDERER  # noqa: F401
from wfgen import actor_from

NOTIFY = "IntNotify0000001"

# ================================================================================================ ui-settings
w = Wf("UiSettings000001", "ui-settings",
       "Configuration changes from the web application (FR-304, FR-1402, FR-1406, FR-1707; T095; contracts/review-webhooks.md). "
       "Webhook POST /webhook/ui/settings with Header Auth credential web-api-auth; JSON {kind: settings | channel_allocation "
       "| channel_voice | provider_config | provider_pricing | provider_quota, changes}. apply_settings() applies all changes of one request in "
       "one transaction or none (the signed-in web account from X-Ytauto-Actor is stamped on its events, FR-1720): caps above 10 USD per video or 30 USD per day and allocations over the daily cap are refused "
       "(422 settings_invalid), low caps are accepted with warnings, no field accepts a key or token, and settings_changed "
       "records old and new values. 200 {ok, warnings}.")
w.add("Settings", "n8n-nodes-base.webhook", 2,
      {"authentication": "headerAuth", "httpMethod": "POST", "options": {}, "path": "ui/settings", "responseMode": "responseNode"},
      credentials={"httpHeaderAuth": {"id": "WebApiAuthCred01", "name": "web-api-auth"}},
      webhookId=str(uuid.uuid5(w.ns, "webhook/ui/settings")))
w.code("Check body", r"""
const b = $json.body;
const answer = (message) => [{ json: { route: 'answer', http_status: 400, body: { ok: false, retryable: false, code: 'invalid_input', message } } }];
if (b === null || typeof b !== 'object' || Array.isArray(b)) return answer('The body must be a JSON object.');
const extra = Object.keys(b).filter(k => !['kind', 'changes'].includes(k));
if (extra.length) return answer(`Unexpected field: ${extra[0]}.`);
if (!['settings', 'channel_allocation', 'channel_voice', 'provider_config', 'provider_pricing', 'provider_quota'].includes(b.kind)) return answer('Unknown kind of change.');
const c = b.changes;
if (c === null || typeof c !== 'object' || Array.isArray(c) || !Object.keys(c).length || Object.keys(c).length > 30) return answer('changes must be an object with 1 to 30 entries.');
return [{ json: { route: 'apply', kind: b.kind, changes: c } }];
""")
w.if_("Valid?", "={{ $json.route === 'apply' }}")
w.pg("Apply", """
-- All changes of the request in one transaction, or none (apply_settings).
SELECT x.r -> 'refuse' AS refuse, x.r -> 'warnings' AS warnings
  FROM (SELECT apply_settings($1::jsonb || jsonb_build_object('execution_id', $2::text)) AS r) x;""",
     replacement="={{ [ JSON.stringify($json), String($execution.id) ] }}", actor=actor_from("Settings"))
w.code("Answer", r"""
const r = $input.first().json;
if (r.refuse) return [{ json: { http_status: r.refuse[0], body: { ok: false, retryable: false, code: r.refuse[1], message: r.refuse[2] } } }];
return [{ json: { http_status: 200, body: { ok: true, warnings: r.warnings || [] } } }];
""")
w.code("Error answer", r"""
return [{ json: { http_status: 503, body: { ok: false, retryable: true, code: 'database_unavailable',
  message: 'The database did not complete the change. Nothing was saved; try again.' } } }];
""")
w.add("Respond", "n8n-nodes-base.respondToWebhook", 1.1,
      {"options": {"responseCode": "={{ $json.http_status }}"}, "respondWith": "json", "responseBody": "={{ $json.body }}"})
w.link("Settings", "Check body")
w.link("Check body", "Valid?")
w.link("Valid?", "Apply", "Respond")
w.link("Apply", "Answer", "Error answer")
w.link("Answer", "Respond")
w.link("Error answer", "Respond")
w.write("workflows/ui/ui-settings.json")

# ================================================================================================ ops-housekeeping
w = Wf("OpsHousekeeping1", "ops-housekeeping",
       "Hourly housekeeping (FR-1205, FR-1603; T100), scheduled only while settings.scheduler_enabled is true; also callable "
       "through Execute Workflow. Reads the free disk space from the renderer, then housekeeping(): frees expired leases, "
       "stops production while less than min_free_disk_gb is free (one disk_space notice), returns review reminders after "
       "review_reminder_hours, undelivered notifications to send again, and work folders of finished videos older than "
       "work_retention_days whose files are all in Drive, which the renderer removes. Returns {ok, expired_leases, disk_low, "
       "reminders, resent, cleaned, error}.")
w.start()
w.add("Every hour", "n8n-nodes-base.scheduleTrigger", 1.2, {"rule": {"interval": [{"field": "hours", "hoursInterval": 1}]}})
w.pg("Scheduler on?", "SELECT coalesce((setting('scheduler_enabled') #>> '{}')::boolean, false) AS enabled, $1::text AS source;",
     replacement="={{ ['schedule'] }}")
w.if_("Enabled?", "={{ $json.enabled === true }}")
w.code("Disk input", "return [{ json: { operation: 'disk' } }];")
w.call("Disk", RENDERER, onError="continueRegularOutput", alwaysOutputData=True)
w.pg("Housekeeping", "SELECT housekeeping(($1::jsonb ->> 'free_bytes')::bigint) AS h;",
     replacement="={{ [ JSON.stringify({ free_bytes: $json.ok === true ? $json.result.free_bytes : null }) ] }}")
w.code("Notices", r"""
const h = $json.h;
const out = [...(h.reminders || []), ...(h.resend || [])];
if (h.disk_alert) out.push({ kind: 'disk_space', subject: 'Production stopped: the disk is nearly full',
  body_text: 'Less free space is left than min_free_disk_gb. Nothing new is produced until space is freed.' });
if (!out.length) return [{ json: { none: true } }];
return out.map(json => ({ json }));
""")
w.if_("Any notices?", "={{ !$json.none }}")
w.call("Notify", NOTIFY, mode="each", onError="continueRegularOutput", alwaysOutputData=True)
w.code("Notified", "return [{ json: { sent: $input.all().filter(i => i.json.ok === true).length } }];")
w.code("Folders", r"""
const list = $('Housekeeping').first().json.h.cleanup || [];
if (!list.length) return [{ json: { none: true } }];
return list.map(c => ({ json: { operation: 'remove_workdir', path: c.path } }));
""")
w.if_("Any folders?", "={{ !$json.none }}")
w.call("Remove", RENDERER, mode="each", onError="continueRegularOutput", alwaysOutputData=True)
w.code("Removed", r"""
const list = $('Housekeeping').first().json.h.cleanup || [];
const answers = $input.all().map(i => i.json);
return [{ json: { ids: list.filter((c, i) => answers[i] && answers[i].ok === true).map(c => c.video_id) } }];
""")
w.pg("Mark cleaned", """
WITH u AS (UPDATE videos SET work_cleaned_at = now()
            WHERE id IN (SELECT x::bigint FROM jsonb_array_elements_text($1::jsonb -> 'ids') x) RETURNING id)
SELECT count(*)::int AS cleaned FROM u;""")
w.code("Result", r"""
const h = $('Housekeeping').first().json.h;
let sent = 0, cleaned = 0;
try { sent = $('Notified').first().json.sent; } catch (e) { sent = 0; }
try { cleaned = $('Mark cleaned').first().json.cleaned; } catch (e) { cleaned = 0; }
return [{ json: { ok: true, expired_leases: h.expired_leases, disk_low: h.disk_low, reminders: (h.reminders || []).length,
  resent: (h.resend || []).length, notified: sent, cleaned, error: null } }];
""")
w.db_error()
w.link("Start", "Disk input")
w.link("Every hour", "Scheduler on?")
w.link("Scheduler on?", "Enabled?", "Normalize db error")
w.link("Enabled?", "Disk input")
w.link("Disk input", "Disk")
w.link("Disk", "Housekeeping")
w.link("Housekeeping", "Notices", "Normalize db error")
w.link("Notices", "Any notices?")
w.link("Any notices?", "Notify", "Folders")
w.link("Notify", "Notified")
w.link("Notified", "Folders")
w.link("Folders", "Any folders?")
w.link("Any folders?", "Remove", "Result")
w.link("Remove", "Removed")
w.link("Removed", "Mark cleaned")
w.link("Mark cleaned", "Result", "Normalize db error")
w.write("workflows/ops/ops-housekeeping.json")

# ================================================================================================ int-brand-file
w = Wf("IntBrandFile0001", "int-brand-file",
       "A channel's brand logo or font as a local file (FR-203, FR-802, FR-902; T075, T082). Input {channel_id, kind: logo | "
       "font}: reads channels.branding.<kind> (written at onboarding), uses /work/<slug>/brand/<file> when its hash matches, "
       "otherwise downloads it from the channel's Drive Brand folder (int-drive-file download_channel_file). A channel without "
       "that file, or an SVG logo (the renderer cannot draw it), gives path null. Returns {ok, kind, path, sha256, note, "
       "error}.", error_workflow=False)
w.start()
w.code("Check input", r"""
const j = $json;
if (!Number.isSafeInteger(j.channel_id) || !['logo', 'font'].includes(j.kind)) return [{ json: { invalid: true, ok: false, kind: j.kind || null, path: null, sha256: null, note: null,
  error: { retryable: false, code: 'invalid_input', message: 'channel_id and kind (logo or font) are required', provider: null, http_status: null } } }];
return [{ json: { channel_id: j.channel_id, kind: j.kind } }];
""")
w.if_("Valid?", "={{ !$json.invalid }}")
w.pg("Lookup", """
SELECT c.slug, c.branding -> ($1::jsonb ->> 'kind') AS file
  FROM channels c WHERE c.id = ($1::jsonb ->> 'channel_id')::bigint;""", alwaysOutputData=True)
w.code("Plan", r"""
const r = $json, s = $('Check input').first().json, f = r.file;
const none = (note) => [{ json: { fetch: false, ok: true, kind: s.kind, path: null, sha256: null, note, error: null } }];
if (!f || typeof f !== 'object' || !f.file_name || !f.drive_file_id) return none('no file');
if (!/^[A-Za-z0-9._-]+$/.test(f.file_name) || f.file_name.startsWith('.')) return none('unusable file name');
if (s.kind === 'logo' && !/\.(png|jpe?g)$/i.test(f.file_name)) return none('only PNG and JPEG logos can be drawn');
if (s.kind === 'font' && !/\.(ttf|otf)$/i.test(f.file_name)) return none('only TTF and OTF fonts can be used');
return [{ json: { fetch: true, channel_id: s.channel_id, kind: s.kind, file_name: f.file_name, sha256: f.sha256 || null,
  local_path: `/work/${r.slug}/brand/${f.file_name}` } }];
""")
w.if_("Fetch?", "={{ $json.fetch === true }}")
w.read_file("Read", "={{ $json.local_path }}", onError="continueRegularOutput", alwaysOutputData=True)
w.add("Hash", "n8n-nodes-base.crypto", 2, {"action": "hash", "type": "SHA256", "binaryData": True, "binaryPropertyName": "data",
      "dataPropertyName": "sha256", "encoding": "hex"}, onError="continueRegularOutput", alwaysOutputData=True)
w.code("Compare", r"""
const p = $('Plan').first().json, got = $input.first().json.sha256;
return [{ json: { present: !!got && (!p.sha256 || got === p.sha256) } }];
""")
w.if_("Present?", "={{ $json.present }}")
w.code("Download input", r"""
const p = $('Plan').first().json;
return [{ json: { operation: 'download_channel_file', channel_id: p.channel_id, file_name: p.file_name, local_path: p.local_path } }];
""")
w.call("Download", "IntDriveFile0001", onError="continueRegularOutput", alwaysOutputData=True)
w.code("Downloaded", r"""
const p = $('Plan').first().json, r = $json;
if (r.ok !== true) return [{ json: { ok: false, kind: p.kind, path: null, sha256: null, note: null,
  error: r.error || { retryable: true, code: 'drive_error', message: 'the brand file could not be downloaded', provider: 'google_drive', http_status: null } } }];
return [{ json: { ok: true, kind: p.kind, path: p.local_path, sha256: p.sha256, note: 'downloaded', error: null } }];
""")
w.code("Local", r"""
const p = $('Plan').first().json;
return [{ json: { ok: true, kind: p.kind, path: p.local_path, sha256: p.sha256, note: null, error: null } }];
""")
w.code("Answer", "const { fetch, invalid, ...r } = $json;\nreturn [{ json: r }];")
w.db_error()
w.link("Start", "Check input")
w.link("Check input", "Valid?")
w.link("Valid?", "Lookup", "Answer")
w.link("Lookup", "Plan", "Normalize db error")
w.link("Plan", "Fetch?")
w.link("Fetch?", "Read", "Answer")
w.link("Read", "Hash")
w.link("Hash", "Compare")
w.link("Compare", "Present?")
w.link("Present?", "Local", "Download input")
w.link("Download input", "Download")
w.link("Download", "Downloaded")
w.write("workflows/int/int-brand-file.json")

# ================================================================================================ ui-operations
w = Wf("UiOperations0001", "ui-operations",
       "Operator admin dashboard controls (FR-1712, FR-1715; T132; contracts/review-webhooks.md /webhook/ui/operations). "
       "Webhook POST /webhook/ui/operations with Header Auth credential web-api-auth; JSON in and out. operator_operation() "
       "records every control as an operator_action event (data.source = web, data.actor = the signed-in web account "
       "from X-Ytauto-Actor, FR-1720) and applies pause_production / "
       "resume_production (settings.scheduler_enabled), request_backup (settings.backup_requested_at) and retry_videos / "
       "abandon_videos (operator_recover per video, at most 50). run_daily_plan then runs main-daily-plan for today and "
       "waits; run_housekeeping and check_all_channels start ops-housekeeping and ops-auth-health without waiting (202).")
w.add("Operations", "n8n-nodes-base.webhook", 2,
      {"authentication": "headerAuth", "httpMethod": "POST", "options": {}, "path": "ui/operations", "responseMode": "responseNode"},
      credentials={"httpHeaderAuth": {"id": "WebApiAuthCred01", "name": "web-api-auth"}},
      webhookId=str(uuid.uuid5(w.ns, "webhook/ui/operations")))
w.code("Check body", r"""
const b = $json.body;
const answer = (message) => [{ json: { route: 'answer', http_status: 400, body: { ok: false, retryable: false, code: 'invalid_input', message } } }];
if (b === null || typeof b !== 'object' || Array.isArray(b)) return answer('The body must be a JSON object.');
const SIMPLE = ['pause_production', 'resume_production', 'run_daily_plan', 'run_housekeeping', 'check_all_channels', 'request_backup'];
const BULK = ['retry_videos', 'abandon_videos'];
if (![...SIMPLE, ...BULK].includes(b.action)) return answer('Unknown action.');
const allowed = BULK.includes(b.action) ? ['action', 'subject_ids'] : ['action'];
const extra = Object.keys(b).filter(k => !allowed.includes(k));
if (extra.length) return answer(`Unexpected field: ${extra[0]}.`);
if (BULK.includes(b.action)) {
  const ids = b.subject_ids;
  if (!Array.isArray(ids) || ids.length < 1 || ids.length > 50 || !ids.every(i => Number.isSafeInteger(i) && i > 0) || new Set(ids).size !== ids.length)
    return answer('subject_ids must be 1 to 50 different video IDs.');
}
return [{ json: { route: 'apply', action: b.action, subject_ids: b.subject_ids ?? null } }];
""")
w.if_("Valid?", "={{ $json.route === 'apply' }}")
w.pg("Record", """
-- The control's change and its event in one transaction (operator_operation).
SELECT operator_operation($1::jsonb || jsonb_build_object('execution_id', $2::text)) AS r;""",
     replacement="={{ [ JSON.stringify({ action: $json.action, subject_ids: $json.subject_ids }), String($execution.id) ] }}", actor=actor_from("Operations"))
w.code("Recorded", r"""
const r = $json.r, action = $('Check body').first().json.action;
if (r.refuse) return [{ json: { route: 'answer', http_status: r.refuse[0], body: { ok: false, retryable: false, code: r.refuse[1], message: r.refuse[2] } } }];
const { refuse, ...body } = r;
const route = { run_daily_plan: 'plan', run_housekeeping: 'housekeeping', check_all_channels: 'channels' }[action] || 'answer';
const http_status = route === 'housekeeping' || route === 'channels' || action === 'request_backup' ? 202 : 200;
return [{ json: { route, http_status, body: { ...body, ok: body.ok !== false } } }];
""")
w.switch("Route", 4, "={{ ({ plan: 0, housekeeping: 1, channels: 2 })[$json.route] ?? 3 }}")
w.code("Plan input", "return [{ json: { date: $json.body.date } }];")
w.call("Daily plan", "MainDailyPlan001", onError="continueRegularOutput", alwaysOutputData=True)
w.code("Plan answer", r"""
const p = $json, base = $('Recorded').first().json;
if (p.ok === false) return [{ json: { http_status: 422, body: { ok: false, retryable: false, code: (p.error && p.error.code) || 'plan_failed',
  message: String((p.error && p.error.message) || 'The plan could not be made.').slice(0, 300) } } }];
return [{ json: { http_status: 200, body: { ...base.body, plan: { status: p.status ?? null, created: (p.created || []).length, already_planned: !!p.already_planned } } } }];
""")
w.code("Empty input", "return [{ json: {} }];")
w.call("Housekeeping", "OpsHousekeeping1", wait=False, onError="continueRegularOutput")
w.code("Channels input", "return [{ json: {} }];")
w.call("Check channels", "OpsAuthHealth001", wait=False, onError="continueRegularOutput")
w.code("Started", "return [{ json: { http_status: 202, body: $('Recorded').first().json.body } }];")
w.code("Error answer", r"""
return [{ json: { http_status: 503, body: { ok: false, retryable: true, code: 'database_unavailable',
  message: 'The database did not complete the action. Nothing was changed; try again.' } } }];
""")
w.add("Respond", "n8n-nodes-base.respondToWebhook", 1.1,
      {"options": {"responseCode": "={{ $json.http_status }}"}, "respondWith": "json", "responseBody": "={{ $json.body }}"})
w.link("Operations", "Check body")
w.link("Check body", "Valid?")
w.link("Valid?", "Record", "Respond")
w.link("Record", "Recorded", "Error answer")
w.link("Recorded", "Route")
w.link("Route", "Plan input", "Empty input", "Channels input", "Respond")
w.link("Plan input", "Daily plan")
w.link("Daily plan", "Plan answer")
w.link("Plan answer", "Respond")
w.link("Empty input", "Housekeeping")
w.link("Housekeeping", "Started")
w.link("Channels input", "Check channels")
w.link("Check channels", "Started")
w.link("Started", "Respond")
w.link("Error answer", "Respond")
w.write("workflows/ui/ui-operations.json")
