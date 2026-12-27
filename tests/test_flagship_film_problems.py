"""The film data file: what film_problems and beat_problems report."""

import pytest

from clipnet.flagship.film import HOLD_SECONDS, HOLD_WORDS, beat_problems, film_problems
from tests.film_helpers import LINES, RECIPES, TYPES, edit, mini


def test_line_count_mismatch_refuses():
    assert film_problems(mini(lines=118), 119) == [
        "film.json was written for 118 narration lines, the recording has 119"
    ]
    film = mini(lines=118, two_setpieces=True, cue="L400")
    assert len(film_problems(film, 119)) == 1


def test_structure_problems():
    probs = film_problems(mini(two_setpieces=True, cue="L400"), 40, types=TYPES)
    assert any("exactly one set piece" in p for p in probs) and any("L400" in p for p in probs)
    assert film_problems(mini(two_setpieces=True), 40, types=TYPES, one_piece=False) == []


def test_scene_rules_each_name_the_scene():
    film = mini()
    film["scenes"][1].update(turn="wobble", type="mystery", line=0)
    film["scenes"][2]["id"] = "walk"
    del film["scenes"][1]["component"]
    probs = film_problems(film, 40, types=TYPES)
    assert "scene 'walk' has turn 'wobble' (slide, fade or cut)" in probs
    assert "scene 'walk' has type 'mystery', which is not a scene type" in probs
    assert "scene 'walk' starts at line 0, scene lines must rise from line 0" in probs
    assert "scene 'walk' repeats a scene id" in probs
    assert "a film has exactly one set piece scene, this one has 0" in probs
    assert film_problems(mini(), 40) == []  # types=None accepts any scene type


def test_first_scene_starts_at_line_zero_and_lines_rise():
    film = mini()
    film["scenes"][0]["line"] = 1
    film["scenes"][2]["line"] = 15
    probs = film_problems(film, 40, types=TYPES)
    assert "scene 'open' starts at line 1, scene lines must rise from line 0" in probs
    assert "scene 'close' starts at line 15, scene lines must rise from line 0" in probs


def test_setpiece_needs_a_component_and_scene_line_must_exist():
    film = mini()
    film["scenes"][1]["component"] = ""
    film["scenes"][2]["line"] = 40
    probs = film_problems(film, 40, types=TYPES)
    assert "scene 'walk' is a set piece with no component" in probs
    assert "scene 'close' starts at line '40', which is not one of the 40 lines" in probs


def test_required_keys_and_shape():
    film = mini()
    del film["composition"], film["scenes"]
    assert film_problems(film, 40) == ["film.json has no 'composition'", "film.json has no 'scenes'"]
    probs = film_problems(edit(shape="long"), 40, types=TYPES)
    assert probs == ["shape 'long' is not one of mini, floor, spotlight, shorts"]


def test_holds_rules_depend_on_the_shape():
    film = mini()
    film["holds"].pop()
    assert film_problems(film, 40, types=TYPES) == ["a floor film has exactly 3 holds, this one has 2"]


def test_each_hold_is_checked():
    film = mini()
    film["holds"][0].update(seconds=9, words="one two three four five")
    film["holds"][1]["at"] = "soon"
    probs = film_problems(film, 40, types=TYPES)
    assert f"hold 1 needs seconds from {HOLD_SECONDS[0]:.1f} to {HOLD_SECONDS[1]:.1f}" in probs
    assert f"hold 1 needs words, a string of at most {HOLD_WORDS} words" in probs
    assert "hold 2 needs a cue in 'at'" in probs


def test_sound_entries_need_to_and_count_together():
    film = mini()
    film["sounds"] = [
        {"at": "L1", "to": "L2", "cue": "tick", "gain": -9},
        {"at": "L1", "count": 4, "cue": "tick", "gain": -9},
        {"at": "L1", "cue": "tick"},
        {"at": "L1", "to": "L2", "count": 0, "cue": "tick", "gain": -9},
    ]
    assert film_problems(film, 40, types=TYPES) == [
        "sound 1 needs both 'to' and 'count' to spread, or neither",
        "sound 2 needs both 'to' and 'count' to spread, or neither",
        "sound 3 needs a cue name and a gain",
        "sound 4 needs a whole count from 1 to 1000",
    ]


def test_ambience_and_music_must_name_scenes():
    film = mini()
    film["ambience"][0]["to"] = "nowhere"
    film["music"] = [{"track": "x", "from": "open"}]
    probs = film_problems(film, 40, types=TYPES)
    assert "ambience 1 names scene 'nowhere' in 'to', which does not exist" in probs
    assert "music 1 has no 'to'" in probs and not any("'None'" in p for p in probs)


def test_a_span_may_end_at_the_end_of_the_film_but_not_start_there():
    film = mini()
    film["ambience"][0]["to"] = "end"
    film["music"] = [{"track": "x", "from": "close", "to": "end"}]
    assert film_problems(film, 40, types=TYPES) == []
    film["music"] = [{"track": "x", "from": "end", "to": "close"}]
    assert film_problems(film, 40, types=TYPES) == [
        "music 1 names scene 'end' in 'from', which does not exist"
    ]


def test_a_scene_may_not_be_called_end():
    film = mini()
    film["scenes"][2]["id"] = "end"
    film["music"][0]["to"] = "walk"
    assert film_problems(film, 40, types=TYPES) == [
        "scene 3 has the id 'end', which is reserved for the end of the film"
    ]


def test_shorts_count_and_teases():
    film = mini()
    film["shorts"]["hooks"]["S3"] = ["a", "b"]
    assert film_problems(film, 40, types=TYPES) == []
    film["shorts"]["hooks"]["S4"] = ["a", "b"]
    film["shorts"]["teases"] = {"S9": "L1", "S1": "later"}
    assert film_problems(film, 40, types=TYPES) == [
        "shorts has 4 hooks, a floor film needs 2-3",
        "shorts tease 'S9' has no hook",
        "shorts tease 'S1' needs a cue in 'S1'",
    ]


def test_cues_anywhere_must_name_a_line_and_look_alikes_are_reported():
    film = mini()
    film["captions"]["merges"] = [["L12+", "L3x", "L99", "L40", "L39", "L3 is fine", "Lunch"]]
    film["holds"][0]["at"] = "L12+"
    film["scenes"][2]["props"]["notes"][0]["at"] = "L41e"
    probs = film_problems(film, 40, types=TYPES)
    assert "captions: 'L12+' looks like a cue but is not one" in probs
    assert "captions: 'L3x' looks like a cue but is not one" in probs
    assert "captions has cue 'L99' for line 99, but the film has 40 lines" in probs
    assert "captions has cue 'L40' for line 40, but the film has 40 lines" in probs
    assert not any("'L39'" in p for p in probs)
    assert "hold 1: 'L12+' looks like a cue but is not one" in probs
    assert "scene 'close' has cue 'L41e' for line 41, but the film has 40 lines" in probs
    assert not any("L3 is fine" in p or "Lunch" in p for p in probs)


def test_a_beat_without_a_cue_is_a_problem():
    film = mini()
    film["scenes"][0]["props"] = {
        "a": {"beat": "note"},
        "b": {"beat": "note", "at": 4},
        "c": {"beat": "note", "at": "soon"},
    }
    assert film_problems(film, 40, types=TYPES) == [
        "scene 'open' beat 'note' needs a cue in 'at'",
        "scene 'open' beat 'note' needs a cue in 'at'",
        "scene 'open' beat 'note' needs a cue in 'at'",
    ]


def with_scene(**changes):
    film = mini()
    film["scenes"][0].update(changes)
    return film


BAD_FILMS = [
    None,
    [],
    {},
    "film",
    7,
    {**mini(), "brand": 1},
    {**mini(), "scenes": ["open"]},
    {**mini(), "scenes": "open"},
    {**mini(), "scenes": {}},
    {**mini(), "holds": {}},
    {**mini(), "sounds": {}},
    {**mini(), "shorts": []},
    with_scene(props=[]),
    with_scene(props="x"),
    with_scene(props=None),
]


@pytest.mark.parametrize("film", BAD_FILMS)
def test_no_json_value_makes_the_checks_raise(film):
    assert isinstance(film_problems(film, 40, types=TYPES), list)
    assert isinstance(beat_problems(film, RECIPES), list)
    assert isinstance(beat_problems(film, None), list)


def long_in_hold(s):
    film = mini()
    film["holds"][0]["at"] = s
    return film


def long_in_beat(s):
    film = mini()
    film["scenes"][0]["props"]["notes"][0]["at"] = s
    return film


def long_in_sound(s):
    film = mini()
    film["sounds"][0]["at"] = s
    return film


def long_in_caption(s):
    film = mini()
    film["captions"]["merges"] = [[s]]
    return film


@pytest.mark.parametrize("where", [long_in_hold, long_in_beat, long_in_sound, long_in_caption])
@pytest.mark.parametrize("text", ["L" + "9" * 5000, "L1+" + "9" * 400, "L1+0.12345", "L1+12345", "L123456"])
def test_over_long_cues_are_problems_and_never_exceptions(where, text):
    film = where(text)
    probs = film_problems(film, 40, types=TYPES, lines=LINES) + beat_problems(film, RECIPES, lines=LINES)
    assert any("looks like a cue but is not one" in p for p in probs), probs
    assert not any(len(p) > 400 for p in probs)


def test_awkward_shapes_inside_a_film_are_problems_not_crashes():
    film = mini()
    film["scenes"] = [
        {"id": "a", "type": ["x"], "line": 0, "turn": ["y"], "props": []},
        "text",
        {"id": ["a"], "line": 2.5},
    ]
    film["holds"] = ["h", {"at": ["L1"], "seconds": "long", "words": 4}, {"seconds": True}]
    film["sounds"] = [1, {"at": 3, "cue": 4, "gain": "loud", "count": True, "to": []}]
    film["ambience"] = {"kind": "fire"}
    film["music"] = [None]
    film["shorts"] = {"hooks": [], "teases": {}}
    film["captions"] = 5
    assert len(film_problems(film, 40, types=TYPES)) > 10
    film["shorts"] = {"hooks": {"S1": 1}, "teases": {"S1": ["L1"]}}
    film["scenes"][0]["props"] = {"x": [None, {"beat": "note", "at": None}]}
    assert film_problems(film, 40) and beat_problems(film, RECIPES) == []
