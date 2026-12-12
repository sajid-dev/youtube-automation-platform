"""T100: free disk space and removal of a finished video's working folder (only that kind of folder)."""

from __future__ import annotations


def test_disk_reports_free_space(work, client):
    body = client.get("/disk").json()
    assert 0 < body["free_bytes"] <= body["total_bytes"]


def test_only_a_video_folder_can_be_removed(work, client):
    folder = work / "cooking" / "2001-01-01" / "video-001-bread"
    (folder / "images").mkdir(parents=True)
    (folder / "images" / "scene-01.png").write_bytes(b"x")
    for path in (str(work), str(work / "cooking"), str(work / "cooking" / "2001-01-01"), str(folder / "images"),
                 str(work / "_mock_drive"), "/etc"):
        assert client.post("/workdirs/remove", json={"path": path}).json()["code"] == "invalid_path", path
    assert folder.is_dir()
    assert client.post("/workdirs/remove", json={"path": str(folder)}).json() == {"path": str(folder), "removed": True}
    assert not folder.exists() and (work / "cooking").is_dir()
    assert client.post("/workdirs/remove", json={"path": str(folder)}).json()["removed"] is False
