"""Bad values in a film or its recipes are reported; a film with no problems never makes sounds() raise."""

import copy
import random

import pytest

from clipnet.flagship.film import beat_problems, film_problems, hold_spans, resolve, sounds
from tests.film_helpers import LINES, RECIPES, TYPES, mini, one_scene

NAN, INF = float("nan"), float("inf")
COUNT = "has a count that is not a whole number from 1 to 1000"
OVER = "has an 'over' that is not a number above 0"
GAIN = "has a gain that is not a finite number"
NO_COUNT = "has 'over' seconds but no count"
EARLY = "has a 'to' cue earlier than its 'at' cue"
RATE = "has no 'to' cue but its recipe spreads by rate"
NO_RATE = "has a 'to' cue but its recipe has no rate or count"
NO_OVER = "has a count but no 'over' seconds and no 'to' cue"
BAD_RECIPE = "is not a list of sounds with a cue, an offset and a gain"


def beat_probs(beat: dict, recipes: dict = RECIPES, lines: list[dict] | None = None) -> list[str]:
    return beat_problems(one_scene({"x": beat}), recipes, lines=lines)


@pytest.mark.parametrize("count", ["7", 0, -1, True, 2.5, 1001, None, [1], {"n": 1}])
def test_beat_count_must_be_a_whole_number_from_1_to_1000(count):
    assert beat_probs({"beat": "note", "at": "L1", "count": count}) == [f"scene 'a' beat 'note' {COUNT}"]


@pytest.mark.parametrize("over", ["0.8", 0, -1, NAN, INF, True, None, [1]])
def test_beat_over_must_be_a_number_above_zero(over):
    assert beat_probs({"beat": "note", "at": "L1", "over": over}) == [f"scene 'a' beat 'note' {OVER}"]


@pytest.mark.parametrize("gain", ["loud", None, NAN, INF, -INF, True, [1], 10**400])
def test_beat_gain_must_be_a_finite_number(gain):
    assert beat_probs({"beat": "stamp", "at": "L1", "gain": gain}) == [f"scene 'a' beat 'stamp' {GAIN}"]


def test_over_needs_a_count_of_its_own_or_the_recipes():
    assert beat_probs({"beat": "stamp", "at": "L1", "over": 1.0}) == [f"scene 'a' beat 'stamp' {NO_COUNT}"]
    assert beat_probs({"beat": "stamp", "at": "L1", "over": 1.0, "count": 3}) == []
    assert beat_probs({"beat": "note", "at": "L1", "over": 0.4}) == []  # the recipe's own count is 7


def test_count_without_over_or_to_is_a_problem():
    assert beat_probs({"beat": "stamp", "at": "L1", "count": 3}) == [f"scene 'a' beat 'stamp' {NO_OVER}"]
    assert beat_probs({"beat": "stamp", "at": "L1", "count": 3, "to": "L2"}) == []


def test_a_rate_recipe_needs_a_to_cue_or_a_count():
    assert beat_probs({"beat": "route", "at": "L2"}) == [f"scene 'a' beat 'route' {RATE}"]
    assert beat_probs({"beat": "route", "at": "L2", "count": 4, "over": 1.0}) == []
    assert beat_probs({"beat": "route", "at": "L2", "to": "L3"}) == []
    assert beat_probs({"beat": "stamp", "at": "L2", "to": "L3"}) == [f"scene 'a' beat 'stamp' {NO_RATE}"]


@pytest.mark.parametrize(("at", "to"), [("L4", "L3"), ("L4", "L4-1"), ("L4+2", "L4+1.5"), ("L4e", "L4e-0.1")])
def test_to_before_at_is_a_problem_even_without_the_lines(at, to):
    assert beat_probs({"beat": "route", "at": at, "to": to}) == [f"scene 'a' beat 'route' {EARLY}"]
    assert beat_probs({"beat": "route", "at": at, "to": to}, lines=LINES) == [
        f"scene 'a' beat 'route' {EARLY}"
    ]


def test_to_before_at_across_start_and_end_forms_needs_the_lines():
    beat = {"beat": "route", "at": "L4e", "to": "L4+1"}  # 14.5 s then 13.0 s
    assert beat_probs(beat) == []
    assert beat_probs(beat, lines=LINES) == [f"scene 'a' beat 'route' {EARLY}"]
    assert beat_probs({"beat": "route", "at": "L4e", "to": "L4+3"}, lines=LINES) == []
    assert beat_probs({"beat": "route", "at": "L4", "to": "L4"}, lines=LINES) == []


@pytest.mark.parametrize(
    "recipe",
    [
        {"offset": 0, "cue": "x", "gain": -1},
        [],
        [1],
        [{"cue": "x", "gain": -1}],
        [{"offset": "0", "cue": "x", "gain": -1}],
        [{"offset": INF, "cue": "x", "gain": -1}],
        [{"offset": 0, "cue": "x", "gain": NAN}],
        [{"offset": 0, "cue": 5, "gain": -1}],
        [{"offset": 0, "cue": "", "gain": -1}],
        [{"offset": 0, "cue": "x", "gain": -1, "count": "3"}],
        [{"offset": 0, "cue": "x", "gain": -1, "count": 3, "over": -1}],
        [{"offset": 0, "cue": "x", "gain": -1, "rate": 0}],
        [{"offset": 0, "cue": "x", "gain": -1, "rate": 5, "min": 0}],
        [{"offset": 0, "cue": "x", "gain": -1}, "second"],
        [{"offset": 0, "cue": "x", "gain": -1}, {"offset": 0, "cue": "y"}],
    ],
)
def test_a_used_recipe_must_be_a_list_of_complete_sounds(recipe):
    recipes = {"turn": [], "beats": {"note": recipe}}
    assert beat_probs({"beat": "note", "at": "L1"}, recipes) == [
        f"scene 'a' uses beat 'note', whose recipe {BAD_RECIPE}"
    ]


def test_recipes_themselves_are_checked():
    film = one_scene({})
    assert beat_problems(film, None) == ["recipes must be an object"]
    assert beat_problems(film, {"turn": {}, "beats": {}}) == [f"the turn recipe {BAD_RECIPE}"]
    assert beat_problems(film, {"turn": [{"cue": "x"}], "beats": {}}) == [f"the turn recipe {BAD_RECIPE}"]
    assert beat_problems(film, {"turn": [], "beats": []}) == ["recipes needs a 'beats' object"]
    assert beat_problems(film, {"beats": {}}) == []
    assert beat_problems(film, RECIPES) == []


def sound_probs(entry: dict, lines: list[dict] | None = None) -> list[str]:
    film = mini()
    film["sounds"] = [entry]
    return film_problems(film, 40, types=TYPES, lines=lines)


@pytest.mark.parametrize("gain", ["loud", None, NAN, INF, True])
def test_explicit_sound_gain_must_be_finite(gain):
    assert sound_probs({"at": "L1", "cue": "tick", "gain": gain}) == ["sound 1 needs a cue name and a gain"]


@pytest.mark.parametrize("count", ["9", 0, -2, True, 1.5, 1001, None])
def test_explicit_sound_count_must_be_a_whole_number_from_1_to_1000(count):
    entry = {"at": "L1", "to": "L2", "count": count, "cue": "tick", "gain": -9}
    assert sound_probs(entry) == ["sound 1 needs a whole count from 1 to 1000"]


def test_explicit_sound_to_must_not_be_before_at():
    entry = {"at": "L5", "to": "L4", "count": 3, "cue": "tick", "gain": -9}
    assert sound_probs(entry) == ["sound 1 ends before it starts: 'to' is earlier than 'at'"]
    undecidable = {**entry, "at": "L4e", "to": "L4+1"}
    assert sound_probs(undecidable) == []
    assert sound_probs(undecidable, lines=LINES) == [
        "sound 1 ends before it starts: 'to' is earlier than 'at'"
    ]
    assert sound_probs({**entry, "to": "L5"}, lines=LINES) == []


def test_the_checks_live_in_film_check_and_film_still_serves_them():
    from clipnet.flagship import film, film_check

    assert film.film_problems is film_check.film_problems
    assert film.beat_problems is film_check.beat_problems
    assert film.hold_problems is film_check.hold_problems


# --- the contract: no problems from film_problems and beat_problems means sounds() and resolve() do not raise


def check(film: object, recipes: object) -> list[str]:
    probs = film_problems(film, 40, types=TYPES, lines=LINES) + beat_problems(film, recipes, lines=LINES)
    if probs:
        return probs
    starts = {sc["id"]: 10.0 * i for i, sc in enumerate(film["scenes"])}
    sounds(film, LINES, recipes, starts)
    resolve(film, LINES, 0)
    hold_spans(film, LINES)
    return []


def notes(film: dict) -> list[dict]:
    return film["scenes"][0]["props"]["notes"]


def set_note(**kw: object):
    return lambda film, recipes: notes(film)[0].update(kw)


def set_stamp(**kw: object):
    return lambda film, recipes: notes(film)[1].update(kw)


def set_sound(i: int, **kw: object):
    return lambda film, recipes: film["sounds"][i].update(kw)


def set_recipe(kind: str, value: object):
    return lambda film, recipes: recipes["beats"].__setitem__(kind, value)


def add_beat(**beat: object):
    return lambda film, recipes: notes(film).append({"beat": "route", **beat})


CORRUPTIONS = {
    "count string": set_note(count="7"),
    "count zero with to": set_note(count=0, to="L9"),
    "count bool": set_note(count=True),
    "count float": set_note(count=2.5),
    "count null": set_note(count=None),
    "count nested list": set_note(count=[[1]]),
    "count huge": set_note(count=10**9),
    "over string": set_note(over="1"),
    "over zero": set_note(over=0),
    "over nan": set_note(over=NAN),
    "over inf": set_note(over=INF),
    "over without count": set_stamp(over=1.0),
    "gain string": set_note(gain="loud"),
    "gain null": set_note(gain=None),
    "gain nan": set_stamp(gain=NAN),
    "gain inf": set_stamp(gain=-INF),
    "to before at": set_note(to="L0"),
    "to not a cue": set_note(to="later"),
    "to a list": set_note(to=["L9"]),
    "to without count or rate": set_stamp(to="L9"),
    "at null": set_note(at=None),
    "at nested list": set_note(at=[["L1"]]),
    "rate beat without to": add_beat(at="L3"),
    "rate beat to before at": add_beat(at="L3", to="L2"),
    "recipe is a dict": set_recipe("note", {"offset": 0}),
    "recipe missing offset": set_recipe("stamp", [{"cue": "x", "gain": -1}]),
    "recipe offset infinite": set_recipe("stamp", [{"offset": INF, "cue": "x", "gain": -1}]),
    "recipe offset string": set_recipe("route", [{"offset": "0", "cue": "x", "gain": -1, "rate": 5}]),
    "recipe gain nan": set_recipe("note", [{"offset": 0, "cue": "x", "gain": NAN}]),
    "recipe cue number": set_recipe("note", [{"offset": 0, "cue": 5, "gain": -1}]),
    "recipe count string": set_recipe("note", [{"offset": 0, "cue": "x", "gain": -1, "count": "7"}]),
    "recipe rate string": set_recipe("route", [{"offset": 0, "cue": "x", "gain": -1, "rate": "5"}]),
    "recipe empty": set_recipe("stamp", []),
    "recipe null": set_recipe("stamp", None),
    "turn recipe dict": lambda film, recipes: recipes.__setitem__("turn", {}),
    "turn recipe incomplete": lambda film, recipes: recipes.__setitem__("turn", [{"cue": "x"}]),
    "sound gain nan": set_sound(0, gain=NAN),
    "sound count string": set_sound(1, count="9"),
    "sound count zero": set_sound(1, count=0),
    "sound to before at": set_sound(1, to="L2"),
    "sound at null": set_sound(0, at=None),
    "sound huge offset": set_sound(0, at="L1+9999"),
    "hold seconds nan": lambda film, recipes: film["holds"][0].update(seconds=NAN),
    "scene props null": lambda film, recipes: film["scenes"][0].update(props=None),
    "scene props list": lambda film, recipes: film["scenes"][0].update(props=[{"beat": "note", "at": "L1"}]),
    "scene id null": lambda film, recipes: film["scenes"][1].update(id=None),
    "brand cue out of range": lambda film, recipes: film.update(brand="L99999"),
}


@pytest.mark.parametrize("name", list(CORRUPTIONS))
def test_each_corruption_is_reported_or_harmless(name):
    film, recipes = mini(), copy.deepcopy(RECIPES)
    assert check(film, recipes) == []
    CORRUPTIONS[name](film, recipes)
    check(film, recipes)  # raises only if a bad value got through unreported


def test_only_harmless_corruptions_go_unreported():
    unreported = set()
    for name, make in CORRUPTIONS.items():
        film, recipes = mini(), copy.deepcopy(RECIPES)
        make(film, recipes)
        if not check(film, recipes):
            unreported.add(name)
    # the fixture uses no 'route' beat, so a broken route recipe is never used; L1+9999 is a legal cue
    assert unreported == {"recipe offset string", "recipe rate string", "sound huge offset"}


JUNK = [
    None,
    True,
    False,
    0,
    -1,
    1.5,
    10**400,
    NAN,
    INF,
    "",
    "x",
    "L1",
    "L99999",
    "L1+9999.999",
    "L5e-0.5",
    "L" + "9" * 400,
    [],
    {},
    [None],
    [[1]],
    {"beat": "note", "at": "L1"},
    {"beat": "route", "at": "L1"},
]


def paths(node: object, here: tuple = ()) -> list[tuple]:
    out = [here] if here else []
    if isinstance(node, dict):
        out += [p for k, v in node.items() for p in paths(v, (*here, k))]
    elif isinstance(node, list):
        out += [p for i, v in enumerate(node) for p in paths(v, (*here, i))]
    return out


def replace_at(tree: dict, path: tuple, value: object) -> None:
    for key in path[:-1]:
        tree = tree[key]
    tree[path[-1]] = value


def test_random_single_corruptions_never_slip_through():
    rng = random.Random(11)
    base = {"film": mini(), "recipes": RECIPES}
    every = paths(base)
    for _ in range(1500):
        tree = copy.deepcopy(base)
        path = rng.choice(every)
        replace_at(tree, path, copy.deepcopy(rng.choice(JUNK)))
        try:
            check(tree["film"], tree["recipes"])
        except Exception as err:  # noqa: BLE001 - the report names the corruption that slipped through
            pytest.fail(f"corruption at {path} slipped through: {type(err).__name__}: {err}")
