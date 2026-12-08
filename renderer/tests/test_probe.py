"""T058: /probe, /image-check and /image-fit (contracts/renderer-api.yaml)."""

import hashlib
import os

import pytest
from PIL import Image

from tests.conftest import clip, picture, tone


def test_probe_audio_reports_duration_loudness_and_silence(client, work):
    path = tone(work / "a.mp3", 3.0, volume_db=-20)
    body = client.post("/probe", json={"path": path}).json()
    assert abs(body["duration_ms"] - 3000) <= 60
    assert body["has_audio"] is True and abs(body["audio_duration_ms"] - 3000) <= 60
    assert body["width"] is None and body["video_codec"] is None
    assert -48 < body["integrated_lufs"] < -36  # -18 dBFS sine at -20 dB
    assert body["max_silence_ms"] == 0
    assert body["decodes_fully"] is True
    assert body["bytes"] == os.path.getsize(path)
    assert body["sha256"] == hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_probe_video_reports_dimensions_fps_and_codec(client, work):
    path = clip(work / "c.mp4", 2.0, 320, 568)
    body = client.post("/probe", json={"path": path}).json()
    assert (body["width"], body["height"], body["fps"], body["video_codec"]) == (320, 568, 30.0, "h264")
    assert abs(body["duration_ms"] - 2000) <= 100 and body["has_audio"] is True and body["decodes_fully"] is True


def test_probe_measures_the_longest_silence(client, work):
    a = tone(work / "t.wav", 1.0, fmt="wav")
    from tests.conftest import ffmpeg
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1.2", str(work / "s.wav"))
    ffmpeg("-i", a, "-i", str(work / "s.wav"), "-i", a, "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1",
           str(work / "gap.wav"))
    body = client.post("/probe", json={"path": str(work / "gap.wav")}).json()
    assert 1100 <= body["max_silence_ms"] <= 1300


def test_probe_image_has_no_duration(client, work):
    body = client.post("/probe", json={"path": picture(work / "p.png", 64, 32)}).json()
    assert (body["width"], body["height"], body["duration_ms"], body["has_audio"]) == (64, 32, 0, False)


def test_probe_flags_a_truncated_file(client, work):
    good = clip(work / "c.mp4", 2.0, 320, 240, audio=False)
    data = open(good, "rb").read()
    bad = work / "bad.mp4"
    bad.write_bytes(data[: len(data) // 2])
    resp = client.post("/probe", json={"path": str(bad)})
    assert resp.status_code == 422 or resp.json()["decodes_fully"] is False


def test_probe_garbage_is_an_ffmpeg_error(client, work):
    (work / "x.mp3").write_bytes(b"not audio at all" * 10)
    resp = client.post("/probe", json={"path": str(work / "x.mp3")})
    assert resp.status_code == 422 and resp.json()["code"] == "ffmpeg_failed" and resp.json()["retryable"] is False


@pytest.mark.parametrize("path", ["/etc/passwd", "relative.mp3", "{root}/../x.mp3", "{root}/missing.mp3"])
def test_probe_refuses_paths_outside_work_or_missing(client, work, path):
    resp = client.post("/probe", json={"path": path.format(root=work)})
    assert resp.status_code == 422
    assert resp.json()["code"] == ("missing_input" if "missing" in path else "invalid_path")


def test_probe_refuses_a_symlink_to_a_file_outside_work(client, work, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.mp3"
    tone(outside, 0.5)
    os.symlink(outside, work / "link.mp3")
    assert client.post("/probe", json={"path": str(work / "link.mp3")}).json()["code"] == "invalid_path"


def test_image_check_accepts_a_usable_image(client, work):
    body = client.post("/image-check", json={"path": picture(work / "i.png", 90, 160), "expected_width": 90,
                                             "expected_height": 160}).json()
    assert body == {"ok": True, "issues": []}


def test_image_check_reports_wrong_size_and_blank(client, work):
    body = client.post("/image-check", json={"path": picture(work / "b.png", 90, 160, blank=True),
                                             "expected_width": 160, "expected_height": 90}).json()
    assert body["ok"] is False and len(body["issues"]) == 2
    assert any("160x90" in i for i in body["issues"]) and any("blank" in i for i in body["issues"])


def test_image_fit_scales_and_crops_a_jpeg_to_png_of_the_exact_size(client, work):
    # An aspect-ratio provider's picture: 16:9 but not 1920x1080, and a JPEG behind a .png name.
    Image.open(picture(work / "src.png", 1376, 768)).save(work / "g.png", format="JPEG")
    body = client.post("/image-fit", json={"path": str(work / "g.png"), "width": 1920, "height": 1080}).json()
    assert body["changed"] is True and (body["source_width"], body["source_height"], body["source_format"]) == (1376, 768, "JPEG")
    with Image.open(work / "g.png") as img:
        assert img.format == "PNG" and img.size == (1920, 1080)
    check = client.post("/image-check", json={"path": str(work / "g.png"), "expected_width": 1920, "expected_height": 1080}).json()
    assert check == {"ok": True, "issues": []}


def test_image_fit_crops_another_aspect_and_leaves_a_fitting_png_alone(client, work):
    body = client.post("/image-fit", json={"path": picture(work / "sq.png", 400, 400), "width": 90, "height": 160}).json()
    assert body["changed"] is True
    with Image.open(work / "sq.png") as img:
        assert img.size == (90, 160)
    before = (work / "sq.png").read_bytes()
    again = client.post("/image-fit", json={"path": str(work / "sq.png"), "width": 90, "height": 160}).json()
    assert again["changed"] is False and (work / "sq.png").read_bytes() == before


def test_image_fit_refuses_an_unreadable_file_and_paths_outside_work(client, work):
    (work / "x.png").write_bytes(b"not an image")
    assert client.post("/image-fit", json={"path": str(work / "x.png"), "width": 10, "height": 10}).json()["code"] == "invalid_input"
    assert client.post("/image-fit", json={"path": "/etc/hosts", "width": 10, "height": 10}).json()["code"] == "invalid_path"


def test_image_check_reports_an_unreadable_file(client, work):
    (work / "n.png").write_bytes(b"\x89PNG broken")
    body = client.post("/image-check", json={"path": str(work / "n.png"), "expected_width": 1,
                                             "expected_height": 1}).json()
    assert body["ok"] is False and "not a readable image" in body["issues"][0]


def test_missing_fields_are_invalid_spec(client):
    resp = client.post("/image-check", json={"path": "/work/x.png"})
    assert resp.status_code == 422 and resp.json()["code"] == "invalid_spec"
