"""T061: /thumbnail composes 1280x720 under 2 MB."""

import os

from PIL import Image

from tests.conftest import picture


def test_thumbnail_is_1280x720_and_under_2mb(client, work):
    bg = picture(work / "bg.png", 1080, 1920)
    out = f"{work}/thumbnail.png"
    body = client.post("/thumbnail", json={"background_path": bg, "text": "Why bread browns",
                                           "output_path": out,
                                           "branding": {"primary_color": "#FFDD00", "accent_color": "#111111"}}).json()
    assert body["width"] == 1280 and body["height"] == 720 and body["bytes"] == os.path.getsize(out)
    assert body["bytes"] <= 2 * 1024 * 1024
    with Image.open(out) as img:
        assert img.size == (1280, 720)


def test_noisy_background_still_fits_the_byte_limit(client, work):
    noise = Image.effect_noise((1920, 1080), 90).convert("RGB")
    noise.save(work / "noise.png")
    body = client.post("/thumbnail", json={"background_path": str(work / "noise.png"), "text": "Static",
                                           "output_path": f"{work}/t.png"}).json()
    assert body["bytes"] <= 2 * 1024 * 1024


def test_logo_and_jpeg_output(client, work):
    bg = picture(work / "bg.png", 1920, 1080)
    logo = picture(work / "logo.png", 200, 200)
    body = client.post("/thumbnail", json={"background_path": bg, "text": "Salt myths",
                                           "output_path": f"{work}/t.jpg", "branding": {"logo_path": logo}}).json()
    assert body["path"].endswith(".jpg")
    with Image.open(body["path"]) as img:
        assert img.format == "JPEG" and img.size == (1280, 720)


def test_long_text_wraps_onto_several_lines(client, work):
    bg = picture(work / "bg.png", 1920, 1080)
    body = client.post("/thumbnail", json={"background_path": bg, "text": "The surprising science of sourdough",
                                           "output_path": f"{work}/t.png"}).json()
    assert body["lines"] >= 2


def test_text_over_forty_characters_is_rejected(client, work):
    bg = picture(work / "bg.png", 640, 360)
    resp = client.post("/thumbnail", json={"background_path": bg, "text": "x" * 41, "output_path": f"{work}/t.png"})
    assert resp.status_code == 422 and resp.json()["code"] == "invalid_spec"


def test_a_single_word_too_wide_to_fit_is_rejected(client, work):
    bg = picture(work / "bg.png", 640, 360)
    resp = client.post("/thumbnail", json={"background_path": bg, "text": "W" * 40, "output_path": f"{work}/t.png"})
    assert resp.status_code == 422 and "does not fit" in resp.json()["message"]


def test_bad_colours_paths_and_formats(client, work):
    bg = picture(work / "bg.png", 640, 360)
    base = {"background_path": bg, "text": "Hi", "output_path": f"{work}/t.png"}
    assert client.post("/thumbnail", json={**base, "branding": {"primary_color": "yellow"}}).json()["code"] == "invalid_spec"
    assert client.post("/thumbnail", json={**base, "output_path": f"{work}/t.gif"}).json()["code"] == "invalid_spec"
    assert client.post("/thumbnail", json={**base, "background_path": "/etc/hosts"}).json()["code"] == "invalid_path"
    assert client.post("/thumbnail", json={**base, "branding": {"font_path": bg}}).json()["code"] == "invalid_spec"
