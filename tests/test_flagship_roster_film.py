"""The roster reaches the Film that Remotion reads: entries, measure and each chapter's frames."""

import re
from pathlib import Path

import numpy as np

from clipnet.flagship.episode import frames
from clipnet.flagship.planner import LEADS, TAIL, build, film_object, prepare, stand_in_lines
from clipnet.flagship.roster import roster_object
from tests.film_helpers import RECIPES, mini
from tests.roster_fixtures import KINDS, roster_film_json

STANDIN_TS = Path(__file__).resolve().parents[1] / "video/src/kit/standin.ts"
SILENT = np.zeros(0, np.int16)


def rows(n: int) -> list[tuple[str, str]]:
    return [("", "")] * n


def timed(film: dict):
    return prepare(film, stand_in_lines(rows(film["lines"])))


def test_film_object_carries_the_roster_in_frames():
    film = roster_film_json()
    t = timed(film)
    obj = film_object(film, t, SILENT, 1000, kinds=KINDS)
    assert obj["roster"]["entries"] == film["roster"]["entries"]
    assert obj["roster"]["measure"] == film["roster"]["measure"]
    first = obj["roster"]["timeline"][0]
    assert first["id"] == "e1" and first["entry"][0] == frames(t.starts["x1"])
    assert first["fill"] == [frames(t.starts["b1"]), frames(t.starts["h1"])]
    assert first["handoff"] == [frames(t.starts["h1"]), frames(t.starts["x2"])]
    assert obj["roster"]["timeline"][-1]["handoff"] is None
    assert [s["id"] for s in obj["roster"]["timeline"]] == ["e1", "e2", "e3", "e4", "e5"]


def test_the_timeline_matches_the_scene_frames_of_the_film():
    film = roster_film_json()
    t = timed(film)
    obj = film_object(film, t, SILENT, 1000, kinds=KINDS)
    scene = {s["id"]: s for s in obj["scenes"]}
    for k, span in enumerate(obj["roster"]["timeline"], 1):
        assert span["entry"] == [scene[f"x{k}"]["start"], scene[f"x{k}"]["end"]]
        assert span["fill"] == [scene[f"b{k}"]["start"], scene[f"b{k}"]["end"]]


def test_a_film_without_roster_gets_no_roster_key():
    film = mini()
    t = timed(film)
    assert "roster" not in film_object(film, t, SILENT, 1000)
    assert "roster" not in film_object(film, t, SILENT, 1000, kinds=KINDS)


def test_roster_object_is_none_without_a_roster():
    film = mini()
    t = timed(film)
    assert roster_object(film, t.starts, t.end, KINDS) is None


def test_build_passes_the_kinds_through():
    film = roster_film_json()
    lines = stand_in_lines(rows(film["lines"]))
    built = build(film, lines, [], {}, RECIPES, SILENT, 1000, kinds=KINDS)
    assert built.ts["roster"]["timeline"][0]["id"] == "e1"
    assert "roster" not in build(mini(), stand_in_lines(rows(40)), [], {}, RECIPES, SILENT, 1000).ts


def _ts_table(name: str) -> dict[str, float]:
    text = STANDIN_TS.read_text(encoding="utf-8")
    m = re.search(rf"export const {name} = \{{([^}}]*)\}}", text)
    assert m, f"{name} not found in standin.ts"
    return {k: float(v) for k, v in re.findall(r"(\w+): ([0-9.]+)", m[1])}


def test_standin_leads_match_planner():
    assert _ts_table("LEADS") == LEADS


def test_standin_tail_matches_planner():
    m = re.search(r"export const TAIL = ([0-9.]+);", STANDIN_TS.read_text(encoding="utf-8"))
    assert m and float(m[1]) == TAIL
