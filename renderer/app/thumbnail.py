"""POST /thumbnail: background image + text + branding -> 1280x720 image under 2 MB (FR-801, BR-802).

The background is scaled to cover and centre-cropped. The text (at most 40 characters, shown in
capitals) is fitted on up to 3 lines in the largest font size that fits, filled with the primary
colour and outlined with the accent colour over a darkened band so it reads on any image. An
optional logo is placed in the top-right corner. PNG output is reduced to a 256-colour palette if
it would exceed the limit; JPEG output lowers its quality step by step.
"""

from __future__ import annotations

import io
import os
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from .common import RendererError, input_file, output_file

MAX_BYTES = 2 * 1024 * 1024
MAX_TEXT = 40
DEFAULT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
FONT_EXT = (".ttf", ".otf")


def open_image(full: str, what: str) -> Image.Image:
    try:
        img = Image.open(full)
        img.load()
        return img
    except (UnidentifiedImageError, OSError) as exc:
        raise RendererError("invalid_spec", f"{what} is not a readable image") from exc


def font_at(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError as exc:
        raise RendererError("invalid_spec", f"font {os.path.basename(path)} cannot be loaded") from exc


def fit_text(draw: ImageDraw.ImageDraw, text: str, font_path: str, max_w: int, max_h: int):
    """Largest size (down to 48 px) at which the words fit on at most 3 lines inside max_w x max_h."""
    words = text.split()
    for size in range(160, 47, -4):
        font = font_at(font_path, size)
        stroke = max(size // 14, 2)
        lines, cur = [], ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if draw.textlength(trial, font=font) + 2 * stroke <= max_w:
                cur = trial
            elif cur:
                lines.append(cur)
                cur = w
            else:
                cur = None
                break
        if cur is None:
            continue
        lines.append(cur)
        line_h = int(size * 1.12)
        if len(lines) <= 3 and line_h * len(lines) + 2 * stroke <= max_h \
                and all(draw.textlength(line, font=font) + 2 * stroke <= max_w for line in lines):
            return font, lines, line_h, stroke
    raise RendererError("invalid_spec", "the text does not fit on the thumbnail; use fewer or shorter words")


def encode(img: Image.Image, ext: str) -> bytes:
    buf = io.BytesIO()
    if ext in (".jpg", ".jpeg"):
        for quality in (92, 85, 75, 65):
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
            if buf.tell() <= MAX_BYTES:
                break
    else:
        img.save(buf, "PNG", optimize=True)
        if buf.tell() > MAX_BYTES:
            buf = io.BytesIO()
            img.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT).save(buf, "PNG", optimize=True)
    if buf.tell() > MAX_BYTES:
        raise RendererError("invalid_spec", "the thumbnail cannot be made smaller than 2 MB")
    return buf.getvalue()


def compose(background_path: str, text: str, output_path: str, width: int = 1280, height: int = 720,
            branding: dict | None = None) -> dict:
    branding = branding or {}
    text = " ".join(str(text).split())
    if not text or len(text) > MAX_TEXT:
        raise RendererError("invalid_spec", f"text must be 1-{MAX_TEXT} characters")
    if not (320 <= width <= 3840 and 180 <= height <= 3840):
        raise RendererError("invalid_spec", "width and height are out of range")
    primary = branding.get("primary_color") or "#FFFFFF"
    accent = branding.get("accent_color") or "#000000"
    if not COLOR.match(primary) or not COLOR.match(accent):
        raise RendererError("invalid_spec", "primary_color and accent_color must be #RRGGBB")
    ext = os.path.splitext(output_path)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg"):
        raise RendererError("invalid_spec", "output_path must end in .png, .jpg or .jpeg")
    font_path = DEFAULT_FONT
    if branding.get("font_path"):
        font_path = input_file(branding["font_path"], "font_path")
        if not font_path.lower().endswith(FONT_EXT):
            raise RendererError("invalid_spec", "font_path must be a .ttf or .otf file")
    bg = open_image(input_file(background_path, "background_path"), "background_path")
    canvas = ImageOps.fit(bg.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
    # Darkened lower band behind the text.
    band = Image.new("L", (width, height), 0)
    bd = ImageDraw.Draw(band)
    top = int(height * 0.42)
    for y in range(top, height):
        bd.line([(0, y), (width, y)], fill=int(170 * (y - top) / (height - top)))
    canvas = Image.composite(Image.new("RGB", (width, height), (0, 0, 0)), canvas, band)
    draw = ImageDraw.Draw(canvas)
    margin = int(width * 0.05)
    font, lines, line_h, stroke = fit_text(draw, text.upper(), font_path, width - 2 * margin, int(height * 0.55))
    y = height - margin - line_h * len(lines)
    for line in lines:
        draw.text((margin, y), line, font=font, fill=primary, stroke_width=stroke, stroke_fill=accent)
        y += line_h
    if branding.get("logo_path"):
        logo = open_image(input_file(branding["logo_path"], "logo_path"), "logo_path").convert("RGBA")
        logo.thumbnail((int(width * 0.16), int(height * 0.16)))
        canvas.paste(logo, (width - logo.width - margin // 2, margin // 2), logo)
    data = encode(canvas, ext)
    with open(output_file(output_path), "wb") as fh:
        fh.write(data)
    return {"path": output_path, "bytes": len(data), "width": width, "height": height, "lines": len(lines)}
