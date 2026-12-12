"""Milestone 6: private upload and publish stages with their sub-workflows (T090-T092).
Run: .venv/bin/python scripts/wfgen/stages_m6.py"""
from stage_common import Wf, RENDERER, DRIVEFILE, head, tail, load_sql  # noqa: F401

YOUTUBE, NOTIFY, MANIFEST = "IntYoutube000001", "IntNotify0000001", "IntManifest00001"
LOCAL, FIND, EXTRAS = "IntLocalAsset001", "IntYtFindUpload1", "IntYtExtras00001"

# One YouTube error -> stage outcome. A used-up quota waits for its reset instead of burning attempts.
YT_FAIL = r"""
const raw = $json.error;
const e = raw && typeof raw === 'object' ? raw : { retryable: true, code: 'youtube_failed', message: raw ? String(raw) : 'YouTube returned no result', provider: 'youtube', http_status: null };
if (e.code === 'quota_exhausted') {
  const wait = Math.ceil((Date.parse($json.retry_after) - Date.now()) / 1000);
  return [{ json: { out: { outcome: 'waiting', external_job_id: 'quota', poll_after_seconds: Number.isFinite(wait) ? Math.max(wait, 60) : 3600, error: null,
    outputs: { waiting_for: 'youtube_quota', retry_after: $json.retry_after ?? null } } } }];
}
return [{ json: { out: { outcome: 'failed', error: { retryable: !!e.retryable, code: e.code, message: String(e.message || '').slice(0, 500), provider: e.provider ?? 'youtube', http_status: e.http_status ?? null } } } }];
"""

FAIL_JS = "const fail = (code, message, retryable = false) => [{ json: { out: { outcome: 'failed', error: { retryable, code, message, provider: null, http_status: null } } } }];\n"

# ================================================================================================ int-local-asset
w = Wf("IntLocalAsset001", "int-local-asset",
       "Makes sure one stored asset of a video is present in its work folder with exactly the expected bytes (FR-1301, "
       "constitution V). Input {channel_id, video_id, relative_path, sha256}: hashes the local file; when it is missing or "
       "different, downloads it from Drive (int-drive-file) and hashes it again. Returns {ok, relative_path, local_path, "
       "sha256, downloaded, error}; file_changed when even the Drive copy does not have the expected hash.", error_workflow=False)
w.start()
w.code("Check input", r"""
const fail = (code, message) => [{ json: { invalid: true, ok: false, error: { retryable: false, code, message, provider: null, http_status: null } } }];
const j = $json;
if (!Number.isSafeInteger(j.channel_id) || !Number.isSafeInteger(j.video_id)) return fail('invalid_input', 'channel_id and video_id must be integers');
if (typeof j.relative_path !== 'string' || !j.relative_path) return fail('invalid_input', 'relative_path is required');
if (!/^[0-9a-f]{64}$/.test(j.sha256 || '')) return fail('invalid_input', `no stored hash for ${j.relative_path}`);
return [{ json: j }];
""")
w.if_("Valid?", "={{ !$json.invalid }}")
w.pg("Lookup", """
SELECT $1::jsonb AS input,
       (SELECT video_work_dir(v.id) || '/' || ($1::jsonb ->> 'relative_path') FROM videos v
         WHERE v.id = ($1::jsonb ->> 'video_id')::bigint AND v.channel_id = ($1::jsonb ->> 'channel_id')::bigint) AS local_path,
       (SELECT a.asset_type FROM assets a WHERE a.video_id = ($1::jsonb ->> 'video_id')::bigint
           AND a.relative_path = $1::jsonb ->> 'relative_path' AND a.stored_at IS NOT NULL ORDER BY a.id LIMIT 1) AS asset_type;""")
w.read_file("Read", "={{ $json.local_path }}", onError="continueRegularOutput", alwaysOutputData=True)
w.add("Hash", "n8n-nodes-base.crypto", 2, {"action": "hash", "type": "SHA256", "binaryData": True, "binaryPropertyName": "data",
      "dataPropertyName": "sha256", "encoding": "hex"}, onError="continueRegularOutput", alwaysOutputData=True)
w.code("Compare", r"""
const want = $('Lookup').first().json.input.sha256;
return [{ json: { match: $input.first().json.sha256 === want } }];
""")
w.if_("Match?", "={{ $json.match }}")
w.code("Download input", r"""
const l = $('Lookup').first().json, j = l.input;
return [{ json: { operation: 'download', channel_id: j.channel_id, video_id: j.video_id, asset_type: l.asset_type, relative_path: j.relative_path } }];
""")
w.call("Download", DRIVEFILE, onError="continueRegularOutput", alwaysOutputData=True)
w.if_("Downloaded?", "={{ $json.ok === true }}")
w.read_file("Read copy", "={{ $('Lookup').first().json.local_path }}", onError="continueRegularOutput", alwaysOutputData=True)
w.add("Hash copy", "n8n-nodes-base.crypto", 2, {"action": "hash", "type": "SHA256", "binaryData": True, "binaryPropertyName": "data",
      "dataPropertyName": "sha256", "encoding": "hex"}, onError="continueRegularOutput", alwaysOutputData=True)
w.code("Compare copy", r"""
const l = $('Lookup').first().json, got = $input.first().json.sha256;
const base = { relative_path: l.input.relative_path, local_path: l.local_path };
if (got === l.input.sha256) return [{ json: { ...base, ok: true, sha256: got, downloaded: true, error: null } }];
return [{ json: { ...base, ok: false, sha256: got || null, downloaded: true, error: { retryable: false, code: 'file_changed', message: `${l.input.relative_path} does not have the expected content`, provider: null, http_status: null } } }];
""")
w.code("Present", r"""
const l = $('Lookup').first().json;
return [{ json: { ok: true, relative_path: l.input.relative_path, local_path: l.local_path, sha256: l.input.sha256, downloaded: false, error: null } }];
""")
w.code("Download failed", r"""
const l = $('Lookup').first().json;
const e = $json.error || { retryable: true, code: 'drive_error', message: 'the file could not be downloaded', provider: 'google_drive', http_status: null };
return [{ json: { ok: false, relative_path: l.input.relative_path, local_path: l.local_path, sha256: null, downloaded: false, error: e } }];
""")
w.code("Refused", "return [{ json: { ok: false, relative_path: $json.relative_path || null, error: $json.error } }];")
w.db_error()
w.link("Start", "Check input")
w.link("Check input", "Valid?")
w.link("Valid?", "Lookup", "Refused")
w.link("Lookup", "Read", "Normalize db error")
w.link("Read", "Hash")
w.link("Hash", "Compare")
w.link("Compare", "Match?")
w.link("Match?", "Present", "Download input")
w.link("Download input", "Download")
w.link("Download", "Downloaded?")
w.link("Downloaded?", "Read copy", "Download failed")
w.link("Read copy", "Hash copy")
w.link("Hash copy", "Compare copy")
w.write("workflows/int/int-local-asset.json")

# ================================================================================================ int-youtube-find-upload
w = Wf("IntYtFindUpload1", "int-youtube-find-upload",
       "Duplicate-upload guard (FR-1304, FR-1604, research R5). Input {channel_id, title, since, duration_ms}: looks through "
       "the channel's latest uploads for a private video with the same title, created after the recorded upload intent "
       "(5 minutes of clock difference allowed), whose duration is within 1 second. Returns {ok, found, youtube_video_id, "
       "error}. A candidate whose duration YouTube does not report yet gives upload_unverified (retryable): the file is "
       "never sent again while an earlier upload cannot be ruled out.", error_workflow=False)
w.start()
w.code("Channel input", r"""
return [{ json: { channel_id: $json.channel_id, operation: 'api_request', method_name: 'channels.list',
  request: { method: 'GET', path: 'channels', query: { part: 'contentDetails', mine: true } } } }];
""")
w.call("Channel", YOUTUBE, onError="continueRegularOutput")
w.code("Playlist input", r"""
const r = $json, id = r.response?.items?.[0]?.contentDetails?.relatedPlaylists?.uploads;
if (r.ok !== true || !id) return [{ json: { stop: true, ok: false, found: false, youtube_video_id: null, retry_after: r.retry_after ?? null,
  error: r.error || { retryable: true, code: 'youtube_failed', message: 'the uploads playlist was not returned', provider: 'youtube', http_status: null } } }];
return [{ json: { channel_id: $('Start').first().json.channel_id, operation: 'api_request', method_name: 'playlistItems.list',
  request: { method: 'GET', path: 'playlistItems', query: { part: 'contentDetails', playlistId: id, maxResults: 25 } } } }];
""")
w.if_("Playlist?", "={{ !$json.stop }}")
w.call("Items", YOUTUBE, onError="continueRegularOutput")
w.code("Ids", r"""
const r = $json;
if (r.ok !== true) return [{ json: { stop: true, ok: false, found: false, youtube_video_id: null, retry_after: r.retry_after ?? null, error: r.error } }];
const ids = (r.response?.items || []).map(i => i.contentDetails?.videoId).filter(Boolean);
if (!ids.length) return [{ json: { stop: true, ok: true, found: false, youtube_video_id: null, error: null } }];
return [{ json: { ids } }];
""")
w.if_("Any?", "={{ !$json.stop }}")
w.pg("Unclaimed", """
SELECT string_agg(x.id, ',') AS ids FROM jsonb_array_elements_text($1::jsonb -> 'ids') x(id)
 WHERE NOT EXISTS (SELECT 1 FROM publications p WHERE p.youtube_video_id = x.id);""")
w.code("Videos input", r"""
if (!$json.ids) return [{ json: { stop: true, ok: true, found: false, youtube_video_id: null, error: null } }];
return [{ json: { channel_id: $('Start').first().json.channel_id, operation: 'api_request', method_name: 'videos.list',
  request: { method: 'GET', path: 'videos', query: { part: 'snippet,contentDetails,status', id: $json.ids } } } }];
""")
w.if_("Candidates?", "={{ !$json.stop }}")
w.call("Videos", YOUTUBE, onError="continueRegularOutput")
w.code("Match", r"""
const r = $json, s = $('Start').first().json;
if (r.ok !== true) return [{ json: { ok: false, found: false, youtube_video_id: null, retry_after: r.retry_after ?? null, error: r.error } }];
const seconds = (d) => { const m = /^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$/.exec(d || ''); return m ? (+(m[1] || 0)) * 3600 + (+(m[2] || 0)) * 60 + (+(m[3] || 0)) : null; };
const since = Date.parse(s.since) - 5 * 60000;
const same = (r.response?.items || []).filter(v => v.status?.privacyStatus === 'private' && v.snippet?.title === s.title && Date.parse(v.snippet?.publishedAt) >= since);
const hit = same.find(v => { const d = seconds(v.contentDetails?.duration); return d && Math.abs(d * 1000 - s.duration_ms) <= 1000; });
if (hit) return [{ json: { ok: true, found: true, youtube_video_id: hit.id, error: null } }];
if (same.some(v => !seconds(v.contentDetails?.duration))) return [{ json: { ok: false, found: false, youtube_video_id: null,
  error: { retryable: true, code: 'upload_unverified', message: 'an earlier upload with this title has no duration yet', provider: 'youtube', http_status: null } } }];
return [{ json: { ok: true, found: false, youtube_video_id: null, error: null } }];
""")
w.code("Stopped", r"""
const { stop, ...r } = $json;
return [{ json: r }];
""")
w.db_error()
w.link("Start", "Channel input")
w.link("Channel input", "Channel")
w.link("Channel", "Playlist input")
w.link("Playlist input", "Playlist?")
w.link("Playlist?", "Items", "Stopped")
w.link("Items", "Ids")
w.link("Ids", "Any?")
w.link("Any?", "Unclaimed", "Stopped")
w.link("Unclaimed", "Videos input", "Normalize db error")
w.link("Videos input", "Candidates?")
w.link("Candidates?", "Videos", "Stopped")
w.link("Videos", "Match")
w.write("workflows/int/int-youtube-find-upload.json")

# ================================================================================================ int-youtube-extras
w = Wf("IntYtExtras00001", "int-youtube-extras",
       "Captions and thumbnail of an uploaded video (FR-1301). Input {channel_id, video_id, format, youtube_video_id, "
       "language, captions_path, thumbnail_path, need_captions, need_thumbnail}: captions.insert (an existing track counts "
       "as done), thumbnails.set (a refusal is tolerated for Shorts and reported in thumbnail_error). What succeeded is "
       "recorded on the publication, so a retry repeats only what is missing. Returns {ok, captions_uploaded, "
       "thumbnail_applied, thumbnail_error, error, retry_after}.", error_workflow=False)
w.start()
w.if_("Captions?", "={{ $json.need_captions === true }}")
w.code("Captions input", r"""
const s = $('Start').first().json;
return [{ json: { channel_id: s.channel_id, operation: 'upload_captions', method_name: 'captions.insert', file_path: s.captions_path,
  request: { videoId: s.youtube_video_id, language: s.language, name: '' } } }];
""")
w.call("Upload captions", YOUTUBE, onError="continueRegularOutput")
w.code("Captions result", r"""
const s = $('Start').first().json;
if (!s.need_captions) return [{ json: { captions: false, error: null, retry_after: null } }];
const r = $json, done = r.ok === true || /captionExists/i.test(r.error?.message || '');
return [{ json: { captions: done, error: done ? null : (r.error || { retryable: true, code: 'captions_failed', message: 'captions were not accepted', provider: 'youtube', http_status: null }), retry_after: r.retry_after ?? null } }];
""")
w.if_("Thumbnail?", "={{ $('Start').first().json.need_thumbnail === true }}")
w.code("Thumbnail input", r"""
const s = $('Start').first().json;
return [{ json: { channel_id: s.channel_id, operation: 'set_thumbnail', method_name: 'thumbnails.set', file_path: s.thumbnail_path,
  request: { videoId: s.youtube_video_id } } }];
""")
w.call("Set thumbnail", YOUTUBE, onError="continueRegularOutput")
w.code("Thumbnail result", r"""
const s = $('Start').first().json, c = $('Captions result').first().json;
let applied = false, note = null, error = c.error, retry_after = c.retry_after;
if (s.need_thumbnail) {
  const r = $json;
  applied = r.ok === true;
  if (!applied) {
    const e = r.error || { retryable: true, code: 'thumbnail_failed', message: 'the thumbnail was not accepted', provider: 'youtube', http_status: null };
    note = `${e.code}: ${e.message}`.slice(0, 300);
    if (s.format !== 'short' && !error) { error = e; retry_after = r.retry_after ?? null; }
  }
}
return [{ json: { video_id: s.video_id, captions: c.captions, thumbnail: applied, thumbnail_error: note, error, retry_after } }];
""")
w.pg("Save flags", """
UPDATE publications SET captions_uploaded = captions_uploaded OR ($1::jsonb ->> 'captions')::boolean,
       thumbnail_applied = thumbnail_applied OR ($1::jsonb ->> 'thumbnail')::boolean
 WHERE video_id = ($1::jsonb ->> 'video_id')::bigint
RETURNING captions_uploaded, thumbnail_applied;""")
w.code("Result", r"""
const t = $('Thumbnail result').first().json;
return [{ json: { ok: !t.error, captions_uploaded: $json.captions_uploaded, thumbnail_applied: $json.thumbnail_applied,
  thumbnail_error: t.thumbnail_error, error: t.error, retry_after: t.retry_after } }];
""")
w.db_error()
w.link("Start", "Captions?")
w.link("Captions?", "Captions input", "Captions result")
w.link("Captions input", "Upload captions")
w.link("Upload captions", "Captions result")
w.link("Captions result", "Thumbnail?")
w.link("Thumbnail?", "Thumbnail input", "Thumbnail result")
w.link("Thumbnail input", "Set thumbnail")
w.link("Set thumbnail", "Thumbnail result")
w.link("Thumbnail result", "Save flags")
w.link("Save flags", "Result", "Normalize db error")
w.write("workflows/int/int-youtube-extras.json")

# ================================================================================================ stage-upload
DESC = ("Stage upload (FR-1301, FR-1302, FR-1304, FR-1306, FR-1604; T090). Stage contract in/out; runs only for an "
        "approved video. Checks the channel adapter (channel_mismatch uploads nothing), records the upload intent "
        "(publication_begin_upload, which re-checks the approval and sets the video publishing), makes sure the work "
        "copies of the video, metadata, captions and thumbnail have the approved and stored hashes (int-local-asset), "
        "adopts an earlier upload when an intent exists without a video ID (int-youtube-find-upload), otherwise uploads "
        "with privacyStatus private and never publishAt, stores the YouTube ID at once, then captions and thumbnail "
        "(int-youtube-extras). A used-up quota waits for its reset and notifies. Outputs: youtube_video_id, youtube_url, adopted, "
        "captions_uploaded, thumbnail_applied, thumbnail_error.")
w = Wf("StageUpload00001", "stage-upload", DESC)
head(w, "upload")
w.code("Check input", r"""
return [{ json: { channel_id: $json.channel_id, operation: 'channel_check', method_name: 'channels.list' } }];
""")
w.call("Channel check", YOUTUBE, onError="continueRegularOutput")
w.if_("Channel ok?", "={{ $json.ok === true }}")
w.pg("Begin", load_sql("""publication_begin_upload(v.id) AS begin, c.language, c.made_for_kids, coalesce(v.title, t.title) AS title,
       (SELECT jsonb_object_agg(a.relative_path, jsonb_build_object('sha', a.sha256, 'duration_ms', a.duration_ms))
          FROM assets a WHERE a.video_id = v.id AND a.stored_at IS NOT NULL
           AND a.relative_path IN ('final_video.mp4', 'captions.srt', 'thumbnail.png', 'thumbnail-9x16.png')) AS files"""),
     replacement="={{ [ JSON.stringify($('Validate input').first().json) ] }}")
w.code("Plan files", FAIL_JS + r"""
const r = $json, v = $('Validate input').first().json, b = r.begin;
if (!b || b.ok !== true) return fail(b?.code || 'invalid_input', b?.message || 'the video does not exist on this channel');
const thumb = v.format === 'short' ? 'thumbnail-9x16.png' : 'thumbnail.png', f = r.files || {};
const wanted = [['final_video.mp4', b.approval.video_sha256], ['metadata.json', b.approval.metadata_sha256],
  ['captions.srt', f['captions.srt']?.sha], [thumb, f[thumb]?.sha]];
const missing = wanted.filter(([, sha]) => !sha).map(([p]) => p);
if (missing.length) return fail('missing_input', `not stored: ${missing.join(', ')}`);
return wanted.map(([relative_path, sha256]) => ({ json: { channel_id: v.channel_id, video_id: v.video_id, relative_path, sha256 } }));
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Ensure files", LOCAL, mode="each", onError="continueRegularOutput")
w.code("Files ok", FAIL_JS + r"""
const outs = $input.all().map(i => i.json);
const bad = outs.find(o => o.ok !== true);
if (bad) {
  const e = bad.error || { retryable: true, code: 'file_check_failed', message: 'a file could not be checked' };
  const approved = ['final_video.mp4', 'metadata.json'].includes(bad.relative_path);
  if (e.code === 'file_changed' && approved) return fail('approval_invalid', `${bad.relative_path} is not the approved file`);
  return fail(e.code, e.message, e.retryable !== false);
}
return [{ json: { paths: Object.fromEntries(outs.map(o => [o.relative_path, o.local_path])) } }];
""")
w.if_("Files ok?", "={{ !$json.out }}")
w.read_file("Read metadata", "={{ $json.paths['metadata.json'] }}", onError="continueErrorOutput")
w.from_json("Parse metadata", onError="continueErrorOutput")
w.code("Prepare", r"""
const meta = $json.data || $json, v = $('Validate input').first().json, r = $('Begin').first().json, b = r.begin;
const paths = $('Files ok').first().json.paths, video = r.files['final_video.mp4'];
const tags = (meta.hashtags || []).join(' ');
const description = tags && (meta.description.length + tags.length + 2) <= 5000 ? `${meta.description}\n\n${tags}` : meta.description;
const upload = { channel_id: v.channel_id, operation: 'upload_video', method_name: 'videos.insert', file_path: paths['final_video.mp4'],
  request: { part: 'snippet,status', duration_ms: video.duration_ms },
  metadata: { snippet: { title: meta.title, description, tags: meta.tags || [], categoryId: meta.category_id, defaultLanguage: meta.default_language, defaultAudioLanguage: meta.default_language },
    status: { privacyStatus: 'private', selfDeclaredMadeForKids: r.made_for_kids, containsSyntheticMedia: b.approval.contains_synthetic_media } } };
return [{ json: { uploaded: !!b.publication.youtube_video_id, check_earlier: !!b.prior_intent_at, upload,
  find: { channel_id: v.channel_id, title: meta.title, since: b.prior_intent_at, duration_ms: video.duration_ms } } }];
""")
w.if_("Uploaded already?", "={{ $json.uploaded }}")
w.if_("Check earlier?", "={{ $json.check_earlier }}")
w.code("Find input", "return [{ json: $('Prepare').first().json.find }];")
w.call("Find upload", FIND, onError="continueRegularOutput")
w.if_("Searched?", "={{ $json.ok === true }}")
w.if_("Adopt?", "={{ $json.found === true }}")
w.code("Adopted", "return [{ json: { youtube_video_id: $json.youtube_video_id, adopted: true } }];")
w.code("Upload input", "return [{ json: $('Prepare').first().json.upload }];")
w.call("Upload", YOUTUBE, onError="continueRegularOutput")
w.if_("Sent?", "={{ $json.ok === true && !!$json.response?.id }}")
w.code("Uploaded", "return [{ json: { youtube_video_id: $json.response.id, adopted: false } }];")
w.pg("Record upload", """
SELECT publication_uploaded(($1::jsonb ->> 'video_id')::bigint, $1::jsonb ->> 'youtube_video_id', ($1::jsonb ->> 'adopted')::boolean) AS publication,
       ($1::jsonb ->> 'adopted')::boolean AS adopted;""",
     replacement="={{ [ JSON.stringify({ video_id: $('Validate input').first().json.video_id, ...$json }) ] }}")
w.code("Extras input", r"""
const v = $('Validate input').first().json, r = $('Begin').first().json, paths = $('Files ok').first().json.paths;
const pub = $json.publication || r.begin.publication;
return [{ json: { channel_id: v.channel_id, video_id: v.video_id, format: v.format, youtube_video_id: pub.youtube_video_id, youtube_url: pub.youtube_url,
  language: r.language, captions_path: paths['captions.srt'], thumbnail_path: paths[v.format === 'short' ? 'thumbnail-9x16.png' : 'thumbnail.png'],
  need_captions: !pub.captions_uploaded, need_thumbnail: !pub.thumbnail_applied, adopted: !!$json.adopted } }];
""")
w.call("Extras", EXTRAS, onError="continueRegularOutput")
w.if_("Extras ok?", "={{ $json.ok === true }}")
w.code("Succeeded", r"""
const x = $('Extras input').first().json, r = $json;
return [{ json: { out: { outcome: 'succeeded', error: null, outputs: { youtube_video_id: x.youtube_video_id, youtube_url: x.youtube_url, adopted: x.adopted,
  captions_uploaded: r.captions_uploaded, thumbnail_applied: r.thumbnail_applied, thumbnail_error: r.thumbnail_error } } } }];
""")
w.code("YT failed", YT_FAIL)
w.if_("Deferred?", "={{ $json.out.outcome === 'waiting' }}")
w.code("Deferred notice", r"""
const v = $('Validate input').first().json, o = $json.out;
return [{ json: { kind: 'upload_deferred', channel_id: v.channel_id, video_id: v.video_id, subject: `Video ${v.video_id}: upload waits for the YouTube quota`,
  body_text: `The day's YouTube quota is used up. The upload continues after ${o.outputs.retry_after || 'the next reset'}.` } }];
""")
w.call("Notify deferred", NOTIFY, onError="continueRegularOutput", alwaysOutputData=True)
w.code("Deferred out", "return [{ json: $('YT failed').first().json }];")
tail(w, cap=False)
w.link("Valid?", "Check input", "Output")
w.link("Check input", "Channel check")
w.link("Channel check", "Channel ok?")
w.link("Channel ok?", "Begin", "YT failed")
w.link("Begin", "Plan files", "Normalize db error")
w.link("Plan files", "Planned?")
w.link("Planned?", "Ensure files", "Output")
w.link("Ensure files", "Files ok")
w.link("Files ok", "Files ok?")
w.link("Files ok?", "Read metadata", "Output")
w.link("Read metadata", "Parse metadata", "Step failed")
w.link("Parse metadata", "Prepare", "Step failed")
w.link("Prepare", "Uploaded already?")
w.link("Uploaded already?", "Extras input", "Check earlier?")
w.link("Check earlier?", "Find input", "Upload input")
w.link("Find input", "Find upload")
w.link("Find upload", "Searched?")
w.link("Searched?", "Adopt?", "YT failed")
w.link("Adopt?", "Adopted", "Upload input")
w.link("Adopted", "Record upload")
w.link("Upload input", "Upload")
w.link("Upload", "Sent?")
w.link("Sent?", "Uploaded", "YT failed")
w.link("Uploaded", "Record upload")
w.link("Record upload", "Extras input", "Normalize db error")
w.link("Extras input", "Extras")
w.link("Extras", "Extras ok?")
w.link("Extras ok?", "Succeeded", "YT failed")
w.link("YT failed", "Deferred?")
w.link("Deferred?", "Deferred notice", "Output")
w.link("Deferred notice", "Notify deferred")
w.link("Notify deferred", "Deferred out")
w.link("Deferred out", "Output")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-upload.json")

# ================================================================================================ stage-publish
DESC = ("Stage publish (FR-1303, FR-1305, FR-1307, BR-1302; T091, T092). Stage contract in/out. Waits (publish_poll_seconds) "
        "until YouTube finished processing the private upload, checks the approval and both hashes again immediately before "
        "any privacy change (approval_invalid: nothing is changed, the video stays private and fails), then applies the "
        "choice: publish now makes it public; publish at a time sets publishAt on the private video (public now if the time "
        "has passed); keep private changes nothing. Records the publication, rewrites the channel manifest and notifies. "
        "Outputs: publication_status, youtube_url, publish_at, notified, notification_error.")
w = Wf("StagePublish0001", "stage-publish", DESC)
head(w, "publish")
w.pg("Load", load_sql("""publication_check(v.id) AS chk, (setting('publish_poll_seconds') #>> '{}')::int AS poll_seconds, c.made_for_kids"""))
w.code("Plan", FAIL_JS + r"""
const r = $json;
if (!r.input) return fail('invalid_input', 'the video does not exist on this channel');
const c = r.chk || {};
if (c.ok !== true) return fail(c.code || 'approval_invalid', c.message || 'the approval check failed');
const id = c.publication?.youtube_video_id;
if (!id) return fail('upload_missing', 'the video has not been uploaded');
return [{ json: { channel_id: r.input.channel_id, operation: 'api_request', method_name: 'videos.list',
  request: { method: 'GET', path: 'videos', query: { part: 'status,processingDetails', id } } } }];
""")
w.if_("Planned?", "={{ !$json.out }}")
w.call("Status", YOUTUBE, onError="continueRegularOutput")
w.if_("Answered?", "={{ $json.ok === true }}")
w.code("Processing", FAIL_JS + r"""
const r = $('Load').first().json, id = r.chk.publication.youtube_video_id, item = $json.response?.items?.[0];
if (!item) return fail('video_missing', `YouTube does not return video ${id}`);
const p = item.processingDetails?.processingStatus, u = item.status?.uploadStatus;
if (['failed', 'terminated'].includes(p) || ['failed', 'rejected', 'deleted'].includes(u)) return fail('processing_failed', `YouTube could not process video ${id} (${p || u})`);
if (p === 'succeeded' || u === 'processed') return [{ json: { video_id: r.input.video_id } }];
return [{ json: { out: { outcome: 'waiting', external_job_id: id, poll_after_seconds: r.poll_seconds, error: null, outputs: { processing_status: p || u || 'unknown' } } } }];
""")
w.if_("Ready?", "={{ !$json.out }}")
w.pg("Recheck", """
SELECT publication_check(($1::jsonb ->> 'video_id')::bigint) AS chk;""")
w.code("Apply", FAIL_JS + r"""
const c = $json.chk, r = $('Load').first().json, v = $('Validate input').first().json;
if (c.ok !== true) return fail('approval_invalid', c.message || 'the approval is no longer valid');
const a = c.approval, id = c.publication.youtube_video_id;
let target = a.decision === 'approve_publish_now' ? 'public' : a.decision === 'approve_keep_private' ? 'private' : 'scheduled';
if (target === 'scheduled' && !(Date.parse(a.publish_at) > Date.now() + 60000)) target = 'public';
const publish_at = target === 'scheduled' ? new Date(a.publish_at).toISOString() : null;
const status = { privacyStatus: target === 'public' ? 'public' : 'private', selfDeclaredMadeForKids: r.made_for_kids, containsSyntheticMedia: a.contains_synthetic_media };
if (publish_at) status.publishAt = publish_at;
return [{ json: { target, publish_at, video_id: v.video_id, change: target !== 'private',
  channel_id: v.channel_id, operation: 'api_request', method_name: 'videos.update',
  request: { method: 'PUT', path: 'videos', query: { part: 'status' }, body: { id, status } } } }];
""")
w.if_("Apply?", "={{ !$json.out }}")
w.if_("Change?", "={{ $json.change }}")
w.call("Update privacy", YOUTUBE, onError="continueRegularOutput")
w.if_("Updated?", "={{ $json.ok === true }}")
w.pg("Complete", """
SELECT publication_complete(($1::jsonb ->> 'video_id')::bigint, $1::jsonb ->> 'target', ($1::jsonb ->> 'publish_at')::timestamptz) AS publication,
       v.title, v.channel_id, to_char(v.production_date, 'YYYY-MM-DD') AS production_date, c.display_name,
       to_char(($1::jsonb ->> 'publish_at')::timestamptz AT TIME ZONE z.tz, 'FMDD Mon YYYY, HH24:MI') || ' (' || z.tz || ')' AS publish_at_local
  FROM videos v JOIN channels c ON c.id = v.channel_id, (SELECT setting('timezone') #>> '{}' AS tz) z
 WHERE v.id = ($1::jsonb ->> 'video_id')::bigint;""",
     replacement="={{ [ JSON.stringify($('Apply').first().json) ] }}")
w.code("Manifest input", "return [{ json: { channel_id: $json.channel_id, date: $json.production_date } }];")
w.call("Manifest", MANIFEST, onError="continueRegularOutput", alwaysOutputData=True)
w.code("Notify input", r"""
const r = $('Complete').first().json, p = r.publication, v = $('Validate input').first().json;
const what = p.status === 'public' ? 'is public' : p.status === 'scheduled' ? `is scheduled for ${r.publish_at_local || p.publish_at}` : 'is uploaded and kept private';
return [{ json: { kind: 'published', channel_id: v.channel_id, video_id: v.video_id, subject: `${r.display_name}: "${r.title}" ${what}`,
  body_text: `"${r.title}" on ${r.display_name} ${what}.\n\nYouTube: ${p.youtube_url}` } }];
""")
w.call("Notify", NOTIFY, onError="continueRegularOutput", alwaysOutputData=True)
w.code("Succeeded", r"""
const p = $('Complete').first().json.publication, n = $json;
const sent = n.ok === true;
return [{ json: { out: { outcome: 'succeeded', error: null, outputs: { publication_status: p.status, youtube_url: p.youtube_url, publish_at: p.publish_at,
  notified: sent, notification_error: sent ? null : String(n.error?.message || n.error?.code || 'the notification was not sent').slice(0, 300) } } } }];
""")
w.code("YT failed", YT_FAIL)
tail(w, cap=False, step=False)
w.link("Valid?", "Load", "Output")
w.link("Load", "Plan", "Normalize db error")
w.link("Plan", "Planned?")
w.link("Planned?", "Status", "Output")
w.link("Status", "Answered?")
w.link("Answered?", "Processing", "YT failed")
w.link("Processing", "Ready?")
w.link("Ready?", "Recheck", "Output")
w.link("Recheck", "Apply", "Normalize db error")
w.link("Apply", "Apply?")
w.link("Apply?", "Change?", "Output")
w.link("Change?", "Update privacy", "Complete")
w.link("Update privacy", "Updated?")
w.link("Updated?", "Complete", "YT failed")
w.link("Complete", "Manifest input", "Normalize db error")
w.link("Manifest input", "Manifest")
w.link("Manifest", "Notify input")
w.link("Notify input", "Notify")
w.link("Notify", "Succeeded")
w.link("YT failed", "Output")
w.link("Succeeded", "Output")
w.write("workflows/stage/stage-publish.json")
