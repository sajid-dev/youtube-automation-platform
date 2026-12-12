"""T122: local asset previews are safe (FR-1711, contracts/web-app.md asset route)."""

from __future__ import annotations

from tests.web.conftest import VIDEO_BYTES, drive_file_id


def test_requires_a_session(anon, assets):
    assert anon.get(f"/api/assets/{assets['final_video.mp4']}/file").status == 401


def test_serves_the_whole_file_with_safe_headers(client, assets):
    r = client.get(f"/api/assets/{assets['final_video.mp4']}/file")
    assert r.status == 200 and r.body == VIDEO_BYTES
    assert r.headers["content-type"] == "video/mp4"
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["content-disposition"] == "inline"
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_range_request_returns_206_with_the_right_bytes(client, assets):
    r = client.get(f"/api/assets/{assets['final_video.mp4']}/file", headers={"Range": "bytes=10-19"})
    assert r.status == 206 and r.body == VIDEO_BYTES[10:20]
    assert r.headers["content-range"] == "bytes 10-19/100"
    tail = client.get(f"/api/assets/{assets['final_video.mp4']}/file", headers={"Range": "bytes=-5"})
    assert tail.status == 206 and tail.body == VIDEO_BYTES[-5:]
    bad = client.get(f"/api/assets/{assets['final_video.mp4']}/file", headers={"Range": "bytes=500-"})
    assert bad.status == 416 and bad.headers["content-range"] == "bytes */100"


def test_symlink_leaving_work_is_refused(client, assets):
    r = client.get(f"/api/assets/{assets['escape.json']}/file")
    assert r.status == 403 and r.json()["code"] == "path_not_allowed"
    assert b"root:" not in r.body


def test_disallowed_type_is_refused(client, assets):
    r = client.get(f"/api/assets/{assets['page.html']}/file")
    assert r.status == 415 and b"not allowed</h1>" not in r.body


def test_missing_file_is_404_and_the_page_offers_drive(client, assets, fixture):
    r = client.get(f"/api/assets/{assets['thumbnail.png']}/file")
    assert r.status == 404 and r.json()["code"] == "file_missing"
    page = client.get(f"/videos/{fixture['video']}/content")
    assert f"https://drive.google.com/file/d/{drive_file_id(fixture)}/view" in page.text


def test_unknown_or_malformed_ids(client):
    assert client.get("/api/assets/999999999/file").status == 404
    assert client.get("/api/assets/1%20OR%201=1/file").status == 404
