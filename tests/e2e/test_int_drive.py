"""T029-T031: int-drive-folder and int-drive-file in mock mode (live Drive is not exercised here)."""

from __future__ import annotations

import hashlib

from tests.e2e.conftest import assert_error


def drive_root(ch: dict) -> str:
    return "Channels/" + ch["display_name"].replace(" ", "-")


# ---- int-drive-folder -------------------------------------------------------------------------
def test_ensure_folder_is_idempotent_and_creates_parents(h):
    ch = h.channel()
    path = drive_root(ch) + "/Brand"
    first = h.one("drive_folder", {"channel_id": ch["id"], "path": path})
    second = h.one("drive_folder", {"channel_id": ch["id"], "path": path})
    assert first["ok"] is True and first["folder_id"] == second["folder_id"]
    rows = h.q(f"SELECT path, channel_id FROM drive_folders WHERE path IN "
               f"('YouTube-Automation', 'Channels', '{drive_root(ch)}', '{path}') ORDER BY path")
    assert [r["path"] for r in rows] == sorted(["YouTube-Automation", "Channels", drive_root(ch), path])
    glob = h.val("SELECT id FROM channels WHERE slug = '_global'")
    owners = {r["path"]: r["channel_id"] for r in rows}
    assert owners["Channels"] == glob and owners[path] == ch["id"] and owners[drive_root(ch)] == ch["id"]
    assert h.val(f"SELECT count(*) FROM drive_folders WHERE path = '{path}'") == 1
    parent = h.val(f"SELECT p.path FROM drive_folders f JOIN drive_folders p ON p.id = f.parent_id WHERE f.path = '{path}'")
    assert parent == drive_root(ch)


def test_other_channels_path_is_refused(h):
    a, b = h.channel(), h.channel()
    out = h.one("drive_folder", {"channel_id": a["id"], "path": drive_root(b) + "/Brand"})
    assert_error(out, "invalid_path", retryable=False)
    for bad in ["Channels/../x", "/abs", "Daily-Summaries", drive_root(a) + "/../x"]:
        assert_error(h.one("drive_folder", {"channel_id": a["id"], "path": bad}), "invalid_path")
    assert h.val(f"SELECT count(*) FROM drive_folders WHERE path LIKE '{drive_root(b)}%'") == 0


def test_drive_unavailable_is_retryable_and_records_nothing(h):
    ch = h.channel()
    with h.drive_mode("mock_unavailable"):
        out = h.one("drive_folder", {"channel_id": ch["id"], "path": drive_root(ch) + "/Brand"})
        chk = h.one("drive_folder", {"operation": "check"})
    assert_error(out, "drive_unavailable", retryable=True)
    assert_error(chk, "drive_unavailable", retryable=True)
    assert h.val(f"SELECT count(*) FROM drive_folders WHERE channel_id = {ch['id']}") == 0
    assert h.one("drive_folder", {"operation": "check"})["ok"] is True


# ---- int-drive-file ---------------------------------------------------------------------------
def _video_with_file(h, content: bytes, rel: str = "script/script.json"):
    ch = h.channel()
    vid = h.video(ch["id"])
    work = h.val(f"SELECT video_work_dir({vid})")
    h.work_file(f"{work}/{rel}", content)
    return ch, vid, work


def test_store_records_asset_and_restore_in_place(h):
    ch, vid, work = _video_with_file(h, b'{"v": 1}')
    req = {"operation": "store", "video_id": vid, "asset_type": "script", "relative_path": "script/script.json",
           "mime_type": "application/json", "provider": "mock", "model": "mock-1", "prompt_version": "script/write.v1"}
    first = h.one("drive_file", req)
    assert first["ok"] is True, first
    assert first["version"] == 1 and first["sha256"] == hashlib.sha256(b'{"v": 1}').hexdigest()
    assert first["bytes"] == 8

    h.work_file(f"{work}/script/script.json", b'{"v": 2, "x": true}')
    second = h.one("drive_file", req)
    assert second["ok"] is True and second["version"] == 2
    assert second["drive_file_id"] == first["drive_file_id"] and second["asset_id"] == first["asset_id"]
    row = h.q(f"SELECT sha256, bytes, stored_at IS NOT NULL AS stored, provider, model, prompt_version, mime_type "
              f"FROM assets WHERE id = {second['asset_id']}")[0]
    assert row == {"sha256": hashlib.sha256(b'{"v": 2, "x": true}').hexdigest(), "bytes": 19, "stored": True,
                   "provider": "mock", "model": "mock-1", "prompt_version": "script/write.v1",
                   "mime_type": "application/json"}
    # The video's own folder: Channels/<Name>/Daily-Production/<date>/video-NNN-<topic>/script
    folder = h.val(f"SELECT video_drive_path({vid})")
    assert folder.startswith(drive_root(ch) + "/Daily-Production/") and "/video-" in folder
    assert h.val(f"SELECT count(*) FROM drive_folders WHERE path = '{folder}/script' AND channel_id = {ch['id']}") == 1
    assert h.val(f"SELECT drive_folder_id FROM videos WHERE id = {vid}") == \
        h.val(f"SELECT drive_folder_id FROM drive_folders WHERE path = '{folder}'")


def test_download_restores_deleted_working_file(h):
    _, vid, work = _video_with_file(h, b"narration text", rel="voiceover.txt")
    stored = h.one("drive_file", {"operation": "store", "video_id": vid, "asset_type": "intermediate",
                                  "relative_path": "voiceover.txt"})
    assert stored["ok"] is True, stored
    h.remove_work_file(f"{work}/voiceover.txt")
    out = h.one("drive_file", {"operation": "download", "video_id": vid, "asset_type": "intermediate",
                               "relative_path": "voiceover.txt"})
    assert out["ok"] is True, out
    assert h.read_work_file(f"{work}/voiceover.txt") == b"narration text"


def test_store_while_drive_unavailable_records_nothing(h):
    _, vid, _ = _video_with_file(h, b"abc", rel="notes.txt")
    with h.drive_mode("mock_unavailable"):
        out = h.one("drive_file", {"operation": "store", "video_id": vid, "asset_type": "intermediate",
                                   "relative_path": "notes.txt"})
    assert_error(out, "drive_unavailable", retryable=True)
    assert h.val(f"SELECT count(*) FROM assets WHERE video_id = {vid} AND stored_at IS NOT NULL") == 0


def test_store_refuses_paths_outside_the_video_folder(h):
    _, vid, _ = _video_with_file(h, b"abc", rel="notes.txt")
    for rel in ["../other/notes.txt", "/etc/passwd", "a/../../b", ""]:
        out = h.one("drive_file", {"operation": "store", "video_id": vid, "asset_type": "intermediate",
                                   "relative_path": rel})
        assert_error(out, "invalid_path" if rel else "invalid_path", retryable=False)
    out = h.one("drive_file", {"operation": "store", "video_id": vid, "asset_type": "intermediate",
                               "relative_path": "notes.txt", "local_path": "/data/prompts/README.md"})
    assert_error(out, "invalid_path")


def test_store_missing_local_file(h):
    _, vid, _ = _video_with_file(h, b"abc", rel="notes.txt")
    out = h.one("drive_file", {"operation": "store", "video_id": vid, "asset_type": "intermediate",
                               "relative_path": "missing.txt"})
    assert_error(out, "file_missing", retryable=False)


def test_store_channel_brand_file(h):
    ch = h.channel()
    h.work_file(f"/work/{ch['slug']}/brand/logo.png", b"\x89PNG fake")
    out = h.one("drive_file", {"operation": "store_channel_file", "channel_id": ch["id"], "folder": "Brand",
                               "file_name": "logo.png", "local_path": f"/work/{ch['slug']}/brand/logo.png"})
    assert out["ok"] is True and out["drive_file_id"], out
    assert out["sha256"] == hashlib.sha256(b"\x89PNG fake").hexdigest()
    assert h.val(f"SELECT channel_id FROM drive_folders WHERE path = '{drive_root(ch)}/Brand'") == ch["id"]
    bad = h.one("drive_file", {"operation": "store_channel_file", "channel_id": ch["id"], "folder": "Secrets",
                               "file_name": "x", "local_path": f"/work/{ch['slug']}/brand/logo.png"})
    assert_error(bad, "invalid_path")
