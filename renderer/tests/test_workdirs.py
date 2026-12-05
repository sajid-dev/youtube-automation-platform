import os

import pytest
from fastapi.testclient import TestClient

from app import common, main


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "WORK_ROOT", str(tmp_path))
    return TestClient(main.app), tmp_path


def test_creates_nested_folder_idempotently(client):
    c, root = client
    path = f"{root}/chan/2026-12-03/video-001-x/script"
    first = c.post("/workdirs", json={"path": path})
    assert first.status_code == 200 and first.json() == {"path": path, "created": True}
    assert os.path.isdir(path)
    again = c.post("/workdirs", json={"path": path + "/"})
    assert again.status_code == 200 and again.json()["created"] is False


@pytest.mark.parametrize("suffix", ["/../etc", "/a/./b", "/a//b", "/a b", "", "/a/..", "/$x"])
def test_refuses_unsafe_paths(client, suffix):
    c, root = client
    resp = c.post("/workdirs", json={"path": f"{root}{suffix}"})
    assert resp.status_code == 422
    assert resp.json()["code"] == "invalid_path" and resp.json()["retryable"] is False


def test_refuses_paths_outside_work_root(client):
    c, root = client
    for path in ["/etc/x", f"{root}x/y", "relative/path"]:
        assert c.post("/workdirs", json={"path": path}).json()["code"] == "invalid_path"


def test_refuses_symlink_escape(client, tmp_path_factory):
    c, root = client
    outside = tmp_path_factory.mktemp("outside")
    os.symlink(outside, f"{root}/link")
    resp = c.post("/workdirs", json={"path": f"{root}/link/sub"})
    assert resp.status_code == 422
    assert not os.path.exists(f"{outside}/sub")
