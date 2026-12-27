"""Pictures nobody has time to see: a board covered by its own close-up while it is still sliding in."""
from __future__ import annotations

from typing import Any

BLINK = 5           # up to here the change of scene still covers it
READABLE = 42       # 1.4 s: a board slides in for about 1 s and has to be seen after that
SCENE = 15          # half a second


def _gaps(props: Any, length: int) -> list[tuple[int, int]]:
    """The stretches of a scene in which its own picture shows, between the close-ups laid over it."""
    inserts = props.get("inserts") if isinstance(props, dict) else None
    spans = []
    for insert in inserts if isinstance(inserts, list) else []:
        shot = insert.get("shot") if isinstance(insert, dict) else None
        at, until = (shot.get("at"), insert.get("until")) if isinstance(shot, dict) else (None, None)
        if isinstance(at, int) and isinstance(until, int):
            spans.append((at, until))
    if not spans:
        return []
    out, free = [], 0
    for at, until in sorted(spans):
        out.append((free, at))
        free = max(free, until)
    return [*out, (free, length)]


def flash_problems(film: dict) -> list[str]:
    """One sentence for each picture on screen for less than a viewer needs. `film` has its cues as frames."""
    out = []
    for s in film["scenes"]:
        length = s["end"] - s["start"]
        if length < SCENE:
            out.append(f"scene '{s['id']}' is on screen for {length} frames: drop it or give it time")
        out += [f"scene '{s['id']}' shows its own picture for {b - a} frames at frame {s['start'] + a}, beside a close-up: "
                "start the close-up with the scene, end it with the scene, or leave at least 42 frames"
                for a, b in _gaps(s.get("props"), length) if BLINK < b - a < READABLE]
    return out
