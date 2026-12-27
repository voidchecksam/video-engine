"""sounds() and resolve() give exactly what the old hand-written planner gave, on irregular line times.

The reference below is the planner's own arithmetic (plan_orbit_ep04.py), copied literally."""

import random

import pytest

from clipnet.flagship.episode import FPS, Scene, frames, scene_specs, scene_starts
from clipnet.flagship.film import resolve, sounds
from tests.film_helpers import RECIPES, noisy_lines

LEADS = {"slide": 0.7, "fade": 0.4, "cut": 0.2}
OFFSETS = [
    f"{k * 5 / 100:+.2f}" for k in range(-10, 101)
]  # -0.50 to +5.00 in 0.05 steps, as written in a cue
SEEDS = [7, 8, 9]


class Planner:
    """The old planner's helpers on the shifted lines."""

    def __init__(self, lines: list[dict]) -> None:
        self.lines = lines
        self.out: list[dict] = []

    def s(self, i: int, sec: float = 0.0) -> float:
        return self.lines[i]["start"] + sec

    def e(self, i: int, sec: float = 0.0) -> float:
        return self.lines[i]["end"] + sec

    def add(self, sec: float, cue: str, gain: float) -> None:
        self.out.append({"at": frames(sec), "cue": cue, "gain": gain})

    def many(self, a: float, b: float, n: int, cue: str, gain: float) -> None:
        for k in range(n):
            self.add(a + (b - a) * k / max(1, n - 1), cue, gain)

    def nib(self, sec: float, dur: float = 0.8, n: int = 7, gain: float = -23) -> None:
        self.many(sec, sec + dur, n, "swipe", gain)

    def route(self, a: float, b: float) -> None:
        self.many(a, b, max(4, int((b - a) * 5)), "tick", -23)

    def result(self) -> list[dict]:
        return sorted((x for x in self.out if x["at"] >= 0), key=lambda x: x["at"])


def film_of(props: dict | None = None, explicit: list | None = None) -> dict:
    scene = {"id": "a", "line": 0, "turn": "cut", "props": props or {}}
    return {"scenes": [scene], "sounds": explicit or []}


def run(film: dict, lines: list[dict]) -> list[dict]:
    return sounds(film, lines, {"turn": [], "beats": RECIPES["beats"]}, {"a": 0.0})


@pytest.mark.parametrize("seed", SEEDS)
def test_single_explicit_sounds_match_the_planner_at_every_offset(seed):
    lines = noisy_lines(seed)
    p = Planner(lines)
    explicit = []
    for i in range(len(lines)):
        for o in OFFSETS:
            explicit.append({"at": f"L{i}{o}", "cue": "tick", "gain": -20})
            explicit.append({"at": f"L{i}e{o}", "cue": "pop", "gain": -17})
            p.add(p.s(i, float(o)), "tick", -20)
            p.add(p.e(i, float(o)), "pop", -17)
    assert run(film_of(explicit=explicit), lines) == p.result()


@pytest.mark.parametrize("seed", SEEDS)
def test_spread_explicit_sounds_match_the_planner(seed):
    lines = noisy_lines(seed)
    p = Planner(lines)
    explicit = []
    for i in range(0, 40, 3):
        for j in [x for x in (i, i + 2) if x < 40]:
            for a in OFFSETS[::7]:
                for b in OFFSETS[3::9]:
                    entry = {"at": f"L{i}{a}", "to": f"L{j}{b}", "count": 9, "cue": "tick", "gain": -22}
                    explicit.append(entry)
                    p.many(p.s(i, float(a)), p.s(j, float(b)), 9, "tick", -22)
    assert run(film_of(explicit=explicit), lines) == p.result()


@pytest.mark.parametrize("seed", SEEDS)
def test_note_beats_match_the_planner_at_every_offset(seed):
    lines = noisy_lines(seed)
    p = Planner(lines)
    notes = []
    for i in range(len(lines)):
        for o in OFFSETS:
            notes.append({"beat": "note", "at": f"L{i}{o}"})
            p.nib(p.s(i, float(o)))
    assert run(film_of({"notes": notes}), lines) == p.result()


@pytest.mark.parametrize("seed", SEEDS)
def test_route_beats_match_the_planner_over_a_grid_of_at_and_to(seed):
    lines = noisy_lines(seed)
    p = Planner(lines)
    routes = []
    for i in range(0, 40, 4):
        for j in [x for x in (i, i + 1, i + 4) if x < 40]:
            for a in OFFSETS[10:31]:
                for b in OFFSETS[10:71:2]:
                    routes.append({"beat": "route", "at": f"L{i}{a}", "to": f"L{j}{b}"})
                    p.route(p.s(i, float(a)), p.s(j, float(b)))
    got = run(film_of({"routes": routes}), lines)
    assert got == p.result()
    assert len(got) > 20000  # the grid really exercises the rate count, including exact-integer ties


@pytest.mark.parametrize("seed", range(20))
def test_scene_turns_match_the_planner(seed):
    rng = random.Random(seed)
    lines = noisy_lines(seed, 60)
    picks = sorted(rng.sample(range(1, 55), 9))
    scenes = [Scene("s0", 0, "cut")] + [
        Scene(f"s{n + 1}", ln, rng.choice(list(LEADS))) for n, ln in enumerate(picks)
    ]
    starts = scene_starts(scenes, lines, LEADS)
    specs = scene_specs(scenes, starts, lines[-1]["end"] + 3.6)
    p = Planner(lines)
    for sc in specs[1:]:
        p.add(sc["start"] / FPS - 0.05, "swipe", -12)
        p.add(sc["start"] / FPS + 0.5, "impact", -19)
    film = {"scenes": [{"id": sc.id, "line": sc.line, "turn": sc.turn} for sc in scenes], "sounds": []}
    got = sounds(
        film, lines, {"turn": RECIPES["turn"], "beats": {}}, {sc.id: t for sc, t in zip(scenes, starts)}
    )
    assert got == p.result() and len(got) == 18


@pytest.mark.parametrize("seed", SEEDS)
def test_resolve_matches_frames_of_the_planners_seconds(seed):
    lines = noisy_lines(seed)
    p = Planner(lines)
    for start_frame in (0, frames(lines[3]["start"] - 0.7), frames(lines[17]["start"] - 0.2), 154):
        for i in range(len(lines)):
            cues = {f"{kind}{o}": f"L{i}{kind}{o}" for kind in ("", "e") for o in OFFSETS}
            out = resolve(cues, lines, start_frame)
            for key, cue in cues.items():
                at = p.e(i, float(key[1:])) if key.startswith("e") else p.s(i, float(key))
                assert start_frame + out[key] == frames(at), (cue, start_frame)
