"""A set of standalone Shorts (shape `shorts`): Shorts that are not cut from a film. Pure functions.

Its performance script holds one to three sections, `## S1` up to `## S3`, and, under `## Shorts`, each one's hook: its first spoken
line. The voice step records it like any film (the hooks as cold lines, outside the narration). The planner then
puts every hook back in front of its own lines, so the Shorts lie one after another on one live timeline:
a Short is a plain window of it, with no frozen cold open, and `film.json` cues the hook like any other line (line
numbers count every spoken line, hooks included, in the order they are heard).

`convert` turns a set script written as (`## Short N`, `### Title:`, `#### Picture:`) into that format."""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

import numpy as np

from clipnet.flagship.episode import FPS, frames, segments, shift
from clipnet.flagship.performance import LINE, Take, parse_performance

SHAPE = "shorts"
SECTIONS = ("S1", "S2", "S3")
PRE = 0.2            # a Short opens this long before its hook, on a scene that cuts in (planner LEADS["cut"])
TAIL = 0.75          # and stays this long after its last line
HOOK_GAP = 0.35      # silence between the hook and the line after it
SET_GAP = 1.2        # silence between two Shorts on the timeline
SECONDS_PER_WORD = 0.36      # for stand-in times only
_SHORT = re.compile(r"^##\s+Short\s+(\d+)\s*$")


def is_set(film: Any) -> bool:
    return isinstance(film, dict) and film.get("shape") == SHAPE


def wanted(names: Iterable[str]) -> tuple[str, ...]:
    """The sections a set must hold, given every section name seen in it: S1 up to the highest, none skipped."""
    seen = set(names)
    return SECTIONS[:max((n for n, name in enumerate(SECTIONS, 1) if name in seen), default=1)]


def _headings(names: Iterable[str]) -> str:
    heads = [f"## {name}" for name in names]
    return " and ".join([", ".join(heads[:-1]), heads[-1]]) if len(heads) > 1 else heads[0]


def ordered(takes: list[Take]) -> list[Take]:
    """Every spoken line in the order it is heard: each section's hook, then its lines, each under its beat."""
    hooks = {t.cold: t for t in takes if t.cold}
    mine = {s: [t for t in takes if not t.cold and t.beat == s.lower()] for s in SECTIONS}
    sections = wanted([*hooks, *(s for s in SECTIONS if mine[s])])
    for name in sections:
        if not mine[name]:
            raise ValueError(f"a shorts set needs a ## {name} section with at least one line")
        if name not in hooks:
            raise ValueError(f"{name} has no hook line under ## Shorts")
    stray = [t for t in takes if not t.cold and t.beat.upper() not in SECTIONS]
    if stray:
        raise ValueError(f"a line is outside ## S1, ## S2 and ## S3: {stray[0].text[:40]!r}")
    extra = [name for name in hooks if name not in SECTIONS]
    if extra:
        raise ValueError(f"a shorts set has no {extra[0]}: it holds S1 to S3")
    out: list[Take] = []
    for name in sections:
        hook = hooks[name]
        out += [Take(name.lower(), hook.text, hook.energy, hook.pace, hook.mute, hook.gap, said=hook.said, act=hook.act), *mine[name]]
    return out


# ---- the converter ---------------------------------------------------------------------------------------

def _source(text: str) -> tuple[list[str], list[list[str]]]:
    """(the `say:` lines, each Short's spoken lines as written)."""
    says: list[str] = []
    shorts: list[list[str]] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        head = _SHORT.match(line)
        if head:
            if int(head[1]) != len(shorts) + 1:
                raise ValueError(f"line {n}: expected ## Short {len(shorts) + 1}, found {line!r}")
            shorts.append([])
        elif line.lower().startswith("say:"):
            says.append(line)
        elif not line or line.startswith("#"):
            continue
        elif not shorts or not LINE.match(line):
            raise ValueError(f"line {n}: a spoken line needs a {{direction}} under a ## Short: {line[:50]!r}")
        else:
            shorts[-1].append(line)
    if not 1 <= len(shorts) <= len(SECTIONS) or not all(len(s) > 1 for s in shorts):
        raise ValueError(f"a set is 1 to {len(SECTIONS)} Shorts of at least two lines each, found "
                         f"{[len(s) for s in shorts]} lines")
    return says, shorts


def convert(text: str) -> str:
    """The set script in the engine's format. Spoken words, directions and pauses are copied as written."""
    says, shorts = _source(text)
    out = [*says, ""] if says else []
    names = SECTIONS[:len(shorts)]
    for name, lines in zip(names, shorts, strict=True):
        out += [f"## {name}", *lines[1:]]
    out.append("## Shorts")
    for name, lines in zip(names, shorts, strict=True):
        direction, rest = lines[0].split("}", 1)
        out.append(f"{direction}}} {name}: {rest.strip()}")
    return "\n".join(out) + "\n"


def _spoken(take: Take) -> tuple[str, int, str, bool]:
    return take.said, take.energy, take.pace, take.mute


def spoken_differences(source: str, converted: str) -> list[str]:
    """Where the converted script would be read differently from the source: empty when every line, its direction
    and its place are the same, and the `say:` lines too."""
    says, shorts = _source(source)
    want = [_spoken(parse_performance(line)[0]) for lines in shorts for line in lines]
    got = [_spoken(t) for t in ordered(parse_performance(converted))]
    out = [f"line {n}: {a[0]!r} became {b[0]!r}" for n, (a, b) in enumerate(zip(want, got), 1) if a != b]
    if len(want) != len(got):
        out.append(f"{len(want)} spoken lines became {len(got)}")
    if says != [x for x in converted.splitlines() if x.lower().startswith("say:")]:
        out.append("the say: lines differ")
    return out


# ---- the recording ----------------------------------------------------------------------------------------

def _level(clip: np.ndarray, usual: float, sr: int) -> np.ndarray:
    """A hook brought to the narration's level (perform.py's rule for takes) with soft edges."""
    rms = float(np.sqrt(np.mean(clip ** 2))) if len(clip) else 0.0
    gain = float(np.clip((usual / rms) ** 0.6, 0.7, 1.5)) if rms and usual else 1.0
    fade = min(len(clip) // 2, int(0.012 * sr))
    env = np.ones(len(clip), np.float32)
    env[:fade], env[len(clip) - fade:] = np.linspace(0, 1, fade), np.linspace(1, 0, fade)
    return (clip * gain * env).astype(np.float32)


def splice(lines: list[dict], words: list[dict], cold: dict[str, dict], narration: np.ndarray,
           hooks: dict[str, np.ndarray], sr: int) -> tuple[np.ndarray, list[dict], list[dict]]:
    """(audio, lines, words) with each hook in front of its section's narration. `lines` and `words` are as
    perform.py wrote them, `cold` is cold.json and `hooks` the hook takes' samples at `sr`, silence trimmed."""
    segs = {name: (a, b) for name, a, b in segments(lines)}
    sections = wanted([*segs, *cold])
    missing = [s for s in sections if s not in segs or s not in cold or s not in hooks]
    if missing:
        raise ValueError(f"the recording has no hook or no lines for {', '.join(missing)}")
    cuts = [narration[round(x["start"] * sr):round(x["end"] * sr)] for x in lines]
    usual = float(np.median([np.sqrt(np.mean(c ** 2)) for c in cuts if len(c)] or [0.0]))
    parts: list[np.ndarray] = []
    rows: list[dict] = []
    said: list[dict] = []
    at = 0
    for n, name in enumerate(sections):
        a, b = segs[name]
        hook = _level(hooks[name], usual, sr)
        start = at / sr
        rows.append({"beat": name.lower(), "text": cold[name]["text"], "start": round(start, 3),
                     "end": round((at + len(hook)) / sr, 3), "gap": HOOK_GAP, "mute": False, "energy": 4, **({"act": cold[name]["act"]} if "act" in cold[name] else {})})
        said += [{**w, "s": round(w["s"] + start, 3), "e": round(w["e"] + start, 3)} for w in cold[name]["words"]]
        at += len(hook) + round(HOOK_GAP * sr)
        parts += [hook, np.zeros(round(HOOK_GAP * sr), np.float32)]
        onset, close = lines[a]["start"], lines[b]["end"]
        body = narration[round(onset * sr):round(close * sr)]
        move = at / sr - onset
        rows += [{**x, "start": round(x["start"] + move, 3), "end": round(x["end"] + move, 3)} for x in lines[a:b + 1]]
        said += [{**w, "s": round(max(w["s"], onset - 0.05) + move, 3), "e": round(w["e"] + move, 3)}
                 for w in words if w["e"] > onset + 0.02 and w["s"] < close - 0.02]
        parts.append(body)
        at += len(body)
        if n < len(sections) - 1:
            parts.append(np.zeros(round(SET_GAP * sr), np.float32))
            at += round(SET_GAP * sr)
    return (np.concatenate(parts).astype(np.float32), [{**x, "i": i} for i, x in enumerate(rows)], said)


# ---- the plan ---------------------------------------------------------------------------------------------

def set_shorts(lines: list[dict], segs: list[tuple[str, int, int]], hooks: dict[str, tuple[str, str]],
               words: list[dict]) -> list[dict]:
    """The planner's Short rows for a set: `build_shorts`' keys, with no cold lead-in and nothing frozen."""
    out = []
    for n, (name, a, b) in enumerate(segs):
        onset, last = lines[a]["start"], lines[b]["end"]
        start = frames(max(0.0, onset - PRE))
        hi = last + TAIL
        if n + 1 < len(segs):
            hi = min(hi, lines[segs[n + 1][1]]["start"] - PRE - 1 / FPS)
        end = frames(max(hi, last + 0.12))
        mine = [{**w, "s": round(w["s"] - start / FPS, 3), "e": round(w["e"] - start / FPS, 3)}
                for w in words if w["e"] > onset + 0.02 and w["s"] < last - 0.02]
        hook, accent = hooks[name]
        out.append({"id": f"short-{name[1:]}", "segment": name, "from": start, "to": end, "freeze": start,
                    "tease": start, "cold_frames": 0, "hook": hook, "accent": accent, "words": mine})
    return out


def set_problems(film: dict, lines: list[dict]) -> list[str]:
    """What is wrong with a set's structure whatever the voice sounds like: S1 up to the highest section its lines
    or its film.json hooks name, every line in one of them, and each opening (with its hook) on its own scene, which cuts in."""
    segs = segments(lines)
    names = [name for name, _, _ in segs]
    out = []
    hooks = film.get("shorts", {}).get("hooks", {}) if isinstance(film.get("shorts"), dict) else {}
    need = wanted([*names, *(hooks if isinstance(hooks, dict) else ())])
    if names != list(need):
        out.append(f"a shorts set needs exactly {_headings(need)}, found {', '.join(names) or 'none'}")
    inside = {i for _, a, b in segs for i in range(a, b + 1)}
    out += [f"line {x['i']} is outside {_headings(need)}" for x in lines if x["i"] not in inside]
    scenes = film.get("scenes")
    by_line = {s.get("line"): s for s in scenes if isinstance(s, dict)} if isinstance(scenes, list) else {}
    for name, a, _ in segs:
        if a not in by_line:
            out.append(f"{name} needs its own opening scene starting at line {a}, its hook")
        elif a and by_line[a].get("turn") != "cut":
            out.append(f"{name}'s opening scene must have turn cut, so no earlier picture shows in it")
    return out


def length_problems(rows: list[dict], lo: float, hi: float) -> list[str]:
    spans = [(x["segment"], (x["to"] - x["from"]) / FPS) for x in rows]
    return [f"{name} is {sec:.1f} s ({lo:g}-{hi:g})" for name, sec in spans if not lo <= sec <= hi]


def stand_in_lines(takes: list[Take]) -> list[dict]:
    """Stand-in times for a set not recorded yet, by the number of words, so a long line gets a long picture and each
    Short comes out about as long as it will be read."""
    out: list[dict] = []
    at = 0.0
    for i, t in enumerate(takes):
        if out:
            at += SET_GAP if t.beat != takes[i - 1].beat else HOOK_GAP
        length = max(1.4, SECONDS_PER_WORD * len([w for w in t.text.split() if w.strip("/")]))
        out.append({"i": i, "start": round(at, 3), "end": round(at + length, 3), "beat": t.beat, "text": t.text})
        at += length
    return out


def stand_in_words(lines: list[dict]) -> list[dict]:
    """Caption words for a set not recorded yet: each line's words spread evenly over its stand-in time."""
    out = []
    for x in shift(lines, 0.0):
        said = [w for w in x["text"].split() if w.strip("/")]
        step = (x["end"] - x["start"]) / max(1, len(said))
        out += [{"w": w, "s": round(x["start"] + step * i, 3), "e": round(x["start"] + step * (i + 1), 3)}
                for i, w in enumerate(said)]
    return out
