"""Shared pieces of the Milestone 4 stage generators (stage contract: contracts/stage-workflow.schema.json)."""
from wfgen import Wf  # noqa: F401  (re-exported)

LLM, IMAGE, CLIP, TTS = "CapLlm0000000001", "CapImage00000001", "CapVideoClip0001", "CapTts0000000001"
RENDERER, WORKFILE, DRIVEFILE = "IntRenderer00001", "IntWorkFile00001", "IntDriveFile0001"

VALIDATE = r"""
// Stage contract input (contracts/stage-workflow.schema.json).
const j = $json, STAGE = '%s';
const bad = (message) => [{ json: { invalid: true, out: { outcome: 'failed', error: { retryable: false, code: 'invalid_input', message, provider: null, http_status: null } } } }];
for (const k of ['video_id', 'channel_id', 'stage_run_id', 'attempt']) if (!Number.isSafeInteger(j[k])) return bad(`${k} must be an integer`);
if (j.stage !== STAGE) return bad(`stage must be ${STAGE}`);
if (!['short', 'long'].includes(j.format)) return bad('format must be short or long');
if (typeof j.work_dir !== 'string' || !j.work_dir.startsWith('/work/')) return bad('work_dir must be under /work/');
return [{ json: { ...j, dry_run: !!j.dry_run } }];
"""

CAP_FAIL = r"""
// Capability error -> stage outcome: budget refusals block the video, everything else fails (retry per error).
const e = $json.error || { retryable: true, code: 'capability_failed', message: 'the capability returned no result', provider: null, http_status: null };
const outcome = /^budget_exceeded_|^pricing_missing$/.test(e.code) ? 'budget_blocked' : 'failed';
return [{ json: { out: { outcome, error: { retryable: outcome === 'failed' && !!e.retryable, code: e.code, message: String(e.message || '').slice(0, 500), provider: e.provider ?? null, http_status: e.http_status ?? null } } } }];
"""

STEP_FAIL = r"""
const e = $json.error || { retryable: true, code: 'stage_failed', message: 'the step returned no result' };
return [{ json: { out: { outcome: 'failed', error: { retryable: e.retryable !== false, code: e.code || 'stage_failed', message: String(e.message || '').slice(0, 500), provider: e.provider ?? null, http_status: e.http_status ?? null } } } }];
"""

DB_FAIL = r"""
const e = $json.error || {};
return [{ json: { out: { outcome: 'failed', error: { retryable: e.code === 'db_error' || !e.code, code: e.code || 'db_error', message: String(e.message || 'database error').slice(0, 500), provider: null, http_status: null } } } }];
"""

# All items of a mode-each call must be ok; the first failure becomes the stage's failure.
ALL_OK = r"""
const outs = $input.all().map(i => i.json);
const bad = outs.find(o => o.ok !== true);
if (bad) {
  const e = bad.error || { retryable: true, code: 'stage_failed', message: 'a step returned no result' };
  const budget = /^budget_exceeded_|^pricing_missing$/.test(e.code || '');
  return [{ json: { out: { outcome: budget ? 'budget_blocked' : 'failed', error: { retryable: !budget && e.retryable !== false, code: e.code || 'stage_failed',
    message: String(e.message || '').slice(0, 500), provider: e.provider ?? null, http_status: e.http_status ?? null } } } }];
}
return [{ json: { assets: outs.filter(o => o.drive_file_id).map(o => ({ asset_type: o.asset_type, relative_path: o.relative_path, drive_file_id: o.drive_file_id, asset_id: o.asset_id, version: o.version })) } }];
"""

# Format label as the prompts use it (duration from settings.duration_range_s).
FORMAT_JS = r"""
const fmtLabel = (f, r) => f === 'short' ? `YouTube Short (${r[0]}-${r[1]} seconds, vertical)` : `long-form YouTube video (${Math.round(r[0] / 60)}-${Math.round(r[1] / 60)} minutes)`;
"""


def last_out(stage):
    """Outputs of the stage's latest succeeded run (a send-back run is not a result)."""
    return (f"(SELECT s.outputs FROM stage_runs s WHERE s.video_id = v.id AND s.stage = '{stage}' AND s.status = 'succeeded' "
            f"AND NOT s.outputs ? 'send_back_to' ORDER BY s.attempt DESC LIMIT 1)")


def load_sql(cols, joins=""):
    return f"""
WITH i AS (SELECT $1::jsonb AS j)
SELECT j AS input, {cols}
  FROM i JOIN videos v ON v.id = (j ->> 'video_id')::bigint AND v.channel_id = (j ->> 'channel_id')::bigint
  JOIN channels c ON c.id = v.channel_id LEFT JOIN topics t ON t.id = v.topic_id{joins};"""


def head(w, stage):
    w.start()
    w.code("Validate input", VALIDATE % stage)
    w.if_("Valid?", "={{ !$json.invalid }}")


def tail(w, cap=True, step=True):
    if cap:
        w.code("Cap failed", CAP_FAIL)
        w.link("Cap failed", "Output")
    if step:
        w.code("Step failed", STEP_FAIL)
        w.link("Step failed", "Output")
    w.code("Db failed", DB_FAIL)
    w.db_error()
    w.code("Output", "return [{ json: $json.out }];")
    w.link("Start", "Validate input")
    w.link("Validate input", "Valid?")
    w.link("Normalize db error", "Db failed")
    w.link("Db failed", "Output")


def store_files(w, prefix, files_node, success_node):
    """files_node outputs int-work-file items {path, json|text, asset_type, relative_path}: written, then stored."""
    w.call(f"{prefix}Write files", WORKFILE, mode="each", onError="continueRegularOutput")
    w.code(f"{prefix}Written", ALL_OK)
    w.if_(f"{prefix}Written?", "={{ !$json.out }}")
    w.code(f"{prefix}Store input", r"""
const v = $('Validate input').first().json;
return $('%s').all().map(i => ({ json: { operation: 'store', channel_id: v.channel_id, video_id: v.video_id, asset_type: i.json.asset_type,
  relative_path: i.json.relative_path, prompt_version: i.json.prompt_version || null, provider: i.json.provider || null, model: i.json.model || null } }));
""" % files_node)
    w.call(f"{prefix}Store", DRIVEFILE, mode="each", onError="continueRegularOutput")
    w.code(f"{prefix}Stored", ALL_OK)
    w.if_(f"{prefix}Stored?", "={{ !$json.out }}")
    w.link(files_node, f"{prefix}Write files")
    w.link(f"{prefix}Write files", f"{prefix}Written")
    w.link(f"{prefix}Written", f"{prefix}Written?")
    w.link(f"{prefix}Written?", f"{prefix}Store input", "Output")
    w.link(f"{prefix}Store input", f"{prefix}Store")
    w.link(f"{prefix}Store", f"{prefix}Stored")
    w.link(f"{prefix}Stored", f"{prefix}Stored?")
    w.link(f"{prefix}Stored?", success_node, "Output")
