"""Thin a film's sound effects before the mix: a click for every letter and every flap is a barrage.

A run of the same cue is one gesture and keeps at most three hits, each softer. Gestures are then picked by weight, so a
hit beats a tick beside it, with room between them and a cap on any ten seconds. Under words an effect is pulled down.

`seat` then sets the loudest ones against the voice: the mix's own check averages the whole film, and a thud of a few
milliseconds as loud as the narrator hardly moves an average."""
from __future__ import annotations

from typing import Any

import numpy as np

RUN_GAP_S = 0.3        # the same cue again within this belongs to the same gesture
HITS = 3               # a flutter: the first hits of a gesture
HIT_GAP_S = 0.07
HIT_STEP_DB = -4.0
ROOM_S = {3: 0.9, 2: 1.4, 1: 1.9}
PER_10S = 5            # about thirty a minute
UNDER_WORDS_DB = -7.0
UNDER_VOICE_DB = 16.0  # an effect's peak under words, this far below the voice's
BESIDE_VOICE_DB = 16.0  # and in a pause, where nothing covers it: never louder there than under words
WEIGHT = {"impact": 3, "cash": 3, "ding": 3, "error": 3, "glitch": 3, "pop": 2, "whoosh": 2, "sparkle": 2}


def _gestures(sfx: list[dict[str, Any]], fps: float) -> list[list[dict[str, Any]]]:
    out: list[list[dict[str, Any]]] = []
    latest: dict[str, list[dict[str, Any]]] = {}
    for e in sorted(sfx, key=lambda e: e["at"]):
        g = latest.get(e["cue"])
        if g and e["at"] - g[-1]["at"] <= RUN_GAP_S * fps:
            g.append(e)
            continue
        latest[e["cue"]] = [e]
        out.append(latest[e["cue"]])
    return out


def _hits(g: list[dict[str, Any]], fps: float) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for e in g:
        if len(kept) < HITS and (not kept or e["at"] - kept[-1]["at"] >= HIT_GAP_S * fps * 0.99):
            kept.append({**e, "gain": g[0]["gain"] + HIT_STEP_DB * len(kept), "gesture": g[0]["at"]})
    return kept


def thin(sfx: list[dict[str, Any]], lines: list[dict[str, Any]], fps: float) -> list[dict[str, Any]]:
    """The effects worth hearing, in time order. Each kept event also carries `gesture`, the frame its gesture starts."""
    chosen: list[tuple[int, int]] = []
    out: list[dict[str, Any]] = []
    rank = lambda g: (-WEIGHT.get(g[0]["cue"], 1), -g[0]["gain"], g[0]["at"])
    for g in sorted(_gestures(sfx, fps), key=rank):
        at, w = g[0]["at"], WEIGHT.get(g[0]["cue"], 1)
        if any(abs(at - t) < max(ROOM_S[w], ROOM_S[v]) * fps for t, v in chosen if v >= w):
            continue
        near = sorted([t for t, _ in chosen if abs(t - at) < 10 * fps] + [at])
        if any(sum(s <= t < s + 10 * fps for t in near) > PER_10S for s in near):
            continue
        chosen.append((at, w))
        out += _hits(g, fps)
    spoken = [(x["start"] * fps, x["end"] * fps) for x in lines]
    return sorted(({**e, "gain": e["gain"] + (UNDER_WORDS_DB if any(a <= e["at"] < b for a, b in spoken) else 0.0)} for e in out),
                  key=lambda e: e["at"])


def _voice_peak_db(voice: np.ndarray, lines: list[dict[str, Any]], sr: int) -> float | None:
    """How loud the narrator peaks: the level nine in ten of the spoken tenths of a second stay under."""
    w = max(1, sr // 10)
    peaks = np.abs(voice[: len(voice) // w * w]).reshape(-1, w).max(1)
    spoken = np.zeros(len(peaks), bool)
    for x in lines:
        spoken[int(x["start"] * sr / w):int(x["end"] * sr / w)] = True
    level = float(np.percentile(peaks[spoken], 90)) if spoken.any() else 0.0
    return 20 * float(np.log10(level)) if level > 0 else None


def seat(events: list[dict[str, Any]], lines: list[dict[str, Any]], fps: float, voice: np.ndarray, sr: int) -> list[dict[str, Any]]:
    """The thinned effects with none louder than its place allows. A gesture moves as one, so its hits keep their steps."""
    top = _voice_peak_db(voice, lines, sr)
    if top is None:
        return events
    loudest: dict[int, float] = {}
    for e in events:
        loudest[e["gesture"]] = max(loudest.get(e["gesture"], -200.0), e["gain"])
    spoken = [(x["start"] * fps, x["end"] * fps) for x in lines]
    out = []
    for e in events:
        under = any(a <= e["gesture"] < b for a, b in spoken)
        over = loudest[e["gesture"]] - (top - (UNDER_VOICE_DB if under else BESIDE_VOICE_DB))
        out.append({**e, "gain": e["gain"] - over} if over > 0 else e)
    return out
