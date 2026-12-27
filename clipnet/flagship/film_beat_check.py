"""Checks for beats, recipes and the values a film's sounds are made from. Pure functions, no files.

The contract with `film_check.film_problems`: when both report nothing, `film.sounds` and `film.resolve`
do not raise. Messages are one plain sentence naming the scene id and the beat kind."""
from __future__ import annotations

from typing import Any

from clipnet.flagship.film import CUE, LOOKS_LIKE_CUE, MAX_COUNT, beat_dicts, cue_seconds, shown

LIMIT = 1e9          # no seconds, gain or offset is this big: it also keeps NaN, infinity and huge ints out
RATE_MAX = 100
BAD_RECIPE = "is not a list of sounds with a cue, an offset and a gain"


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_num(value: Any) -> bool:
    """A real, finite number (not a bool, NaN or infinity)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < LIMIT


def is_count(value: Any) -> bool:
    return is_int(value) and 1 <= value <= MAX_COUNT


def is_cue(value: Any) -> bool:
    return isinstance(value, str) and CUE.match(value) is not None


def needs_cue(value: Any, where: str, field: str) -> list[str]:
    """A fixed cue position must hold a cue (a look-alike string is reported by the film's cue scan)."""
    if is_cue(value) or (isinstance(value, str) and LOOKS_LIKE_CUE.fullmatch(value)):
        return []
    return [f"{where} needs a cue in '{field}'"]


def scene_label(i: int, scene: Any) -> str:
    sid = scene.get("id") if isinstance(scene, dict) else None
    return f"scene '{shown(sid)}'" if isinstance(sid, str) and sid else f"scene {i + 1}"


def cue_before(to: Any, at: Any, lines: list[dict] | None) -> bool:
    """True when cue `to` is earlier than cue `at`. With `lines`, by seconds; without, only where it is
    certain (same anchor and same line, or same anchor and same offset)."""
    if not (is_cue(to) and is_cue(at)):
        return False
    a, t = CUE.match(at), CUE.match(to)
    if lines is not None and max(int(a[1]), int(t[1])) < len(lines):
        return cue_seconds(to, lines) < cue_seconds(at, lines)
    if a[2] != t[2]:
        return False
    line_a, line_t, off_a, off_t = int(a[1]), int(t[1]), float(a[3] or 0), float(t[3] or 0)
    if line_a == line_t:
        return off_t < off_a
    return off_a == off_t and line_t < line_a


def _sound_ok(snd: Any) -> bool:
    if not isinstance(snd, dict) or not (isinstance(snd.get("cue"), str) and snd["cue"]):
        return False
    if not (is_num(snd.get("offset")) and is_num(snd.get("gain"))):
        return False
    if "count" in snd and not is_count(snd["count"]):
        return False
    if "over" in snd and not (is_num(snd["over"]) and snd["over"] > 0):
        return False
    if "rate" in snd and not (is_num(snd["rate"]) and 0 < snd["rate"] <= RATE_MAX):
        return False
    return "min" not in snd or is_count(snd["min"])


def _recipe_ok(recipe: Any) -> bool:
    return isinstance(recipe, list) and bool(recipe) and all(_sound_ok(s) for s in recipe)


def _override_problems(pre: str, beat: dict) -> list[str]:
    """Wrong types or ranges in the beat's own count, over and gain."""
    out = []
    if "count" in beat and not is_count(beat["count"]):
        out.append(f"{pre} has a count that is not a whole number from 1 to {MAX_COUNT}")
    if "over" in beat and not (is_num(beat["over"]) and beat["over"] > 0):
        out.append(f"{pre} has an 'over' that is not a number above 0")
    if "gain" in beat and not is_num(beat["gain"]):
        out.append(f"{pre} has a gain that is not a finite number")
    return out


def _spread_problems(pre: str, beat: dict, first: dict, lines: list[dict] | None) -> list[str]:
    """Whether the recipe's first sound has what the beat's `to`, `count` and `over` ask of it."""
    bad_over = "over" in beat and not (is_num(beat["over"]) and beat["over"] > 0)
    if ("count" in beat and not is_count(beat["count"])) or bad_over:
        return []                               # already reported as a bad value
    has_count = beat.get("count", first.get("count")) is not None
    if "to" in beat:
        out = needs_cue(beat["to"], pre, "to")
        if cue_before(beat["to"], beat["at"], lines):
            out.append(f"{pre} has a 'to' cue earlier than its 'at' cue")
        if not has_count and "rate" not in first:
            out.append(f"{pre} has a 'to' cue but its recipe has no rate or count")
        return out
    if "rate" in first and not has_count:
        return [f"{pre} has no 'to' cue but its recipe spreads by rate"]
    if has_count and "over" not in beat and "over" not in first:
        return [f"{pre} has a count but no 'over' seconds and no 'to' cue"]
    if "over" in beat and not has_count:
        return [f"{pre} has 'over' seconds but no count"]
    return []


def _one_beat(label: str, beat: dict, recipe: Any, lines: list[dict] | None) -> list[str]:
    kind = beat["beat"]
    if recipe is None:
        return [f"{label} uses beat '{kind}', which has no recipe"]
    if not _recipe_ok(recipe):
        return [f"{label} uses beat '{kind}', whose recipe {BAD_RECIPE}"]
    pre = f"{label} beat '{kind}'"
    return _override_problems(pre, beat) + _spread_problems(pre, beat, recipe[0], lines)


def beat_problems(film: Any, recipes: Any, lines: list[dict] | None = None) -> list[str]:
    """Beat kinds with no recipe, recipes that are not well formed, and beat values the recipe cannot honour.

    `lines` (the narration lines) lets a `to` cue that falls before its `at` cue be found in every case. With
    no problems here and none from `film_problems`, `sounds()` and `resolve()` do not raise."""
    if not isinstance(recipes, dict):
        return ["recipes must be an object"]
    out: list[str] = []
    turn = recipes.get("turn", [])
    if not (isinstance(turn, list) and all(_sound_ok(s) for s in turn)):
        out.append(f"the turn recipe {BAD_RECIPE}")
    table = recipes.get("beats", {})
    if not isinstance(table, dict):
        out.append("recipes needs a 'beats' object")
        table = {}
    scenes = film.get("scenes") if isinstance(film, dict) else None
    for i, sc in enumerate(scenes if isinstance(scenes, list) else []):
        if isinstance(sc, dict):
            for beat in beat_dicts(sc.get("props")):
                out += _one_beat(scene_label(i, sc), beat, table.get(beat["beat"]), lines)
    return out
