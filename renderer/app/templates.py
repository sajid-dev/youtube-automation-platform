"""Rendering templates for the two formats (plan.md §8; T079).

A template fixes the frame size, frame rate, how far the camera moves for each motion, the on-screen text
style, and the logo size. Segments are built from these values only, so the same scene always renders
the same way (FR-905).
"""

from __future__ import annotations

import os
import textwrap

FPS = 30
TEMPLATES = {
    "short": {"width": 1080, "height": 1920, "text_chars": 22, "text_y": 0.12},
    "long": {"width": 1920, "height": 1080, "text_chars": 40, "text_y": 0.08},
}
MOTIONS = ("zoom_in", "zoom_out", "pan_left", "pan_right", "none")
ZOOM = 0.15          # zoom_in / zoom_out end 15 % closer / start 15 % closer; pans run at this zoom
PRESCALE = 2         # stills are enlarged before the camera moves, so its steps stay below one pixel
TEXT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
LOGO_WIDTH = 0.12    # of the frame width
MARGIN = 0.03        # of the frame width
TEMPLATE_VERSION = 1  # part of every segment's cache key: change it when the look changes


def stub_mode() -> bool:
    """Test stack only (RENDER_STUB=1 in docker-compose.test.yml): every scene is a flat colour and nothing is
    drawn or burned in, so end-to-end tests do not pay for real pictures. Frame size, frame count, duration,
    audio, jobs and the segment cache behave as in a real render."""
    return os.environ.get("RENDER_STUB") == "1"


def template(fmt: str) -> dict:
    return TEMPLATES[fmt]


def cover(width: int, height: int) -> str:
    """Scale to cover the frame, then crop the centre: no bars, no distortion."""
    return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"


def camera(motion: str, width: int, height: int, frames: int) -> str:
    """zoompan expression for a still image: `frames` output frames from one enlarged input frame."""
    last = max(frames - 1, 1)
    t = f"(on/{last})"
    centre_x, centre_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if motion == "zoom_in":
        z, x, y = f"1+{ZOOM}*{t}", centre_x, centre_y
    elif motion == "zoom_out":
        z, x, y = f"1+{ZOOM}*(1-{t})", centre_x, centre_y
    elif motion == "pan_left":
        z, x, y = f"{1 + ZOOM}", f"(iw-iw/zoom)*(1-{t})", centre_y
    elif motion == "pan_right":
        z, x, y = f"{1 + ZOOM}", f"(iw-iw/zoom)*{t}", centre_y
    else:
        raise ValueError(motion)
    big = cover(width * PRESCALE, height * PRESCALE)
    return f"{big},zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={FPS}"


def wrap_text(text: str, fmt: str) -> str:
    """On-screen text wrapped to the template's line length, at most three lines."""
    lines = textwrap.wrap(" ".join(text.split()), width=TEMPLATES[fmt]["text_chars"]) or [""]
    if len(lines) > 3:
        lines = lines[:3]
        lines[-1] = lines[-1][: max(TEMPLATES[fmt]["text_chars"] - 1, 1)].rstrip() + "…"
    return "\n".join(lines)


def text_filter(textfile: str, fmt: str, width: int, height: int) -> str:
    size = int(min(width, height) * 0.06)
    y = int(height * TEMPLATES[fmt]["text_y"])
    return (f"drawtext=fontfile={TEXT_FONT}:textfile={textfile}:fontsize={size}:fontcolor=white:"
            f"line_spacing={size // 4}:box=1:boxcolor=black@0.55:boxborderw={size // 2}:"
            f"x=(w-text_w)/2:y={y}")


def logo_position(corner: str, width: int) -> str:
    m = int(width * MARGIN)
    return {
        "top_left": f"{m}:{m}",
        "top_right": f"W-w-{m}:{m}",
        "bottom_left": f"{m}:H-h-{m}",
        "bottom_right": f"W-w-{m}:H-h-{m}",
    }[corner]
