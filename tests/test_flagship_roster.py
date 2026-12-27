"""The roster block of a roster film and the order of its chapters."""

import pytest

from dataclasses import replace

from clipnet.flagship.roster import read_kinds, roster_problems
from tests.roster_fixtures import KINDS, roster_film


def test_a_well_formed_roster_film_has_no_problems():
    assert roster_problems(roster_film(5), KINDS) == []
    assert roster_problems(roster_film(6), KINDS) == []


def test_a_film_without_roster_and_without_roster_types_is_left_alone():
    film = {"shape": "floor", "scenes": [{"id": "a", "type": "sheet", "line": 0}]}
    assert roster_problems(film, KINDS) == [] and roster_problems(film, None) == []


def test_roster_types_without_a_roster_block_are_a_problem():
    film = roster_film(5)
    del film["roster"]
    assert any("has no roster block" in p for p in roster_problems(film, KINDS))


def test_a_roster_film_whose_brand_has_no_roster_json_is_a_problem():
    assert roster_problems(roster_film(5), None) == [
        "this film has a roster block, but its brand has no scenes/roster.json"]


def test_a_roster_block_that_is_not_an_object_is_one_problem():
    film = {**roster_film(5), "roster": ["e1"]}
    assert roster_problems(film, KINDS) == ["the roster block must be an object"]


@pytest.mark.parametrize("shape,n,ok", [("floor", 4, False), ("floor", 5, True), ("floor", 6, True),
                                        ("floor", 7, False), ("spotlight", 6, True), ("spotlight", 10, True),
                                        ("spotlight", 11, False), ("legacy", 5, False)])
def test_entry_count_follows_the_shape(shape, n, ok):
    film = {**roster_film(n), "shape": shape}
    assert (roster_problems(film, KINDS) == []) is ok


def test_a_legacy_roster_film_is_named():
    film = {**roster_film(5), "shape": "legacy"}
    assert "a roster film is floor or spotlight, this one is 'legacy'" in roster_problems(film, KINDS)


def test_entry_fields_are_checked():
    film = roster_film(5)
    film["roster"]["entries"][1] = {**film["roster"]["entries"][1], "id": "Bad Id", "year": 2101,
                                    "facts": ["only one"], "name": "x" * 41}
    probs = " | ".join(roster_problems(film, KINDS))
    for part in ("id 'Bad Id'", "year 2101", "2 or 3 facts", "41 characters"):
        assert part in probs


BC_KINDS = replace(KINDS, bc=True)


@pytest.mark.parametrize("year", [1, 128, 1884, 1900, 1935, 2100])
def test_a_year_from_1_to_2100_is_allowed(year):
    film = roster_film(5)
    film["roster"]["entries"][2]["year"] = year
    assert roster_problems(film, KINDS) == []


@pytest.mark.parametrize("year", [-4001, -5000, 0, 2101, 1.5, True, "1935", None])
def test_a_year_outside_4000_bc_to_2100_or_zero_is_named(year):
    film = roster_film(5)
    film["roster"]["entries"][2]["year"] = year
    probs = roster_problems(film, KINDS)
    assert any("entry 3 ('e3')" in p and "not a whole year from -4000 to 2100, never 0" in p for p in probs)


@pytest.mark.parametrize("field,value,needle", [
    ("score", -1, "score"), ("score", float("nan"), "score"), ("score", True, "score"),
    ("year", 2000.5, "year"), ("facts", ["ok", "x" * 41], "fact"), ("twist", "yes", "twist"),
    ("extra", [], "extra"), ("name", "", "name"),
])
def test_bad_entry_values_name_the_entry(field, value, needle):
    film = roster_film(5)
    film["roster"]["entries"][0][field] = value
    probs = roster_problems(film, KINDS)
    assert any("entry 1 ('e1')" in p and needle in p for p in probs)


def test_entry_ids_are_unique():
    film = roster_film(5)
    film["roster"]["entries"][1]["id"] = "e1"
    assert any("repeats the id 'e1'" in p for p in roster_problems(film, KINDS))


@pytest.mark.parametrize("measure,needle", [
    ({"unit": "years", "better": "more"}, "measure needs a name"),
    ({"name": "x" * 25, "unit": "years", "better": "more"}, "measure name"),
    ({"name": "late", "unit": "x" * 13, "better": "more"}, "unit"),
    ({"name": "late", "unit": "years", "better": "higher"}, "better"),
    ({"name": "late", "unit": "years", "better": "more", "yardstick": {"name": "Y"}}, "yardstick"),
    ("late", "measure must be an object"),
])
def test_the_measure_is_checked(measure, needle):
    film = roster_film(5)
    film["roster"]["measure"] = measure
    assert any(needle in p for p in roster_problems(film, KINDS))


def test_ladder_runs_from_weakest_to_strongest_and_only_the_last_may_be_the_twist():
    film = roster_film(5)
    film["roster"]["entries"][2]["score"] = 0            # breaks the ladder for better = "more"
    assert any("ladder" in p and "entry 3" in p for p in roster_problems(film, KINDS))
    film = roster_film(5)
    film["roster"]["entries"][-1] |= {"score": 0, "twist": True}
    assert roster_problems(film, KINDS) == []
    film = roster_film(5)
    film["roster"]["entries"][1]["twist"] = True
    assert any("only the last entry" in p for p in roster_problems(film, KINDS))


def test_a_ladder_where_less_is_better_runs_downward():
    film = roster_film(5)
    film["roster"]["measure"]["better"] = "less"
    assert any("ladder" in p for p in roster_problems(film, KINDS))
    for k, e in enumerate(film["roster"]["entries"]):
        e["score"] = 10 - k
    assert roster_problems(film, KINDS) == []


def test_scene_order_problems_name_scene_and_entry():
    film = roster_film(5)
    s = film["scenes"]
    s[4], s[7] = s[7], s[4]                              # entry 3's chapter before entry 2's
    film["scenes"][2]["props"]["fill"] = "e4"            # a board filling the wrong entry
    film["scenes"].append({"id": "late", "type": "carousel", "line": 999,
                           "props": {"from": "e5", "to": "e1", "at": "L999"}})
    probs = roster_problems(film, KINDS)
    assert any("e3" in p and "before" in p for p in probs)
    assert any("'b1'" in p and "fills 'e4'" in p for p in probs)
    assert any("'late'" in p and "after the last board" in p for p in probs)


def test_a_missing_board_and_a_missing_hand_off_are_named():
    film = roster_film(5)
    film["scenes"] = [sc for sc in film["scenes"] if sc["id"] not in ("b3", "h4")]
    probs = roster_problems(film, KINDS)
    assert any("'e3'" in p and "no scoreboard" in p for p in probs)
    assert any("'e5'" in p and "no hand-off" in p for p in probs)


def test_a_hand_off_to_the_wrong_entry_is_named():
    film = roster_film(5)
    film["scenes"][3]["props"]["to"] = "e3"
    assert any("'h1'" in p and "'e2'" in p for p in roster_problems(film, KINDS))


def test_a_scene_naming_an_unknown_entry_is_named():
    film = roster_film(5)
    film["scenes"][1]["props"]["entry"] = "zz"
    assert any("'x1'" in p and "'zz'" in p and "not in the roster" in p for p in roster_problems(film, KINDS))


def test_a_roster_scene_without_its_entry_key_is_named():
    film = roster_film(5)
    del film["scenes"][2]["props"]
    assert any("'b1'" in p and "'fill'" in p for p in roster_problems(film, KINDS))


def test_the_cold_open_is_the_first_scene_and_there_is_one():
    film = roster_film(5)
    film["scenes"].insert(1, {**film["scenes"][0], "id": "open2"})
    assert any("one cold open" in p for p in roster_problems(film, KINDS))
    film = roster_film(5)
    s = film["scenes"]
    s[0], s[1] = s[1], s[0]
    assert any("'open'" in p and "first scene" in p for p in roster_problems(film, KINDS))


def test_junk_scenes_do_not_raise():
    film = roster_film(5)
    film["scenes"] += [None, 3, {"id": "y", "type": "exhibit", "props": "x"}]
    assert roster_problems(film, KINDS)
    assert roster_problems({**roster_film(5), "scenes": "nope"}, KINDS) == []   # film_problems names it


def test_read_kinds_refuses_duplicates_and_extra_keys(tmp_path):
    (tmp_path / "scenes").mkdir()
    (tmp_path / "scenes/roster.json").write_text('{"open":"a","entry":"a","board":"b","handoff":"c"}')
    kinds, why = read_kinds(tmp_path)
    assert kinds is None and "four different" in why
    (tmp_path / "scenes/roster.json").write_text('{"open":"a","entry":"d","board":"b","handoff":"c","x":"e"}')
    assert read_kinds(tmp_path)[0] is None


def test_read_kinds_reads_a_good_file_and_leaves_a_missing_one_alone(tmp_path):
    assert read_kinds(tmp_path) == (None, None)
    (tmp_path / "scenes").mkdir()
    (tmp_path / "scenes/roster.json").write_text(
        '{"open":"welcome","entry":"exhibit","board":"wait-board","handoff":"carousel"}')
    assert read_kinds(tmp_path) == (KINDS, None)
    assert KINDS.types() == frozenset({"welcome", "exhibit", "wait-board", "carousel"})


def test_read_kinds_reads_the_bc_flag_and_defaults_it_off(tmp_path):
    (tmp_path / "scenes").mkdir()
    good = '{"open":"welcome","entry":"exhibit","board":"wait-board","handoff":"carousel"'
    (tmp_path / "scenes/roster.json").write_text(good + "}")
    assert read_kinds(tmp_path)[0].bc is False
    (tmp_path / "scenes/roster.json").write_text(good + ',"bc":true}')
    assert read_kinds(tmp_path) == (BC_KINDS, None)
    (tmp_path / "scenes/roster.json").write_text(good + ',"bc":false}')
    assert read_kinds(tmp_path) == (KINDS, None)


@pytest.mark.parametrize("bad", ['"yes"', "1", "null"])
def test_read_kinds_refuses_a_bc_flag_that_is_not_true_or_false(tmp_path, bad):
    (tmp_path / "scenes").mkdir()
    (tmp_path / "scenes/roster.json").write_text(
        '{"open":"welcome","entry":"exhibit","board":"wait-board","handoff":"carousel","bc":' + bad + "}")
    kinds, why = read_kinds(tmp_path)
    assert kinds is None and "bc" in why


def test_read_kinds_names_a_file_that_is_not_json(tmp_path):
    (tmp_path / "scenes").mkdir()
    (tmp_path / "scenes/roster.json").write_text("{nope")
    kinds, why = read_kinds(tmp_path)
    assert kinds is None and "scenes/roster.json" in why


def _with_second_board(n: int, eid: str) -> dict:
    film = roster_film(n)
    at = next(i for i, s in enumerate(film["scenes"]) if s["id"] == "verdict")
    back = {"id": "back", "type": KINDS.board, "props": {"fill": eid}, "line": film["scenes"][at]["line"], "turn": "slide"}
    later = [{**s, "line": s["line"] + 1} for s in film["scenes"][at:]]
    return {**film, "scenes": [*film["scenes"][:at], back, *later]}


def test_the_last_entrys_board_may_come_back_once_and_no_other_may():
    assert not [p for p in roster_problems(_with_second_board(5, "e5"), KINDS) if "scoreboard scenes" in p]
    assert [p for p in roster_problems(_with_second_board(5, "e4"), KINDS) if "2 scoreboard scenes" in p]
