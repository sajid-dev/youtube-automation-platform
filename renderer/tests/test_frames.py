from PIL import Image

from .conftest import clip


def post(client, work, **over):
    body = {"video_path": str(work / "v.mp4"), "output_dir": str(work / "compliance"), **over}
    return client.post("/contact-sheets", json=body)


def test_one_frame_a_second_on_4x4_sheets(client, work):
    clip(work / "v.mp4", 18, 320, 180, audio=False)
    (work / "compliance").mkdir()
    (work / "compliance" / "sheet_009.jpg").write_bytes(b"old")
    r = post(client, work).json()
    assert (r["interval_ms"], r["frames"]) == (1000, 18)
    assert r["sheets"] == [f"{work}/compliance/sheet_001.jpg", f"{work}/compliance/sheet_002.jpg"]
    assert not (work / "compliance" / "sheet_009.jpg").exists()
    assert Image.open(r["sheets"][0]).size == (1280, 720)


def test_the_interval_grows_so_the_frames_stay_under_the_limit(client, work):
    clip(work / "v.mp4", 10, 180, 320, audio=False)
    r = post(client, work, max_frames=4).json()
    assert (r["interval_ms"], r["frames"], len(r["sheets"])) == (2500, 4, 1)
    assert Image.open(r["sheets"][0]).size == (720, 1280)


def test_paths_outside_the_work_volume_are_refused(client, work):
    clip(work / "v.mp4", 1, 320, 180, audio=False)
    assert post(client, work, output_dir="/tmp/elsewhere").json()["code"] == "invalid_path"
    assert post(client, work, video_path="/etc/hosts").json()["code"] == "invalid_path"
