"""POST /captions: caption files from TTS character alignments (research R8; FR-704-705, BR-701).

characters -> words -> cues. Long-form: at most 2 lines of `max_chars_per_line` and `max_cue_ms`,
closing a cue at the end of a sentence or a scene. Shorts burn-in: 1-3 words per cue, plus an ASS
file in the channel's font and colours. Scene alignments are shifted by `scene_offsets_ms`.

`max_offset_error_ms` is the largest amount by which a scene's speech runs past the start of the
next scene (or past `total_duration_ms` for the last scene, when given): with offsets measured from
the same audio it is 0, and any overshoot means captions would drift from the voice. Cues never end
after `total_duration_ms`.
"""

from __future__ import annotations

import json
import os
import re
import textwrap

from .common import RendererError, input_file, make_dirs, resolve_work_path

SENTENCE_END = re.compile(r"[.!?…][\"')\]]*$")
CLAUSE_END = re.compile(r"[,;:—–-][\"')\]]*$")
SHORT_MAX_WORDS = 3
SHORT_MAX_CHARS = 22
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def load_alignment(full: str) -> dict:
    try:
        with open(full, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise RendererError("invalid_spec", f"alignment {os.path.basename(full)} is not JSON: {exc}") from exc
    if isinstance(data, dict) and isinstance(data.get("alignment"), dict):
        data = data["alignment"]
    chars, starts, ends = (data.get(k) if isinstance(data, dict) else None for k in
                           ("characters", "character_start_times_seconds", "character_end_times_seconds"))
    if not (isinstance(chars, list) and isinstance(starts, list) and isinstance(ends, list)
            and len(chars) == len(starts) == len(ends)):
        raise RendererError("invalid_spec", f"alignment {os.path.basename(full)} needs characters, "
                                            "character_start_times_seconds and character_end_times_seconds of equal length")
    return {"characters": chars, "starts": starts, "ends": ends}


def words_of(al: dict, offset_ms: int) -> list[dict]:
    """Whitespace splits words; a word spans its first character's start to its last character's end."""
    words, cur = [], None
    for ch, s, e in zip(al["characters"], al["starts"], al["ends"]):
        if ch.isspace():
            if cur:
                words.append(cur)
            cur = None
            continue
        s_ms, e_ms = offset_ms + round(float(s) * 1000), offset_ms + round(float(e) * 1000)
        if cur is None:
            cur = {"w": ch, "start_ms": s_ms, "end_ms": e_ms}
        else:
            cur["w"] += ch
            cur["end_ms"] = max(cur["end_ms"], e_ms)
    if cur:
        words.append(cur)
    return words


def wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width=width, break_long_words=False, break_on_hyphens=False) or [""]


def cues_long(scenes: list[list[dict]], max_chars: int, max_cue_ms: int) -> list[dict]:
    cues = []
    for words in scenes:
        cur: list[dict] = []
        for word in words:
            if cur:
                text = " ".join(w["w"] for w in cur + [word])
                if len(wrap(text, max_chars)) > 2 or word["end_ms"] - cur[0]["start_ms"] > max_cue_ms:
                    cues.append(cur)
                    cur = []
            cur.append(word)
            if SENTENCE_END.search(word["w"]):
                cues.append(cur)
                cur = []
        if cur:
            cues.append(cur)
    return [{"words": c, "lines": wrap(" ".join(w["w"] for w in c), max_chars)} for c in cues]


def cues_short(scenes: list[list[dict]]) -> list[dict]:
    cues = []
    for words in scenes:
        cur: list[dict] = []
        for word in words:
            if cur and (len(cur) >= SHORT_MAX_WORDS or len(" ".join(w["w"] for w in cur + [word])) > SHORT_MAX_CHARS):
                cues.append(cur)
                cur = []
            cur.append(word)
            if SENTENCE_END.search(word["w"]) or CLAUSE_END.search(word["w"]):
                cues.append(cur)
                cur = []
        if cur:
            cues.append(cur)
    return [{"words": c, "lines": [" ".join(w["w"] for w in c)]} for c in cues]


def timed(cues: list[dict], total_ms: int | None) -> list[dict]:
    """Cue times from their words; a cue ends before the next starts and never after the audio."""
    out = []
    for i, c in enumerate(cues):
        start, end = c["words"][0]["start_ms"], c["words"][-1]["end_ms"]
        if i + 1 < len(cues):
            end = min(end, cues[i + 1]["words"][0]["start_ms"])
        if total_ms is not None:
            end = min(end, total_ms)
            start = min(start, max(end - 1, 0))
        end = max(end, start + 1)
        out.append({"start_ms": start, "end_ms": end, "text": "\n".join(c["lines"]),
                    "words": [{"w": w["w"], "start_ms": w["start_ms"], "end_ms": w["end_ms"]} for w in c["words"]]})
    return out


def stamp(ms: int, sep: str) -> str:
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms_ = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms_:03d}"


def ass_time(ms: int) -> str:
    cs = int(round(ms / 10))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def ass_color(hex_color: str) -> str:
    r, g, b = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    return f"&H00{b}{g}{r}".upper()


def ass_file(cues: list[dict], font: str, colors: dict, width: int = 1080, height: int = 1920) -> str:
    primary = ass_color(colors.get("text", "#FFFFFF"))
    outline = ass_color(colors.get("outline", "#000000"))
    font = re.sub(r"[,\n\r]", " ", font)[:60]
    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Burn,{font},88,{primary},{primary},{outline},&H64000000,-1,0,0,0,100,100,0,0,1,6,2,2,80,80,620,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = [f"Dialogue: 0,{ass_time(c['start_ms'])},{ass_time(c['end_ms'])},Burn,,0,0,0,,"
             + c["text"].replace("\n", "\\N").replace("{", "(").replace("}", ")") for c in cues]
    return head + "\n".join(lines) + "\n"


def build(alignments: list[str], scene_offsets_ms: list[int], output_dir: str, style: str,
          max_chars_per_line: int = 42, max_cue_ms: int = 7000, font: str | None = None, colors: dict | None = None,
          total_duration_ms: int | None = None, ass_path: str | None = None) -> dict:
    if style not in ("long_form", "shorts_burn_in"):
        raise RendererError("invalid_spec", "style must be long_form or shorts_burn_in")
    if not alignments or len(alignments) != len(scene_offsets_ms):
        raise RendererError("invalid_spec", "give one scene offset per alignment (at least one)")
    if any(not isinstance(o, int) or o < 0 for o in scene_offsets_ms) or scene_offsets_ms != sorted(scene_offsets_ms):
        raise RendererError("invalid_spec", "scene_offsets_ms must be non-negative and increasing")
    if not 10 <= max_chars_per_line <= 80 or not 1000 <= max_cue_ms <= 15000:
        raise RendererError("invalid_spec", "max_chars_per_line must be 10-80 and max_cue_ms 1000-15000")
    colors = colors or {}
    if any(not COLOR.match(str(v)) for v in colors.values()):
        raise RendererError("invalid_spec", "colors must be #RRGGBB values")
    out_dir = resolve_work_path(output_dir)
    ass_full = resolve_work_path(ass_path) if ass_path else None
    if out_dir is None or (ass_path and ass_full is None):
        raise RendererError("invalid_path", "output_dir and ass_path must be under the work volume")
    scenes = [words_of(load_alignment(input_file(p, "alignment")), off) for p, off in zip(alignments, scene_offsets_ms)]
    error = 0
    for i, words in enumerate(scenes):
        if not words:
            continue
        limit = scene_offsets_ms[i + 1] if i + 1 < len(scenes) else total_duration_ms
        if limit is not None:
            error = max(error, words[-1]["end_ms"] - limit)
    raw = cues_short(scenes) if style == "shorts_burn_in" else cues_long(scenes, max_chars_per_line, max_cue_ms)
    if not raw:
        raise RendererError("invalid_spec", "the alignments contain no words")
    cues = timed(raw, total_duration_ms)
    make_dirs(out_dir)
    paths = {k: os.path.join(out_dir, f"captions.{k}") for k in ("srt", "vtt", "json")}
    with open(paths["srt"], "w", encoding="utf-8") as fh:
        fh.write("\n".join(f"{i}\n{stamp(c['start_ms'], ',')} --> {stamp(c['end_ms'], ',')}\n{c['text']}\n"
                           for i, c in enumerate(cues, 1)))
    with open(paths["vtt"], "w", encoding="utf-8") as fh:
        fh.write("WEBVTT\n\n" + "\n".join(f"{stamp(c['start_ms'], '.')} --> {stamp(c['end_ms'], '.')}\n{c['text']}\n"
                                          for c in cues))
    duration = total_duration_ms if total_duration_ms is not None else cues[-1]["end_ms"]
    with open(paths["json"], "w", encoding="utf-8") as fh:
        json.dump({"schema_version": 1, "duration_ms": duration, "cues": cues}, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    rel = output_dir.rstrip("/")
    result = {"srt": f"{rel}/captions.srt", "vtt": f"{rel}/captions.vtt", "json": f"{rel}/captions.json", "ass": None,
              "cue_count": len(cues), "max_offset_error_ms": max(error, 0), "duration_ms": duration}
    if style == "shorts_burn_in":
        target = ass_full or os.path.join(out_dir, "captions.ass")
        make_dirs(os.path.dirname(target))
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(ass_file(cues, font or "DejaVu Sans", colors))
        result["ass"] = ass_path or f"{rel}/captions.ass"
    return result
