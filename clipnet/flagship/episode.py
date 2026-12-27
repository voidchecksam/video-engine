"""What every episode planner shares: lead-in and tail around the narration, scene boundaries from line numbers, caption words
with whisper's split numbers joined, and Shorts windows that never open or close inside a chapter turn."""
from __future__ import annotations

import re
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

FPS = 30


@dataclass(frozen=True)
class Scene:
    """`id` appears `lead` seconds before narration line `line`; `turn` is how it arrives."""
    id: str
    line: int
    turn: str


def shift(rows: list[dict[str, Any]], lead: float, keys: tuple[str, str] = ("start", "end")) -> list[dict[str, Any]]:
    """The same rows, `lead` seconds later."""
    return [{**r, **{k: round(r[k] + lead, 3) for k in keys}} for r in rows]


def frames(sec: float) -> int:
    return round(sec * FPS)


def scene_starts(scenes: list[Scene], lines: list[dict[str, Any]], leads: dict[str, float]) -> list[float]:
    return [0.0 if i == 0 else round(lines[s.line]["start"] - leads[s.turn], 3) for i, s in enumerate(scenes)]


def scene_specs(scenes: list[Scene], starts: list[float], end: float) -> list[dict[str, Any]]:
    stops = [*starts[1:], end]
    return [{"id": s.id, "start": frames(a), "end": frames(b), "enter": s.turn} for s, a, b in zip(scenes, starts, stops, strict=True)]


def join_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Caption words with "14" + ",000" and "2" + ".4" back together."""
    out: list[dict[str, Any]] = []
    for w in words:
        decimal = out and re.match(r"\.\d", w["w"]) and out[-1]["w"][-1:].isdigit()
        if decimal or (out and w["w"].startswith((",", "-", "%", "'"))):
            out = [*out[:-1], {**out[-1], "w": out[-1]["w"] + w["w"], "e": w["e"]}]
        else:
            out = [*out, w]
    return out


def short_window(a: float, b: float, specs: list[dict[str, Any]], turn: str, settle: float) -> tuple[float, float]:
    """(a, b) moved off any chapter turn: it may not start while one is still arriving or end while one is leaving."""
    for s in specs:
        if s["enter"] != turn:
            continue
        edge = s["start"] / FPS
        if edge - settle < b < edge + 1:
            b = edge - settle
        if edge - 0.3 < a < edge + settle:
            a = edge + settle
    return a, b


def pad_voice(src: Path, dst: Path, lead: float, tail: float) -> tuple[np.ndarray, int]:
    """Write `src` with silence before and after it; return the samples (int16 mono) and the rate."""
    with wave.open(str(src)) as w:
        sr, raw = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16)
    voice = np.concatenate([np.zeros(round(lead * sr), np.int16), raw, np.zeros(round(tail * sr), np.int16)])
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(voice.tobytes())
    return voice, sr


SEGMENT = re.compile(r"^s([1-7])$")
LEANING = ("so", "and then", "that's why")      # a Short can't open leaning on the minute before it


def segments(lines: list[dict[str, Any]]) -> list[tuple[str, int, int]]:
    """("S1", first line, last line) for each `## S1`..`## S7` segment, in the order they're spoken."""
    spans: dict[str, list[int]] = {}
    for x in lines:
        m = SEGMENT.match(str(x.get("beat", "")))
        if m:
            spans.setdefault(f"S{m[1]}", []).append(x["i"])
    return sorted(((s, min(ix), max(ix)) for s, ix in spans.items()), key=lambda t: t[1])


def segment_problems(lines: list[dict[str, Any]], segs: list[tuple[str, int, int]], lo: float = 35.0,
                     hi: float = 50.0, count: tuple[int, int] = (7, 7)) -> list[str]:
    """Why these segments can't each stand alone as a Short; empty when they can. `count` is the inclusive
    range of segments a film may have."""
    fewest, most = count
    wanted = f"{fewest}" if fewest == most else f"{fewest} to {most}"
    probs = [] if fewest <= len(segs) <= most else [f"expected {wanted} segments, found {len(segs)}"]
    for s, a, b in segs:
        dur = lines[b]["end"] - lines[a]["start"]
        if not lo <= dur <= hi:
            probs.append(f"{s} is {dur:.1f} s ({lo:g}-{hi:g})")
        opener = re.sub(r"[^\w' ]", "", lines[a]["text"].lower())
        lean = next((w for w in LEANING if opener == w or opener.startswith(w + " ")), None)
        if lean:
            probs.append(f"{s} starts with '{lean}': {lines[a]['text'][:40]!r}")
    return probs


def build_shorts(lines: list[dict[str, Any]], segs: list[tuple[str, int, int]], specs: list[dict[str, Any]],
                 cold: dict[str, dict[str, Any]], hooks: dict[str, tuple[str, str]], turn: str, settle: float,
                 words: list[dict[str, Any]], gap: float = 0.25, teases: dict[str, float] | None = None) -> list[dict[str, Any]]:
    """One Short per segment: its window, its cold line ahead of it, and captions in the Short's own seconds.

    The window never cuts speech: it opens 0.35 s before the segment's first line, or on that line's own scene when that
    starts later (else the scene before it flashes for a few frames), and closes after its last line, on the
    frame before the next scene turns (or 0.75 s after the line when no turn is near). A turn usually takes longer to
    settle than the voice waits, so `freeze` is the first frame after it settles: the Short holds that frame through the
    cold line and until the segment's own playback reaches it. `teases` (episode seconds, per segment) swaps a stronger
    picture from the segment in for the cold line itself, when the settled opener is too bare to hold a first look."""
    out = []
    for s, a, b in segs:
        lo = lines[a]["start"] - 0.35
        settled, _ = short_window(lo, lines[b]["end"] + 0.75, specs, turn, settle)
        last = lines[b]["end"]
        nxt = min((sp["start"] / FPS for sp in specs if last - 0.5 < sp["start"] / FPS), default=last + 99)
        hi = max(min(last + 0.75, nxt - 1 / FPS), last + 0.12)
        own = [sp["start"] for sp in specs if frames(lo) < sp["start"] <= frames(lines[a]["start"])]
        start, end = max([frames(lo), *own]), frames(hi)
        freeze = max(start, frames(settled))
        tease = frames((teases or {})[s]) if s in (teases or {}) else freeze
        if not start <= tease <= end:
            raise ValueError(f"{s} teaser at frame {tease} is outside its Short ({start}-{end})")
        lead = cold[s]["seconds"] + gap
        shift_s = lead - start / FPS
        onset, close = lines[a]["start"], lines[b]["end"]       # a word belongs to the segment's lines, however whisper
        seg_words = [{**w, "s": round(max(w["s"], onset - 0.05) + shift_s, 3), "e": round(w["e"] + shift_s, 3)}   # stretched it
                     for w in words if w["e"] > onset + 0.02 and w["s"] < close - 0.02]
        hook, accent = hooks[s]
        out.append({"id": f"short-{s[1:]}", "segment": s, "from": start, "to": end, "freeze": freeze, "tease": tease, "cold_frames": frames(lead),
                    "hook": hook, "accent": accent, "words": list(cold[s]["words"]) + seg_words})
    return out
