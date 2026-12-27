"""What the planner reports before it writes anything: structure first, timing second, all of it."""

from typing import Any

import pytest

from clipnet.flagship.planner import UNCHECKED, stand_in_lines
from clipnet.flagship.planner_check import check, problems
from tests.film_helpers import RECIPES
from tests.plan_film_helpers import COLD, LINES, WORDS, beat_of, film

UNSET = object()


def found(the_film=UNSET, lines=UNSET, cold=UNSET, words=UNSET, **kw) -> list[str]:
    return problems(film() if the_film is UNSET else the_film, LINES if lines is UNSET else lines, RECIPES,
                    COLD if cold is UNSET else cold, WORDS if words is UNSET else words, **kw)


def test_a_sound_recording_and_film_have_no_problems() -> None:
    assert found() == []


def test_the_film_checks_run_with_the_lines_so_an_end_before_a_start_is_found() -> None:
    the_film = film()
    the_film["sounds"].append({"at": "L5+4", "to": "L6", "count": 3, "cue": "tick", "gain": -9})
    assert "sound 3 ends before it starts: 'to' is earlier than 'at'" in found(the_film)


def test_a_beat_to_cue_before_its_at_cue_is_found_with_the_lines() -> None:
    the_film = film()
    the_film["scenes"][0]["props"]["notes"].append({"beat": "route", "at": "L5+4", "to": "L6"})
    assert any("earlier than its 'at' cue" in p for p in found(the_film))


def test_holds_outside_their_part_of_the_film_are_reported() -> None:
    the_film = film()
    the_film["holds"][0]["at"] = "L30"
    assert any(p.startswith("hold 1 is centred at") for p in found(the_film))


def test_problems_from_different_checks_come_together() -> None:
    the_film = film()
    the_film["holds"][0]["at"] = "L30"
    lines = [{**x, "beat": "intro"} for x in LINES]
    probs = found(the_film, lines)
    assert any(p.startswith("hold 1 is centred") for p in probs)
    assert "expected 2 to 3 segments, found 0" in probs


def test_a_segment_that_is_too_long_is_named() -> None:
    lines = [{**x, "beat": "s1" if 2 <= x["i"] <= 19 else x["beat"]} for x in LINES]
    assert "S1 is 53.5 s (35-50)" in found(lines=lines)


def test_every_segment_needs_a_hook_and_a_cold_line() -> None:
    the_film = film()
    del the_film["shorts"]["hooks"]["S2"]
    the_film["shorts"]["hooks"]["S3"] = ["x", "y"]
    assert "segment S2 has no hook in film.json" in found(the_film)
    assert "cold.json has no usable line for S2" in found(cold={"S1": COLD["S1"]})
    bad = {"S1": {"seconds": "long", "words": []}, "S2": COLD["S2"]}
    assert "cold.json has no usable line for S1" in found(cold=bad)


def test_a_tease_outside_its_short_is_a_problem_not_a_crash() -> None:
    the_film = film()
    the_film["shorts"]["teases"] = {"S1": "L30"}
    probs = found(the_film)
    assert len(probs) == 1 and probs[0].startswith("the Shorts cannot be built: S1 teaser at frame")


def test_caption_merges_must_be_pairs_of_heard_words_and_a_shown_word() -> None:
    the_film = film(captions={"merges": [[["binger"], "Binger"], [[], "x"], ["oops"], [["a"], ""], 4]})
    probs = found(the_film)
    assert [p.split(" must")[0] for p in probs] == ["caption merge 2", "caption merge 3", "caption merge 4",
                                                    "caption merge 5"]
    assert found(film(captions=[])) == ["captions must be an object"]
    assert found(film(captions={"merges": "x"})) == ["caption merges must be a list"]


def test_hooks_are_a_pair_of_texts_and_the_turn_is_a_known_one() -> None:
    the_film = film()
    the_film["shorts"]["hooks"]["S1"] = ["only one"]
    the_film["shorts"]["turn"] = "spin"
    the_film["shorts"]["settle"] = "slow"
    probs = found(the_film)
    assert "hook S1 must be [text, label], two strings" in probs
    assert "shorts turn 'spin' is not slide, fade or cut" in probs
    assert "shorts settle must be a number of seconds from 0 to 10" in probs


def test_lines_and_words_must_be_usable() -> None:
    assert found(lines=[]) == ["lines.json has no lines"]
    assert found(lines=[{"i": 0, "start": 0}]) == ["line 1 of lines.json needs a start and an end in seconds"]
    assert found(words=[{"w": "x"}]) == ["word 1 of words.json needs w, s and e"]
    assert found(words="no") == ["words.json must be a list of words"]


def test_a_scene_that_would_last_no_time_is_reported() -> None:
    the_film = film()
    the_film["scenes"][2]["line"] = 30
    lines = [{**x} for x in LINES]
    lines[30]["start"] = lines[15]["start"] - 1.0
    assert any("lasts no time" in p for p in found(the_film, lines))


def test_check_splits_structure_from_timing() -> None:
    the_film = film()
    the_film["holds"][0]["at"] = "L30"
    structure, timing = check(the_film, LINES, RECIPES, COLD, WORDS)
    assert structure == [] and any(p.startswith("hold 1 is centred") for p in timing)
    structure, timing = check(film(shape="nope"), LINES, RECIPES, COLD, WORDS)
    assert structure and timing == []


def test_stand_in_lines_are_three_seconds_each_back_to_back() -> None:
    rows = stand_in_lines([("intro", "a"), ("s1", "b")])
    assert rows == [{"i": 0, "start": 0.0, "end": 3.0, "beat": "intro", "text": "a"},
                    {"i": 1, "start": 3.0, "end": 6.0, "beat": "s1", "text": "b"}]


def test_stand_in_checking_leaves_timing_problems_for_the_recording() -> None:
    the_film = film()
    the_film["holds"][0]["at"] = "L30"
    rows = stand_in_lines([(beat_of(i), f"Line {i} of the story.") for i in range(40)])
    structure, timing = check(the_film, rows, RECIPES, {}, [], stand_in=True)
    assert structure == [] and any(p.startswith("hold 1 is centred") for p in timing)
    assert UNCHECKED == "unchecked until recorded:"


def test_stand_in_checking_still_fails_a_structure_problem() -> None:
    the_film = film()
    the_film["shorts"]["hooks"] = {"S1": ["a", "b"]}
    rows = stand_in_lines([(beat_of(i), f"Line {i}") for i in range(40)])
    structure, _ = check(the_film, rows, RECIPES, {}, [], stand_in=True)
    assert "shorts has 1 hooks, a floor film needs 2-3" in structure


def test_stand_in_lines_without_a_script_skip_the_segment_checks() -> None:
    rows = stand_in_lines([("", "")] * 40)
    structure, timing = check(film(), rows, RECIPES, {}, [], stand_in=True)
    assert structure == [] and not any("segments" in p for p in timing)


def test_the_one_set_piece_rule_can_be_turned_off() -> None:
    the_film = film()
    extra = {"id": "again", "type": "setpiece", "line": 36, "turn": "slide", "component": "A"}
    the_film["scenes"].append(extra)
    assert any("exactly one set piece" in p for p in found(the_film))
    assert not any("exactly one set piece" in p for p in found(the_film, one_piece=False))


@pytest.mark.parametrize("bad", [None, [], "x", 3])
def test_a_film_that_is_not_an_object_is_one_problem(bad: Any) -> None:
    assert found(bad) == ["film.json must be a JSON object"]
