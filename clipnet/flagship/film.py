"""A film as one data file: scenes name a type, every timing is a cue tied to a narration line, and one cue
places both the picture event and its sound. Pure functions only: nothing here reads a file or starts one.

A cue is `L<line>[e][+|-<seconds>]`: `L12+0.4` is 0.4 s after line 12 starts, `L20e+1` is 1 s after line 20
ends. The line has 1 to 5 digits, the offset 1 to 4 digits and up to 3 decimals; anything longer is not a cue.
A cue's frame is `frames(cue_seconds(cue, lines))`. `resolve(node, lines, start_frame)` is the one function
that turns the cues in a scene's props into frames counted from the scene: `frames(cue) - start_frame`, in
integers, so `start_frame + result` is the frame `sounds()` gives the same cue (the sound is never a frame
off the picture, even at a half-frame cue).

The checks (`film_problems`, `beat_problems`, `hold_problems`) live in `film_check` and `film_beat_check`;
they are served from here too. The contract: when `film_problems(...) == []` and `beat_problems(...) == []`,
`sounds()` and `resolve()` do not raise (`resolve` only refuses a `start_frame` that is not an int)."""
from __future__ import annotations

import importlib
import re
from collections.abc import Iterator
from typing import Any

from clipnet.flagship.episode import FPS, frames

CUE = re.compile(r"^L([0-9]{1,5})(e?)([+-][0-9]{1,4}(?:\.[0-9]{1,3})?)?\Z")
LOOKS_LIKE_CUE = re.compile(r"L[0-9]\S*")
# where each of the three holds is centred, as a share of the film
WINDOWS = ((0.20, 0.28), (0.44, 0.60), (0.80, 0.90))
HOLD_SECONDS = (4.0, 5.5)
HOLD_WORDS = 4
MAX_COUNT = 1000
_CHECKS = {"film_problems": "film_check", "hold_problems": "film_check", "beat_problems": "film_beat_check"}


def __getattr__(name: str) -> Any:
    if name in _CHECKS:
        return getattr(importlib.import_module(f"clipnet.flagship.{_CHECKS[name]}"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def shown(value: Any, limit: int = 40) -> str:
    """`value` as text for a message, cut short so a huge string cannot flood it."""
    text = str(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def cue_seconds(ref: str, lines: list[dict]) -> float:
    """The cue as seconds into the film: the line's time plus the offset, one float addition, no rounding."""
    m = CUE.match(ref) if isinstance(ref, str) else None
    if m is None:
        raise ValueError(f"'{shown(ref)}' is not a cue")
    line = int(m[1])
    if line >= len(lines):
        raise ValueError(f"cue '{ref}' names line {line}, but there are {len(lines)} lines")
    base = lines[line]["end" if m[2] else "start"]
    return base if m[3] is None else base + float(m[3])


def resolve(node: Any, lines: list[dict], start_frame: int) -> Any:
    """A copy of `node` with every cue string replaced by its frame counted from the scene, which starts at
    `start_frame`. The one cue-to-frame function: each cue is `frames(cue_seconds(cue, lines)) - start_frame`,
    integer arithmetic, so `start_frame + result` is exactly the frame the cue's sound has. Rounding the
    difference in seconds instead can land a half-frame cue one frame away."""
    if isinstance(start_frame, bool) or not isinstance(start_frame, int):
        raise TypeError(f"start_frame must be an int (a frame number), got {shown(start_frame)}")
    return _resolve(node, lines, start_frame)


def _resolve(node: Any, lines: list[dict], start_frame: int) -> Any:
    if isinstance(node, dict):
        return {k: _resolve(v, lines, start_frame) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, lines, start_frame) for v in node]
    if isinstance(node, str) and CUE.match(node):
        return frames(cue_seconds(node, lines)) - start_frame
    return node


def walk_dicts(node: Any) -> Iterator[dict]:
    """Every dict inside `node`, depth first in document order."""
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk_dicts(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_dicts(v)


def beat_dicts(props: Any) -> Iterator[dict]:
    """Every object in `props` with a "beat" string and an "at" string."""
    return (d for d in walk_dicts(props) if isinstance(d.get("beat"), str) and isinstance(d.get("at"), str))


def beats(props: Any) -> list[tuple[str, str]]:
    """(beat kind, cue) for every object in `props` that has a "beat" and an "at" string."""
    return [(d["beat"], d["at"]) for d in beat_dicts(props)]


def _spread(a: float, b: float, n: int) -> list[float]:
    """`n` times from `a` to `b`, both ends included."""
    return [a + (b - a) * k / max(1, n - 1) for k in range(n)]


def _first_count(snd: dict, beat: dict, t: float, to_s: float) -> int | None:
    if "count" in beat:
        return beat["count"]
    if "rate" in snd:
        return max(snd.get("min", 1), int((to_s - t) * snd["rate"]))
    return snd.get("count")


def _beat_times(snd: dict, beat: dict, t: float, first: bool, lines: list[dict]) -> list[float]:
    """When one sound of a beat's recipe plays. The beat's count/over/to override the recipe's first sound."""
    count, over = snd.get("count"), snd.get("over")
    if first:
        count, over = beat.get("count", count), beat.get("over", over)
        if "to" in beat:
            to_s = cue_seconds(beat["to"], lines)
            n = _first_count(snd, beat, t, to_s)
            if n is None:
                raise ValueError(f"beat '{beat['beat']}' has a 'to' cue but its recipe has no rate or count")
            return _spread(t, to_s, n)
    return _spread(t, t + (over or 0), count) if count else [t]


def _beat_sounds(recipe: list[dict], beat: dict, lines: list[dict]) -> list[tuple[float, str, float]]:
    at = cue_seconds(beat["at"], lines)
    out: list[tuple[float, str, float]] = []
    for i, snd in enumerate(recipe):
        gain = beat.get("gain", snd["gain"]) if i == 0 else snd["gain"]
        out += [(sec, snd["cue"], gain) for sec in _beat_times(snd, beat, at + snd["offset"], i == 0, lines)]
    return out


def _explicit_sound(entry: dict, lines: list[dict]) -> list[tuple[float, str, float]]:
    a = cue_seconds(entry["at"], lines)
    times = _spread(a, cue_seconds(entry["to"], lines), entry["count"]) if "to" in entry else [a]
    return [(sec, entry["cue"], entry["gain"]) for sec in times]


def sounds(film: dict, lines: list[dict], recipes: dict, scene_starts: dict[str, float]) -> list[dict]:
    """[{"at": frame, "cue", "gain"}] sorted by frame: scene turns, then beats, then the explicit list.

        Each turn sound is at the frame-rounded scene start plus the offset. Sounds that land before frame 0 are dropped;
        nothing is clipped at the end. Raises only on a film the checks report."""
    scenes = film["scenes"]
    raw: list[tuple[float, str, float]] = []
    for sc in scenes[1:]:
        start = frames(scene_starts[sc["id"]]) / FPS
        # a film may replace the brand's turn sounds, for one that sounds its chapter turns only
        raw += [(start + t["offset"], t["cue"], t["gain"]) for t in film.get("turn", recipes.get("turn", []))]
    table = recipes.get("beats", {})
    for sc in scenes:
        for beat in beat_dicts(sc.get("props")):
            if beat["beat"] not in table:
                raise ValueError(f"beat '{beat['beat']}' has no recipe")
            raw += _beat_sounds(table[beat["beat"]], beat, lines)
    for entry in film.get("sounds", []):
        raw += _explicit_sound(entry, lines)
    out = [{"at": frames(sec), "cue": cue, "gain": gain} for sec, cue, gain in raw]
    return sorted((s for s in out if s["at"] >= 0), key=lambda s: s["at"])


def hold_spans(film: dict, lines: list[dict]) -> list[tuple[float, float]]:
    """(start, start + seconds) for each hold, in order."""
    spans = []
    for h in film.get("holds", []):
        start = cue_seconds(h["at"], lines)
        spans.append((start, start + h["seconds"]))
    return spans
