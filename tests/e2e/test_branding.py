"""T075/T082: the channel's brand logo and font reach the thumbnail and the render; a missing local copy is
restored from the channel's Drive Brand folder, and one channel can never fetch another's file."""

from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import uuid
import zlib

from tests.conftest import TEST_COMPOSE
from tests.e2e.test_production_m5 import outputs, produce, work_json
from tests.e2e.test_scheduling import due_video, food_channel, runs

BRAND_FILE = "IntBrandFile0001"
FONT_IN_RENDERER = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def png(size: int = 64) -> bytes:
    """A solid red square."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + b"\xc0\x20\x20" * size for _ in range(size))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def font() -> bytes:
    return subprocess.run([*TEST_COMPOSE, "exec", "-T", "renderer", "cat", FONT_IN_RENDERER], check=True,
                          capture_output=True, timeout=60).stdout


def add_brand(h, ch: dict, kind: str, name: str, content: bytes) -> str:
    """Stores a brand file as onboarding does and records it in channels.branding."""
    local = f"/work/{ch['slug']}/brand/{name}"
    h.work_file(local, content)
    out = h.one("drive_file", {"operation": "store_channel_file", "channel_id": ch["id"], "folder": "Brand",
                               "file_name": name, "local_path": local})
    assert out["ok"] is True, out
    entry = json.dumps({kind: {"drive_file_id": out["drive_file_id"], "file_name": name, "sha256": out["sha256"]}})
    h.exec(f"UPDATE channels SET branding = branding || '{entry}'::jsonb WHERE id = {ch['id']};")
    return local


def brand(h, channel_id: int, kind: str) -> dict:
    return h.one(BRAND_FILE, {"channel_id": channel_id, "kind": kind})


def test_channel_without_brand_files_has_none(h):
    ch = h.active_channel()
    assert brand(h, ch["id"], "logo") == {"ok": True, "kind": "logo", "path": None, "sha256": None, "note": "no file", "error": None}


def test_missing_local_copy_is_restored_from_drive(h):
    ch = h.active_channel()
    content = png()
    local = add_brand(h, ch, "logo", f"logo-{uuid.uuid4().hex[:6]}.png", content)
    assert brand(h, ch["id"], "logo")["path"] == local
    h.remove_work_file(local)
    out = brand(h, ch["id"], "logo")
    assert out["ok"] is True and out["note"] == "downloaded", out
    assert hashlib.sha256(h.read_work_file(local)).hexdigest() == out["sha256"] == hashlib.sha256(content).hexdigest()


def test_svg_logo_is_not_passed_on(h):
    ch = h.active_channel()
    add_brand(h, ch, "logo", "logo-mark.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    assert brand(h, ch["id"], "logo")["path"] is None


def test_another_channels_file_cannot_be_downloaded(h):
    a, b = h.active_channel(), h.active_channel()
    add_brand(h, a, "logo", "logo-only-a.png", png())
    out = h.one("drive_file", {"operation": "download_channel_file", "channel_id": b["id"], "file_name": "logo-only-a.png",
                               "local_path": f"/work/{b['slug']}/brand/logo-only-a.png"})
    assert out["ok"] is False and out["error"]["code"] == "not_found", out


def test_produced_short_carries_the_logo_and_font(h):
    ch = food_channel(h)
    logo = add_brand(h, ch, "logo", "logo-brand.png", png())
    add_brand(h, ch, "font", "font-brand.ttf", font())
    v = due_video(h, ch, "short")
    assert produce(h, v)["status"] == "ready_for_review", runs(h, v)
    thumb = outputs(h, v, "thumbnail")
    assert thumb["logo"] is True and thumb["font"] is True
    spec = work_json(h, v, "intermediate/render_spec.json")
    assert spec["branding"] == {"logo_path": logo, "logo_corner": "top_right"}
