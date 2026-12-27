"""Roster chapter timing: the cold open, the verdict, and the holds on the scoreboard."""

from clipnet.flagship.planner import stand_in_lines
from clipnet.flagship.planner_check import check
from clipnet.flagship.roster import OPEN_MAX_S, VERDICT_MAX_S, chapters, timing_problems
from tests.film_helpers import RECIPES
from tests.roster_fixtures import KINDS, roster_film, roster_film_json

GRID_START, GRID_STEP = 90.0, 30.0
HOLDS_OK = [(95.0, 99.5), (275.0, 279.5), (455.0, 459.5)]     # on boards 1, 3 and 5


def starts_for(film: dict, first_entry_at: float = 30.0, last_board_end: float = 520.0) -> dict[str, float]:
    """Scene starts: the cold open at 0, the first entry at `first_entry_at`, every later roster scene on a
    fixed 30 s grid from 90 s, and the closing scene at `last_board_end`."""
    ids = [sc["id"] for sc in film["scenes"]]
    out = {ids[0]: 0.0, ids[1]: first_entry_at}
    out |= {sid: GRID_START + GRID_STEP * j for j, sid in enumerate(ids[2:-1])}
    return out | {ids[-1]: last_board_end}


def rows(n: int) -> list[tuple[str, str]]:
    return [("", "")] * n


def test_the_limits():
    assert (OPEN_MAX_S, VERDICT_MAX_S) == (45.0, 60.0)


def test_a_sound_roster_film_has_no_timing_problems():
    assert timing_problems(roster_film(5), starts_for(roster_film(5)), 560.0, 556.0, HOLDS_OK, KINDS) == []


def test_cold_open_over_45_seconds_is_a_problem():
    starts = starts_for(roster_film(5), first_entry_at=52.3)
    probs = timing_problems(roster_film(5), starts, 560.0, 556.0, HOLDS_OK, KINDS)
    assert "the cold open runs 52.3 s before the first entry; at most 45" in probs


def test_cold_open_of_exactly_45_seconds_passes():
    starts = starts_for(roster_film(5), first_entry_at=45.0)
    assert timing_problems(roster_film(5), starts, 560.0, 556.0, HOLDS_OK, KINDS) == []


def test_a_verdict_longer_than_a_minute_is_a_problem():
    starts = starts_for(roster_film(5), last_board_end=480.0)
    probs = timing_problems(roster_film(5), starts, 560.0, 556.0, HOLDS_OK, KINDS)
    assert "the verdict runs 76.0 s after the last scoreboard; at most 60" in probs


def test_a_last_board_that_ends_the_film_gives_no_verdict():
    film = roster_film(5)
    film["scenes"] = film["scenes"][:-1]
    starts = {k: v for k, v in starts_for(roster_film(5)).items() if k != "verdict"}
    assert timing_problems(film, starts, 560.0, 556.0, HOLDS_OK, KINDS) == []


def test_each_hold_falls_inside_a_board_scene():
    holds = [(95.0, 99.5), (300.0, 304.5), (455.0, 459.5)]     # the second lands in a hand-off
    probs = timing_problems(roster_film(5), starts_for(roster_film(5)), 560.0, 556.0, holds, KINDS)
    assert [p for p in probs if p.startswith("hold ")] == [
        "hold 2 (300.0-304.5 s) is not on a scoreboard scene: the board's filled state is the hold"]


def test_a_hold_that_runs_past_its_board_is_a_problem():
    holds = [(95.0, 99.5), (275.0, 279.5), (448.0, 452.5)]     # starts in the last chapter, ends on the board
    probs = timing_problems(roster_film(5), starts_for(roster_film(5)), 560.0, 556.0, holds, KINDS)
    assert any(p.startswith("hold 3 ") for p in probs)


def test_chapters_carry_entry_fill_and_handoff_spans():
    ch = chapters(roster_film(5), starts_for(roster_film(5)), 560.0, KINDS)
    assert [c.id for c in ch] == ["e1", "e2", "e3", "e4", "e5"]
    assert ch[-1].handoff is None and all(c.handoff for c in ch[:-1])
    assert all(c.entry[1] <= c.fill[0] for c in ch)
    assert ch[0].entry == (30.0, 90.0) and ch[0].fill == (90.0, 120.0) and ch[0].handoff == (120.0, 150.0)
    assert ch[-1].fill == (450.0, 520.0)


def test_the_last_scene_runs_to_the_end_of_the_film():
    film = roster_film(5)
    film["scenes"] = film["scenes"][:-1]
    starts = {k: v for k, v in starts_for(roster_film(5)).items() if k != "verdict"}
    assert chapters(film, starts, 560.0, KINDS)[-1].fill == (450.0, 560.0)


def test_a_film_without_roster_has_no_chapters_and_no_timing_problems():
    film = {k: v for k, v in roster_film(5).items() if k != "roster"}
    assert chapters(film, starts_for(film), 560.0, KINDS) == []
    assert timing_problems(film, starts_for(film), 560.0, 556.0, HOLDS_OK, KINDS) == []


def test_check_lists_roster_timing_as_unchecked_with_stand_in_lines():
    structure, timing = check(roster_film_json(), stand_in_lines(rows(120)), RECIPES, {}, [],
                              stand_in=True, kinds=KINDS)
    assert structure == [] and any("cold open" in p for p in timing)


def test_check_puts_roster_order_problems_in_the_structure():
    film = roster_film_json()
    film["scenes"][2]["props"]["fill"] = "e4"
    structure, timing = check(film, stand_in_lines(rows(120)), RECIPES, {}, [], stand_in=True, kinds=KINDS)
    assert any("'b1'" in p and "fills 'e4'" in p for p in structure)
    assert not any("cold open" in p for p in timing)


def test_check_without_kinds_reports_a_roster_film_whose_brand_has_none():
    structure, _ = check(roster_film_json(), stand_in_lines(rows(120)), RECIPES, {}, [], stand_in=True)
    assert "this film has a roster block, but its brand has no scenes/roster.json" in structure
