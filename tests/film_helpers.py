"""Shared film test data: the 40-line recording, a small recipes dict and the mini film."""

import json
import random
from pathlib import Path

from clipnet.flagship.episode import frames, shift

FIXTURE = Path(__file__).parent / "fixtures" / "film" / "orbit-mini.json"
LINES = [{"i": i, "start": 3.0 * i, "end": 3.0 * i + 2.5} for i in range(40)]
TYPES = {"sheet", "setpiece"}
RECIPES = {
    "turn": [{"offset": -0.05, "cue": "swipe", "gain": -12}, {"offset": 0.5, "cue": "impact", "gain": -19}],
    "beats": {
        "note": [{"offset": 0, "cue": "swipe", "gain": -23, "count": 7, "over": 0.8}],
        "stamp": [{"offset": 0, "cue": "whoosh", "gain": -20}, {"offset": 0.2, "cue": "impact", "gain": -10}],
        "route": [{"offset": 0, "cue": "tick", "gain": -23, "rate": 5, "min": 4}],
    },
}


def s(i: int, sec: float = 0.0) -> float:
    return LINES[i]["start"] + sec


def many(a: float, b: float, n: int) -> list[int]:  # the old planner's spread
    return [frames(a + (b - a) * k / max(1, n - 1)) for k in range(n)]


def mini(lines: int | None = None, two_setpieces: bool = False, cue: str | None = None) -> dict:
    film = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if lines is not None:
        film["lines"] = lines
    if two_setpieces:
        film["scenes"].append(
            {"id": "again", "type": "setpiece", "line": 36, "turn": "slide", "component": "Again"}
        )
    if cue is not None:
        film["scenes"][0]["props"]["notes"][0]["at"] = cue
    return film


def one_scene(props: dict) -> dict:
    return {"scenes": [{"id": "a", "line": 0, "turn": "cut", "props": props}], "sounds": []}


def edit(**changes) -> dict:
    film = mini()
    film.update(changes)
    return film


def noisy_lines(seed: int, n: int = 40) -> list[dict]:
    """Narration lines with irregular 3-decimal times, shifted by the planner's 0.6 s lead."""
    rng = random.Random(seed)
    rows, t = [], 0.0
    for i in range(n):
        end = round(t + rng.uniform(1.0, 4.0), 3)
        rows.append({"i": i, "start": t, "end": end})
        t = round(end + rng.uniform(0.2, 1.0), 3)
    return shift(rows, 0.6)
