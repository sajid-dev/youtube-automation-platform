"""POST /audio/concat: join scene audio in order, normalize loudness, return scene offsets.

Each input is first decoded to 44.1 kHz mono PCM, so its length is exact (MP3 priming and padding
are removed by the decoder) and the offsets are the cumulative decoded lengths. The joined audio is
normalized with two-pass EBU R128 loudnorm (linear gain when possible) to `target_lufs`.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import wave

from .common import RendererError, ffmpeg_failed, input_file, output_file, run

RATE = 44100
TRUE_PEAK = -1.5
LRA = 20  # wide target range keeps loudnorm in linear (constant gain) mode for speech


def decoded_ms(wav_path: str) -> float:
    with wave.open(wav_path, "rb") as w:
        return w.getnframes() * 1000.0 / w.getframerate()


def concat(inputs: list[str], output_path: str, target_lufs: float = -14.0) -> dict:
    if not inputs:
        raise RendererError("invalid_spec", "inputs must name at least one audio file")
    if not -30 <= target_lufs <= -5:
        raise RendererError("invalid_spec", "target_lufs must be between -30 and -5")
    files = [input_file(p, "input") for p in inputs]
    out = output_file(output_path)
    with tempfile.TemporaryDirectory(prefix="concat-") as tmp:
        lengths = []
        wavs = []
        for i, f in enumerate(files):
            wav = os.path.join(tmp, f"{i:03d}.wav")
            proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", f, "-vn",
                        "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", wav])
            if proc.returncode != 0:
                raise ffmpeg_failed(proc, f"decoding {inputs[i]!r}")
            wavs.append(wav)
            lengths.append(decoded_ms(wav))
        joined = os.path.join(tmp, "joined.wav")
        listing = os.path.join(tmp, "list.txt")
        with open(listing, "w") as fh:
            fh.writelines(f"file '{w}'\n" for w in wavs)
        proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", listing, "-c", "copy", joined])
        if proc.returncode != 0:
            raise ffmpeg_failed(proc, "joining the scene audio")
        # Pass 1: measure. Pass 2: apply with the measured values (linear when the range allows).
        ln = f"loudnorm=I={target_lufs}:TP={TRUE_PEAK}:LRA={LRA}"
        proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", joined, "-af",
                    f"{ln}:print_format=json", "-f", "null", "-"])
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
        if proc.returncode != 0 or not m:
            raise ffmpeg_failed(proc, "measuring loudness")
        meas = json.loads(m.group(0))
        if meas["input_i"] in ("-inf", "inf"):
            raise RendererError("invalid_spec", "the joined audio is silent; loudness cannot be normalized")
        second = (f"{ln}:measured_I={meas['input_i']}:measured_TP={meas['input_tp']}:measured_LRA={meas['input_lra']}"
                  f":measured_thresh={meas['input_thresh']}:linear=true")
        proc = run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", joined, "-af", second,
                    "-ar", str(RATE), "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", out])
        if proc.returncode != 0:
            raise ffmpeg_failed(proc, "normalizing and encoding the voiceover")
    offsets, total = [], 0.0
    for length in lengths:
        offsets.append(int(round(total)))
        total += length
    return {"path": output_path, "duration_ms": int(round(total)), "scene_offsets_ms": offsets,
            "scene_durations_ms": [int(round(x)) for x in lengths]}

