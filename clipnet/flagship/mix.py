"""Music under narration, levelled by measurement. Everything is judged in the phone band (300 Hz to 8 kHz), because a
bass-only track that measures fine on a PC is silent on the phone most people watch on. The gate fails a mix whose
music can't be heard or fights the voice.
"""
from __future__ import annotations

from typing import Any

import numpy as np

PHONE_BAND = (300.0, 8000.0)
MIN_GAP_DB, MAX_GAP_DB = 9.0, 16.0     # how far the music may sit below the voice while someone is talking
OPEN_LIFT_DB = 7.0                     # how much the music rises when nobody talks
ATTACK_S, RELEASE_S, MUTE_S = 0.16, 0.5, 0.09
XFADE_S = 1.6
SILENCE = 1e-4


class MixError(RuntimeError):
    """The music is inaudible or fights the voice; the mix may not ship."""


def _db(x: float) -> float:
    return 20 * float(np.log10(max(x, 1e-9)))


def band_rms_db(x: np.ndarray, sr: int) -> float:
    """RMS level of the part of `x` a phone speaker plays."""
    mono = x.mean(axis=1) if x.ndim == 2 else x
    if not len(mono):
        return -180.0
    spec = np.fft.rfft(mono)
    f = np.fft.rfftfreq(len(mono), 1 / sr)
    keep = (f >= PHONE_BAND[0]) & (f <= PHONE_BAND[1])
    power = 2 * float((np.abs(spec[keep]) ** 2).sum()) / len(mono) ** 2
    return _db(np.sqrt(power))


def _speech(lines: list[dict[str, Any]], n: int, sr: int) -> np.ndarray:
    parts = [np.arange(int(x["start"] * sr), min(n, int(x["end"] * sr))) for x in lines if not x.get("mute")]
    return np.concatenate(parts) if parts else np.arange(0)


def bed_envelope(lines: list[dict[str, Any]], n: int, sr: int, open_db: float, under_db: float) -> np.ndarray:
    """Gain curve for the music: under each line, up in the gaps, out completely on muted punchlines."""
    hop = max(1, sr // 200)
    steps = n // hop + 2
    t = np.arange(steps) * hop / sr
    target = np.full(steps, open_db)
    for x in lines:
        target[(t >= x["start"] - ATTACK_S) & (t < x["end"])] = under_db
    for x in lines:
        if x.get("mute"):
            target[(t >= x["start"] - MUTE_S) & (t < x["end"] + 0.05)] = -80.0
    out = np.empty(steps)
    g = open_db
    for i, want in enumerate(target):
        span = MUTE_S if (want <= -80 or g < under_db - 1) else (ATTACK_S if want < g else RELEASE_S)
        step = (80.0 if (want <= -80 or g < under_db - 1) else open_db - under_db) * hop / sr / span
        g = max(want, g - step) if want < g else min(want, g + step)
        out[i] = g
    gain = np.where(out <= -79, 0.0, 10 ** (out / 20))
    return np.interp(np.arange(n), np.arange(steps) * hop, gain).astype(np.float32)


def music_bed(segments: list[dict[str, Any]], lines: list[dict[str, Any]], voice: np.ndarray, sr: int, gap_db: float = 12.0) -> np.ndarray:
    """Lay each segment's track (stereo float audio at `sr`), levelled so it sits `gap_db` under the voice."""
    n = len(voice)
    talk = _speech(lines, n, sr)
    want = band_rms_db(voice[talk], sr) - gap_db
    bed = np.zeros((n, 2), np.float32)
    fade = int(XFADE_S * sr)
    for seg in segments:
        a, b = int(seg["from"] * sr), min(n, int(seg["to"] * sr) + (fade if seg["to"] * sr < n - fade else 0))
        track, need = seg["audio"], b - a
        loop = np.concatenate([track] * (need // len(track) + 1))[:need]
        ramp = np.ones(need, np.float32)
        head = min(need // 2, fade if seg["from"] > 0 else int(0.4 * sr))
        tail = min(need // 2, fade)
        ramp[:head] = np.sin(np.linspace(0, np.pi / 2, head))
        ramp[-tail:] *= np.cos(np.linspace(0, np.pi / 2, tail))
        here = talk[(talk >= a) & (talk < b)] - a
        level = band_rms_db(loop[here] if len(here) else loop, sr)
        bed[a:b] += loop * 10 ** ((want - level) / 20) * ramp[:, None]
    env = bed_envelope(lines, n, sr, open_db=OPEN_LIFT_DB, under_db=0.0)
    return bed * env[:, None]


def music_line(gap: float) -> str:
    """The mix log line the quality gate reads (`qa_gate.music_results`)."""
    return f"music {gap:.1f} dB under the voice in the phone band (gate 9-16)"


def check_balance(voice: np.ndarray, bed: np.ndarray, lines: list[dict[str, Any]], sr: int) -> float:
    """dB the music sits under the voice while someone talks; raises when that isn't a listenable balance."""
    talk = _speech(lines, min(len(voice), len(bed)), sr)
    gap = band_rms_db(voice[talk], sr) - band_rms_db(bed[talk], sr)
    if gap > MAX_GAP_DB:
        raise MixError(f"music is inaudible: {gap:.1f} dB under the voice (max {MAX_GAP_DB})")
    if gap < MIN_GAP_DB:
        raise MixError(f"music is too loud: {gap:.1f} dB under the voice (min {MIN_GAP_DB})")
    return gap
