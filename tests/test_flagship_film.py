"""The film data file: cues, beats, sounds and holds."""

import copy

import pytest

from clipnet.flagship.episode import frames
from clipnet.flagship.film import (
    CUE,
    HOLD_SECONDS,
    HOLD_WORDS,
    WINDOWS,
    beat_problems,
    beats,
    cue_seconds,
    film_problems,
    hold_problems,
    hold_spans,
    resolve,
    sounds,
)
from tests.film_helpers import LINES, RECIPES, TYPES, many, mini, one_scene, s


def test_cue_forms():
    assert (
        cue_seconds("L12+0.4", LINES) == 36.4
        and cue_seconds("L20e+1", LINES) == 63.5
        and cue_seconds("L3-0.2", LINES) == 8.8
    )
    assert cue_seconds("L4", LINES) == 12.0 and cue_seconds("L4e", LINES) == 14.5


LONG = ["L" + "9" * 5000, "L1+" + "9" * 400, "L1+0.12345", "L123456", "L1+12345", "L1+1.", "L1+.5", "L\u0663"]


@pytest.mark.parametrize(
    "ref", ["L12+", "L3x", "12", "l3", "L3 +1", "L3+1.2.3", "L-1", "", "L3\n", None, 3, *LONG]
)
def test_cue_seconds_refuses_what_is_not_a_cue(ref):
    with pytest.raises(ValueError, match="is not a cue"):
        cue_seconds(ref, LINES)


def test_cue_seconds_refuses_a_line_outside_the_recording():
    with pytest.raises(ValueError, match="L40"):
        cue_seconds("L40", LINES)


def test_cue_pattern_matches_whole_cues_only():
    assert CUE.match("L20e+1") and not CUE.match("L20e+1 and more") and not CUE.match("L2,5")


def test_cue_pattern_is_bounded():
    for ok in ["L99999", "L1+9999", "L1-9999.999", "L12345e+0.1", "L0"]:
        assert CUE.match(ok), ok
    for bad in LONG:
        assert not CUE.match(bad), bad


def test_cue_seconds_is_one_float_addition_without_rounding():
    lines = [{"i": 0, "start": 0.1, "end": 2.2}]
    assert cue_seconds("L0", lines) == 0.1 and cue_seconds("L0e", lines) == 2.2
    assert cue_seconds("L0+0.2", lines) == 0.1 + 0.2 != round(0.1 + 0.2, 3)
    assert cue_seconds("L0e-0.05", lines) == 2.2 - 0.05


def test_resolve_counts_frames_from_the_scene_and_leaves_other_strings():
    props = {"notes": [{"text": "L3 is not a cue here", "at": "L12+0.4"}], "clip": {"from": 12.5}}
    out = resolve(props, LINES, start_frame=900)
    assert out == {"notes": [{"text": "L3 is not a cue here", "at": 192}], "clip": {"from": 12.5}}
    assert props["notes"][0]["at"] == "L12+0.4"


def test_resolve_keeps_numbers_keys_and_the_input_intact():
    props = {"L3": ["L12", {"n": 4, "ok": True, "none": None, "word": "Lunch"}], "x": "L3x"}
    before = copy.deepcopy(props)
    assert resolve(props, LINES, 0) == {
        "L3": [1080, {"n": 4, "ok": True, "none": None, "word": "Lunch"}],
        "x": "L3x",
    }
    assert props == before


def test_resolve_is_integer_arithmetic_so_start_plus_result_is_the_cues_own_frame():
    lines = [{"i": 0, "start": 104.25, "end": 106.0}]  # 104.25 + 0.0 is 3127.5 frames: a half-frame cue
    for start_frame in (0, 2840, 3127, 3200):
        assert start_frame + resolve("L0", lines, start_frame) == frames(104.25) == 3128


@pytest.mark.parametrize("bad", [30.0, True, False, None, "900", 1e3])
def test_resolve_wants_an_int_start_frame(bad):
    with pytest.raises(TypeError, match="start_frame must be an int"):
        resolve({"at": "L1"}, LINES, bad)


def test_beats_walk_depth_first_in_document_order():
    props = {
        "a": [
            {"beat": "note", "at": "L1", "inner": {"beat": "pin", "at": "L2"}},
            {"beat": "stamp", "at": "L3"},
        ],
        "b": {"beat": "route", "at": "L4"},
        "skip": {"beat": "x"},
        "also": {"at": "L5"},
        "num": {"beat": 3, "at": "L6"},
    }
    assert beats(props) == [("note", "L1"), ("pin", "L2"), ("stamp", "L3"), ("route", "L4")]
    assert beats(None) == [] and beats("L1") == []


def test_every_beat_makes_its_recipe():
    film = {
        "scenes": [
            {"id": "a", "line": 0, "turn": "cut", "props": {"notes": [{"beat": "stamp", "at": "L2+1"}]}}
        ],
        "sounds": [],
    }
    got = sounds(
        film,
        LINES,
        {
            "turn": [],
            "beats": {
                "stamp": [
                    {"offset": 0, "cue": "whoosh", "gain": -20},
                    {"offset": 0.2, "cue": "impact", "gain": -10},
                ]
            },
        },
        {"a": 0.0},
    )
    assert got == [{"at": 210, "cue": "whoosh", "gain": -20}, {"at": 216, "cue": "impact", "gain": -10}]


def test_sounds_reproduce_the_old_planners_arithmetic():
    props = {
        "notes": [{"beat": "note", "at": "L5+1.6"}],
        "route": {"beat": "route", "at": "L7+0.5", "to": "L8+1"},
        "short route": {"beat": "route", "at": "L1", "to": "L1+0.4"},
    }
    film = {
        "scenes": [{"id": "a", "line": 0, "turn": "cut", "props": props}],
        "sounds": [{"at": "L2+1.6", "to": "L2+2.9", "count": 9, "cue": "tick", "gain": -22}],
    }
    got = sounds(film, LINES, {"turn": [], "beats": RECIPES["beats"]}, {"a": 0.0})
    a, b = s(7, 0.5), s(8, 1.0)
    expected = (
        [(f, "swipe", -23) for f in many(s(5, 1.6), s(5, 1.6) + 0.8, 7)]
        + [(f, "tick", -23) for f in many(a, b, max(4, int((b - a) * 5)))]
        + [(f, "tick", -23) for f in many(s(1), s(1, 0.4), max(4, int(0.4 * 5)))]
        + [(f, "tick", -22) for f in many(s(2, 1.6), s(2, 2.9), 9)]
    )
    assert len(got) == 7 + 17 + 4 + 9
    assert [(x["at"], x["cue"], x["gain"]) for x in got] == sorted(expected, key=lambda t: t[0])


def test_beat_overrides_change_only_the_first_sound():
    film = one_scene({"x": {"beat": "stamp", "at": "L2", "gain": -5, "count": 3, "over": 1.0}})
    got = sounds(film, LINES, RECIPES | {"turn": []}, {"a": 0.0})
    assert [(x["at"], x["cue"], x["gain"]) for x in got] == [
        (frames(6.0), "whoosh", -5),
        (frames(6.2), "impact", -10),
        (frames(6.5), "whoosh", -5),
        (frames(7.0), "whoosh", -5),
    ]


def test_beat_over_and_to_override_the_recipe():
    film = one_scene(
        {
            "x": {"beat": "note", "at": "L2", "over": 0.4, "count": 3},
            "y": {"beat": "note", "at": "L4", "to": "L4+1"},
        }
    )
    got = sounds(film, LINES, RECIPES | {"turn": []}, {"a": 0.0})
    assert [x["at"] for x in got] == sorted(many(6.0, 6.4, 3) + many(12.0, 13.0, 7))


def test_scene_turns_use_the_recipe_for_every_scene_but_the_first():
    film = {
        "scenes": [
            {"id": "a", "line": 0, "turn": "cut"},
            {"id": "b", "line": 3, "turn": "slide"},
            {"id": "c", "line": 6, "turn": "fade"},
        ],
        "sounds": [],
    }
    got = sounds(film, LINES, {"turn": RECIPES["turn"], "beats": {}}, {"a": 0.0, "b": 8.0, "c": 17.0})
    assert got == [
        {"at": frames(8.0 - 0.05), "cue": "swipe", "gain": -12},
        {"at": frames(8.5), "cue": "impact", "gain": -19},
        {"at": frames(17.0 - 0.05), "cue": "swipe", "gain": -12},
        {"at": frames(17.5), "cue": "impact", "gain": -19},
    ]


def test_sounds_sort_by_frame_stably_and_drop_negative_frames():
    film = {
        "scenes": [
            {"id": "a", "line": 0, "turn": "cut", "props": {"x": {"beat": "stamp", "at": "L1"}}},
            {"id": "b", "line": 2, "turn": "cut"},
        ],
        "sounds": [
            {"at": "L0-1", "cue": "early", "gain": -1},
            {"at": "L1", "cue": "tie1", "gain": -2},
            {"at": "L1", "cue": "tie2", "gain": -3},
            {"at": "L0", "cue": "first", "gain": -4},
        ],
    }
    got = sounds(
        film,
        LINES,
        {"turn": [{"offset": 3.0, "cue": "turn", "gain": -9}], "beats": RECIPES["beats"]},
        {"a": 0.0, "b": 0.0},
    )
    assert [x["cue"] for x in got] == ["first", "turn", "whoosh", "tie1", "tie2", "impact"]
    assert [x["at"] for x in got] == sorted(x["at"] for x in got)
    assert all(x["at"] >= 0 for x in got)


def test_sounds_refuse_a_beat_without_a_recipe_or_a_to_without_a_count():
    with pytest.raises(ValueError, match="beat 'sparkle'"):
        sounds(
            one_scene({"x": {"beat": "sparkle", "at": "L1"}}), LINES, {"turn": [], "beats": {}}, {"a": 0.0}
        )
    with pytest.raises(ValueError, match="no rate or count"):
        sounds(one_scene({"x": {"beat": "stamp", "at": "L1", "to": "L2"}}), LINES, RECIPES, {"a": 0.0})


def test_fixture_is_sound():
    film = mini()
    assert film_problems(film, 40, types=TYPES) == []
    assert beat_problems(film, RECIPES) == []
    assert (
        hold_problems(hold_spans(film, LINES), [h["words"] for h in film["holds"]], LINES[-1]["end"] + 3.6)
        == []
    )
    assert len(sounds(film, LINES, RECIPES, {"open": 0.0, "walk": 46.0, "close": 91.0})) > 20


def test_unknown_beat_kind_is_a_problem_not_silence():
    film = mini()
    film["scenes"][0]["props"] = {"x": {"beat": "sparkle", "at": "L1"}}
    assert "beat 'sparkle'" in "; ".join(
        film_problems(film, 40, types=TYPES) + beat_problems(film, {"beats": {}})
    )
    assert beat_problems(film, {"beats": {}}) == [
        "scene 'open' uses beat 'sparkle', which has no recipe",
        "scene 'close' uses beat 'stamp', which has no recipe",
    ]


def test_beat_problems_name_overrides_the_recipe_cannot_honour():
    props = {
        "a": {"beat": "stamp", "at": "L1", "to": "L2"},
        "b": {"beat": "stamp", "at": "L1", "count": 3},
        "c": {"beat": "stamp", "at": "L1", "to": "L2", "count": 3},
        "d": {"beat": "route", "at": "L1", "to": "nope"},
    }
    film = one_scene(props)
    assert beat_problems(film, RECIPES) == [
        "scene 'a' beat 'stamp' has a 'to' cue but its recipe has no rate or count",
        "scene 'a' beat 'stamp' has a count but no 'over' seconds and no 'to' cue",
        "scene 'a' beat 'route' needs a cue in 'to'",
    ]


def test_hold_spans_and_hold_problems():
    film = mini()
    assert hold_spans(film, LINES) == [(27.5, 32.0), (60.5, 65.0), (102.5, 107.0)]
    assert hold_spans({}, LINES) == []


def test_holds_must_fall_in_their_thirds():
    assert hold_problems([(110.0, 114.5), (250.0, 254.5), (430.0, 434.5)], ["a b", "c", "d e f"], 520.0) == []
    assert hold_problems([(10.0, 14.5), (250.0, 254.5), (430.0, 434.5)], ["a", "b", "c d e f g"], 520.0) == [
        "hold 1 is centred at 2% of the film (20-28%)",
        "hold 3 has 5 words (max 4)",
    ]


def test_hold_problems_length_overlap_and_count():
    spans = [(110.0, 113.0), (250.0, 256.0), (430.0, 434.5)]
    assert hold_problems(spans, ["a", "b", "c"], 520.0) == [
        "hold 1 lasts 3.0 s (4.0-5.5)",
        "hold 2 lasts 6.0 s (4.0-5.5)",
    ]
    wide = [(120.0, 124.5), (123.0, 127.5), (430.0, 434.5)]
    assert hold_problems(wide, ["a", "b", "c"], 520.0) == [
        "hold 2 is centred at 24% of the film (44-60%)",
        "holds 1 and 2 overlap or are out of order",
    ]
    out_of_order = [(250.0, 254.5), (110.0, 114.5), (430.0, 434.5)]
    assert "holds 1 and 2 overlap or are out of order" in hold_problems(out_of_order, ["a", "b", "c"], 520.0)
    assert hold_problems([(110.0, 114.5)], ["a"], 520.0) == [
        "a film needs 3 holds with their words, found 1 holds and 1 word lists"
    ]
    assert hold_problems([], [], 520.0) == [
        "a film needs 3 holds with their words, found 0 holds and 0 word lists"
    ]
    edge = [(110.0, 114.0), (250.0, 255.5), (430.0, 434.5)]
    assert hold_problems(edge, ["a", "b", "c"], 520.0) == []  # both ends of the length range are allowed


def test_constants():
    assert (
        WINDOWS == ((0.20, 0.28), (0.44, 0.60), (0.80, 0.90))
        and HOLD_SECONDS == (4.0, 5.5)
        and HOLD_WORDS == 4
    )


def test_a_film_may_set_its_own_turn_sounds():
    scenes = [{"id": "a", "line": 0, "turn": "cut"}, {"id": "b", "line": 2, "turn": "cut"}]
    recipes = {"turn": [{"offset": 0.0, "cue": "swipe", "gain": -12}], "beats": RECIPES["beats"]}
    starts = {"a": 0.0, "b": 2.0}
    assert [x["cue"] for x in sounds({"scenes": scenes}, LINES, recipes, starts)] == ["swipe"]
    assert sounds({"scenes": scenes, "turn": []}, LINES, recipes, starts) == []
