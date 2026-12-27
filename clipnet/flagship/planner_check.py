"""What stops the planner, as plain sentences. Pure: no file is read. The checking lives apart from the
building (`planner`): the checks are a separate concern, and they import the building blocks, so the
planner cannot import them back (callers import `check` and `problems` from here).

`check` returns two lists. The first is everything that is wrong whatever the narration sounds like (the
film's structure, its beats, hooks and captions, how many segments there are). The second needs the recording:
hold windows, segment lengths, scene lengths, cold lines and Short windows. With stand-in lines (not recorded
yet) the second list is information only. Checks that read a cue's time use the shifted lines of the real
recording; with stand-in lines the film is checked without them, so only certain mistakes are reported."""
from __future__ import annotations

from typing import Any

from clipnet.flagship.episode import segment_problems, segments, shift
from clipnet.flagship.film import beat_problems, film_problems, hold_problems, hold_spans, shown
from clipnet.flagship.film_beat_check import is_num
from clipnet.flagship.film_check import TURNS
from clipnet.flagship.planner import LEAD, Timing, caption_words, make_shorts, merges_of, prepare
from clipnet.flagship.planner_inputs import input_problems
from clipnet.flagship.qa import SHAPES
from clipnet.flagship.roster import RosterKinds, roster_problems, timing_problems
from clipnet.flagship.shorts_set import is_set, length_problems, set_problems

SETTLE_MAX = 10.0


def _merge_ok(m: Any) -> bool:
    heard = m[0] if isinstance(m, list) and len(m) == 2 else None
    return (isinstance(heard, list) and bool(heard) and all(isinstance(h, str) and h for h in heard)
            and isinstance(m[1], str) and bool(m[1]))


def _caption_problems(caps: Any) -> list[str]:
    if not isinstance(caps, dict):
        return ["captions must be an object"]
    merges = caps.get("merges", [])
    if not isinstance(merges, list):
        return ["caption merges must be a list"]
    return [f"caption merge {n} must be [[heard words], shown word]" for n, m in enumerate(merges, 1)
            if not _merge_ok(m)]


def _shorts_extras(shorts: Any) -> list[str]:
    if not isinstance(shorts, dict):
        return []
    hooks = shorts.get("hooks", {})
    out = [f"hook {shown(k)} must be [text, label], two strings" for k, v in
           (hooks.items() if isinstance(hooks, dict) else [])
           if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, str) for x in v))]
    if shorts.get("turn", "slide") not in TURNS:
        out.append(f"shorts turn '{shown(shorts['turn'])}' is not slide, fade or cut")
    settle = shorts.get("settle", 1.0)
    if not (is_num(settle) and 0 <= settle <= SETTLE_MAX):
        out.append(f"shorts settle must be a number of seconds from 0 to {SETTLE_MAX:g}")
    return out


def _extras(film: Any) -> list[str]:
    if not isinstance(film, dict):
        return []
    return _caption_problems(film.get("captions", {})) + _shorts_extras(film.get("shorts", {}))


def music_problems(film: Any) -> list[str]:
    """Why the mix will refuse this film for its music. A film copied from a brand's gallery has none (galleries
    are never mixed), and the mix step only says so after the voice is recorded and the film rendered."""
    if not isinstance(film, dict) or film.get("music"):
        return []
    return ["the film has no music: give film.json a `music` list, one track per chapter (the mix refuses a silent bed)"]


def _segment_checks(film: Any, shifted: list[dict], stand_in: bool) -> tuple[list[str], list[str]]:
    """(count and opener problems, length problems). Stand-in lines without a script have no segments."""
    shape = film.get("shape") if isinstance(film, dict) else None
    if not (isinstance(shape, str) and shape in SHAPES):
        return [], []
    if stand_in and not any(x.get("beat") for x in shifted):
        return [], []
    if is_set(film):        # no film around them: its own sections and openings; lengths are on the windows
        return set_problems(film, shifted), []
    segs, count = segments(shifted), SHAPES[shape].shorts
    fixed = segment_problems(shifted, segs, lo=0.0, hi=float("inf"), count=count)
    lo, hi = SHAPES[shape].segment
    return fixed, [p for p in segment_problems(shifted, segs, lo, hi, count=count) if p not in fixed]


def _scene_lengths(t: Timing) -> list[str]:
    return [f"scene '{sp['id']}' lasts no time: it would run from frame {sp['start']} to {sp['end']}"
            for sp in t.specs if sp["end"] <= sp["start"]]


def _hold_checks(film: dict, t: Timing) -> list[str]:
    spans = hold_spans(film, t.lines)
    return hold_problems(spans, [h["words"] for h in film["holds"]], t.end) if spans else []


def _hook_problems(film: dict, segs: list[tuple[str, int, int]]) -> list[str]:
    hooks = film.get("shorts", {}).get("hooks", {})
    return [f"segment {key} has no hook in film.json" for key, _, _ in segs if key not in hooks]


def _cold_ok(entry: Any) -> bool:
    return isinstance(entry, dict) and is_num(entry.get("seconds")) and isinstance(entry.get("words"), list)


def _short_problems(film: dict, t: Timing, cold: Any, words: list[dict]) -> list[str]:
    cold = cold if isinstance(cold, dict) else {}
    segs = segments(t.lines)
    bad = [] if is_set(film) else [f"cold.json has no usable line for {key}" for key, _, _ in segs
                                  if not _cold_ok(cold.get(key))]
    if bad:
        return bad
    merges = merges_of(film)
    try:
        _, rows = make_shorts(film, t, caption_words(words, t, merges), cold, merges)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as err:
        return [f"the Shorts cannot be built: {err}"]
    return length_problems(rows, *SHAPES["shorts"].length) if is_set(film) else []


def _roster_timing(film: dict, t: Timing, kinds: RosterKinds | None) -> list[str]:
    if kinds is None:
        return []
    return timing_problems(film, t.starts, t.end, t.lines[-1]["end"], hold_spans(film, t.lines), kinds)


def check(film: Any, lines: Any, recipes: Any, cold: Any, words: Any, *, types: set[str] | None = None,
          one_piece: bool = True, stand_in: bool = False,
          kinds: RosterKinds | None = None) -> tuple[list[str], list[str]]:
    """(problems whatever the voice sounds like, problems that need the recording). `lines` are as
    recorded. `kinds` are the brand's roster scene types (`scenes/roster.json`), None when it has none."""
    unusable = input_problems(lines, words, cold, recorded=not stand_in)
    if unusable:
        return unusable, []
    shifted = shift(lines, LEAD)
    exact = None if stand_in else shifted
    structure = film_problems(film, len(lines), types, one_piece, exact) + beat_problems(film, recipes, exact)
    structure += _extras(film) + roster_problems(film, kinds)
    sound = not structure
    fixed, timing = _segment_checks(film, shifted, stand_in)
    structure += fixed
    if sound:
        t = prepare(film, lines)
        structure += _hook_problems(film, segments(shifted))
        timing += _scene_lengths(t) + _hold_checks(film, t) + _roster_timing(film, t, kinds)
        if not stand_in:
            timing += _short_problems(film, t, cold, words)
    return structure, timing


def problems(film: Any, lines: Any, recipes: Any, cold: Any, words: Any, *, types: set[str] | None = None,
             one_piece: bool = True, stand_in: bool = False, kinds: RosterKinds | None = None) -> list[str]:
    """Every problem, structure first."""
    structure, timing = check(film, lines, recipes, cold, words, types=types, one_piece=one_piece,
                              stand_in=stand_in, kinds=kinds)
    return structure + timing
