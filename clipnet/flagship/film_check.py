"""What is wrong with a film.json, and whether its holds sit where a film needs them. No files read.

The contract: when `film_problems(...) == []` and `beat_problems(...) == []`, `film.sounds()` and
`film.resolve()` do not raise, for any JSON value in any place. Every problem is one plain sentence naming
the scene id or the number of the list entry it is about (counting from 1)."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from clipnet.flagship.film import (
    CUE,
    HOLD_SECONDS,
    HOLD_WORDS,
    LOOKS_LIKE_CUE,
    MAX_COUNT,
    WINDOWS,
    shown,
    walk_dicts,
)
from clipnet.flagship.film_beat_check import (
    beat_problems,
    cue_before,
    is_count,
    is_int,
    is_num,
    needs_cue,
    scene_label,
)
from clipnet.flagship.qa import SHAPES

__all__ = ["beat_problems", "film_problems", "hold_problems"]
REQUIRED = ("brand", "ep", "shape", "composition", "lines", "scenes")
TURNS = ("slide", "fade", "cut")
END = "end"           # in ambience and music `to: "end"` is the film's end, so no scene may have this id


def hold_problems(spans: list[tuple[float, float]], words: list[str], total_s: float) -> list[str]:
    """Why these holds are not in their thirds of the film, too short or long, too wordy or overlapping."""
    if len(spans) != len(WINDOWS) or len(words) != len(spans):
        return [f"a film needs {len(WINDOWS)} holds with their words, "
                f"found {len(spans)} holds and {len(words)} word lists"]
    if total_s <= 0:
        return ["the film has no length to place the holds in"]
    out: list[str] = []
    for n, ((a, b), text, (lo, hi)) in enumerate(zip(spans, words, WINDOWS, strict=True), 1):
        share = (a + b) / 2 / total_s
        if not lo <= share <= hi:
            out.append(f"hold {n} is centred at {int(share * 100)}% of the film "
                       f"({round(lo * 100)}-{round(hi * 100)}%)")
        if not HOLD_SECONDS[0] <= round(b - a, 3) <= HOLD_SECONDS[1]:
            out.append(f"hold {n} lasts {b - a:.1f} s ({HOLD_SECONDS[0]:.1f}-{HOLD_SECONDS[1]:.1f})")
        if len(text.split()) > HOLD_WORDS:
            out.append(f"hold {n} has {len(text.split())} words (max {HOLD_WORDS})")
    out += [f"holds {n} and {n + 1} overlap or are out of order"
            for n, (x, y) in enumerate(zip(spans, spans[1:], strict=False), 1) if y[0] < x[1]]
    return out


def _one_scene(label: str, sc: dict, n_lines: int, types: set[str] | None) -> list[str]:
    out: list[str] = []
    if not (isinstance(sc.get("id"), str) and sc["id"]):
        out.append(f"{label} has no id")
    kind = sc.get("type")
    if not isinstance(kind, str) or (types is not None and kind not in types):
        out.append(f"{label} has type '{shown(kind)}', which is not a scene type")
    if sc.get("turn") not in TURNS:
        out.append(f"{label} has turn '{shown(sc.get('turn'))}' (slide, fade or cut)")
    line = sc.get("line")
    if not is_int(line) or not 0 <= line < n_lines:
        out.append(f"{label} starts at line '{shown(line)}', which is not one of the {n_lines} lines")
    if kind == "setpiece" and not (isinstance(sc.get("component"), str) and sc["component"]):
        out.append(f"{label} is a set piece with no component")
    if "props" in sc and not isinstance(sc["props"], dict):
        out.append(f"{label} props must be an object")
    return out


def _scene_problems(scenes: Any, n_lines: int, types: set[str] | None, one_piece: bool) -> list[str]:
    if not isinstance(scenes, list) or not scenes:
        return ["scenes must be a list with at least one scene"]
    out: list[str] = []
    seen: set[str] = set()
    prev, pieces = -1, 0
    for i, sc in enumerate(scenes):
        label = scene_label(i, sc)
        if not isinstance(sc, dict):
            out.append(f"{label} is not an object")
            continue
        out += _one_scene(label, sc, n_lines, types)
        if sc.get("id") == END:
            out.append(f"scene {i + 1} has the id '{END}', which is reserved for the end of the film")
        if isinstance(sc.get("id"), str):
            if sc["id"] in seen:
                out.append(f"{label} repeats a scene id")
            seen.add(sc["id"])
        pieces += sc.get("type") == "setpiece"
        line = sc.get("line")
        if is_int(line):
            if (i == 0 and line != 0) or (i > 0 and line <= prev):
                out.append(f"{label} starts at line {line}, scene lines must rise from line 0")
            prev = line
    if one_piece and pieces != 1:
        out.append(f"a film has exactly one set piece scene, this one has {pieces}")
    return out


def _hold_entries(film: dict) -> list[str]:
    holds = film.get("holds", [])
    if not isinstance(holds, list):
        return ["holds must be a list"]
    shape = film["shape"]
    needed = {"shorts": (0,)}.get(shape, (3,))
    wanted = "no holds" if needed == (0,) else "exactly 3 holds"
    out = [f"a {shape} film has {wanted}, this one has {len(holds)}"
           ] if shape in SHAPES and len(holds) not in needed else []
    for n, h in enumerate(holds, 1):
        if not isinstance(h, dict):
            out.append(f"hold {n} is not an object")
            continue
        out += needs_cue(h.get("at"), f"hold {n}", "at")
        lo, hi = HOLD_SECONDS
        if not is_num(h.get("seconds")) or not lo <= round(h["seconds"], 3) <= hi:
            out.append(f"hold {n} needs seconds from {lo:.1f} to {hi:.1f}")
        words = h.get("words")
        if not isinstance(words, str) or len(words.split()) > HOLD_WORDS:
            out.append(f"hold {n} needs words, a string of at most {HOLD_WORDS} words")
    return out


def _sound_entries(film: dict, lines: list[dict] | None) -> list[str]:
    entries = film.get("sounds", [])
    if not isinstance(entries, list):
        return ["sounds must be a list"]
    out: list[str] = []
    for n, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            out.append(f"sound {n} is not an object")
            continue
        out += needs_cue(e.get("at"), f"sound {n}", "at")
        if not (isinstance(e.get("cue"), str) and e["cue"]) or not is_num(e.get("gain")):
            out.append(f"sound {n} needs a cue name and a gain")
        if ("to" in e) != ("count" in e):
            out.append(f"sound {n} needs both 'to' and 'count' to spread, or neither")
        if "to" in e:
            out += needs_cue(e["to"], f"sound {n}", "to")
            if cue_before(e["to"], e.get("at"), lines):
                out.append(f"sound {n} ends before it starts: 'to' is earlier than 'at'")
        if "count" in e and not is_count(e["count"]):
            out.append(f"sound {n} needs a whole count from 1 to {MAX_COUNT}")
    return out


def _span_entries(film: dict, key: str, ids: set[str]) -> list[str]:
    entries = film.get(key, [])
    if not isinstance(entries, list):
        return [f"{key} must be a list"]
    out: list[str] = []
    for n, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            out.append(f"{key} {n} is not an object")
            continue
        for end in ("from", "to"):
            if end not in e:
                out.append(f"{key} {n} has no '{end}'")
            elif end == "to" and e[end] == END:
                continue
            elif not (isinstance(e[end], str) and e[end] in ids):
                out.append(f"{key} {n} names scene '{shown(e[end])}' in '{end}', which does not exist")
    return out


def _shorts_problems(film: dict) -> list[str]:
    shorts = film.get("shorts", {})
    if not isinstance(shorts, dict):
        return ["shorts must be an object"]
    hooks, teases = shorts.get("hooks", {}), shorts.get("teases", {})
    if not isinstance(hooks, dict) or not isinstance(teases, dict):
        return ["shorts hooks and teases must be objects"]
    out: list[str] = []
    if film["shape"] in SHAPES:
        lo, hi = SHAPES[film["shape"]].shorts
        if not lo <= len(hooks) <= hi:
            need = str(lo) if lo == hi else f"{lo}-{hi}"
            out.append(f"shorts has {len(hooks)} hooks, a {film['shape']} film needs {need}")
    for key, value in teases.items():
        if key not in hooks:
            out.append(f"shorts tease '{shown(key)}' has no hook")
        out += needs_cue(value, f"shorts tease '{shown(key)}'", shown(key))
    return out


def _cue_problem(s: str, where: str, n_lines: int) -> list[str]:
    m = CUE.match(s)
    if m is None:
        look_alike = LOOKS_LIKE_CUE.fullmatch(s)
        return [f"{where}: '{shown(s)}' looks like a cue but is not one"] if look_alike else []
    if int(m[1]) >= n_lines:
        return [f"{where} has cue '{s}' for line {m[1]}, but the film has {n_lines} lines"]
    return []


def _strings(node: Any) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def _cue_scan(film: dict) -> list[tuple[str, Any]]:
    """Every part of the film with the words that name it in a message."""
    parts: list[tuple[str, Any]] = []
    if isinstance(film["scenes"], list):
        parts += [(scene_label(i, sc), sc) for i, sc in enumerate(film["scenes"])]
    lists = {"holds": "hold", "sounds": "sound", "ambience": "ambience", "music": "music"}
    for key, name in lists.items():
        if isinstance(film.get(key), list):
            parts += [(f"{name} {i + 1}", item) for i, item in enumerate(film[key])]
    return parts + [(shown(k), v) for k, v in film.items() if k != "scenes" and k not in lists]


def _cue_problems(film: dict, n_lines: int) -> list[str]:
    parts = _cue_scan(film)
    return [p for where, node in parts for s in _strings(node) for p in _cue_problem(s, where, n_lines)]


def _beat_cue_problems(film: dict) -> list[str]:
    out: list[str] = []
    scenes = film["scenes"] if isinstance(film["scenes"], list) else []
    for i, sc in enumerate(scenes):
        for d in walk_dicts(sc.get("props") if isinstance(sc, dict) else None):
            if isinstance(d.get("beat"), str):
                out += needs_cue(d.get("at"), f"{scene_label(i, sc)} beat '{shown(d['beat'])}'", "at")
    return out


def film_problems(film: Any, n_lines: int, types: set[str] | None = None, one_piece: bool = True,
                  lines: list[dict] | None = None) -> list[str]:
    """Plain sentences for everything wrong with a film; empty when it is sound.

    `lines` (the narration lines) lets a sound whose `to` falls before its `at` be found in every case;
    without it only the certain cases are reported. With no problems here and none from `beat_problems`,
    `sounds()` and `resolve()` do not raise. `one_piece=False` skips only the one-set-piece rule."""
    if not isinstance(film, dict):
        return ["film.json must be a JSON object"]
    missing = [f"film.json has no '{k}'" for k in REQUIRED if k not in film]
    if missing:
        return missing
    if film["lines"] != n_lines:
        found = shown(film["lines"])
        return [f"film.json was written for {found} narration lines, the recording has {n_lines}"]
    out = [f"'{k}' must be a non-empty string" for k in ("brand", "ep", "composition")
           if not (isinstance(film[k], str) and film[k])]
    if not (isinstance(film["shape"], str) and film["shape"] in SHAPES):
        out.append(f"shape '{shown(film['shape'])}' is not one of {', '.join(SHAPES)}")
        film = {**film, "shape": None}
    ids = {sc["id"] for sc in film["scenes"] if isinstance(sc, dict) and isinstance(sc.get("id"), str)} \
        if isinstance(film["scenes"], list) else set()
    out += _scene_problems(film["scenes"], n_lines, types, one_piece) + _beat_cue_problems(film)
    out += _hold_entries(film) + _sound_entries(film, lines)
    out += _span_entries(film, "ambience", ids) + _span_entries(film, "music", ids)
    return out + _shorts_problems(film) + _cue_problems(film, n_lines)

