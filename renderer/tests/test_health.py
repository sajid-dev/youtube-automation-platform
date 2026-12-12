from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_ok_and_ffmpeg_version():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["ffmpeg_version"].startswith("ffmpeg version ")
    assert body["running_job"] is None


def test_unknown_path_is_404():
    client = TestClient(app)
    assert client.get("/does-not-exist").status_code == 404
