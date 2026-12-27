"""The layout check on small made-up films: one sheet scene, a camera that stands still unless a test moves it."""
import copy
import importlib.util
from pathlib import Path

import pytest

from clipnet.flagship.film_layout import (
    camera_at,
    cue_seconds,
    host_box,
    layout_problems,
    piece_box,
    scenes_in_shorts,
)
from tests.plan_film_helpers import BRAND, EP, write_tree

CLI = Path(__file__).resolve().parents[1] / "tools" / "flagship" / "plan_film.py"

VIEW = {"W": -85.3, "S": 41.0, "E": -82.7, "N": 42.3}


def _lines(short_from: int | None = None) -> list[dict]:
    rows = [{"start": 10.0 * i, "end": 10.0 * i + 8.0, "beat": "story"} for i in range(4)]
    if short_from is not None:
        for row in rows[short_from:]:
            row["beat"] = "s1"
    return rows


def _slip(text: str, x: float, y: float, at: str = "L1+1.0", **extra) -> dict:
    return {"kind": "slip", "text": text, "pos": {"x": x, "y": y}, "at": at, "size": 34, **extra}


def _film(layers: list[dict], host: dict | None = None, zoom: float = 0.9, tall: float = 0.9) -> dict:
    cam = [{"at": "L1-0.7", "pos": {"x": 1600, "y": 1000}, "zoom": zoom, "tallZoom": tall},
           {"at": "L3e", "pos": {"x": 1600, "y": 1000}, "zoom": zoom, "tallZoom": tall}]
    props = {"view": VIEW, "cam": cam, "layers": layers}
    if host:
        props["host"] = host
    return {"scenes": [{"id": "open", "type": "paper-list", "line": 0, "turn": "cut", "props": {}},
                       {"id": "map", "type": "sheet", "line": 1, "turn": "slide", "props": props}]}


def test_a_film_with_one_slip_in_the_middle_has_no_findings():
    assert layout_problems(_film([_slip("OHIO: $300,000", 1600, 1000)]), _lines()) == []


def test_two_slips_on_the_same_spot_are_reported_as_overlapping():
    film = _film([_slip("OHIO: $300,000", 1600, 1000), _slip("MICHIGAN: $315,000", 1620, 1010)])

    found = layout_problems(film, _lines())

    assert len(found) == 1
    assert "overlaps" in found[0] and "OHIO" in found[0] and "MICHIGAN" in found[0]


def test_pieces_that_are_never_on_the_sheet_together_do_not_overlap():
    first = _slip("OHIO: $300,000", 1600, 1000, until="L1+4.0")
    second = _slip("MICHIGAN: $315,000", 1620, 1010, at="L2+1.0")

    assert layout_problems(_film([first, second]), _lines()) == []


def test_a_figure_and_the_slip_that_names_it_may_touch():
    figure = {"kind": "cutout", "figure": "gent", "pos": {"x": 1600, "y": 1000}, "height": 250, "at": "L1+1.0"}

    assert layout_problems(_film([figure, _slip("OHIO", 1600, 990)]), _lines()) == []


def test_a_piece_past_the_side_of_the_wide_frame_is_reported():
    found = layout_problems(_film([_slip("OHIO COUNTS 10,000 VOLUNTEERS", 2600, 1000)]), _lines())

    assert any("outside the sharp frame" in line for line in found)
    assert any("cut by the side of the frame" in line for line in found)


def test_a_piece_in_the_blurred_band_at_the_bottom_is_reported():
    found = layout_problems(_film([_slip("OHIO", 1600, 1420)]), _lines())

    assert len(found) == 1 and "outside the sharp frame" in found[0]


def test_a_piece_that_fits_the_wide_frame_but_not_the_phone_window_is_reported_only_in_a_short_scene():
    film = _film([_slip("OHIO COUNTS 10,000 VOLUNTEERS", 2250, 1000)])

    assert layout_problems(film, _lines()) == []
    found = layout_problems(film, _lines(short_from=1))
    assert len(found) == 1 and "in the Short: outside the window" in found[0]


def test_a_lower_tall_zoom_brings_the_piece_back_into_the_phone_window():
    film = _film([_slip("OHIO COUNTS 10,000 VOLUNTEERS", 2250, 1000)], tall=0.45)

    assert layout_problems(film, _lines(short_from=1)) == []


def test_a_piece_landing_after_its_scene_is_reported():
    film = _film([_slip("OHIO", 1600, 1000, at="L3e+9.0")])

    assert any("after the scene has gone" in line for line in layout_problems(film, _lines()))


def test_camera_keys_that_do_not_rise_are_reported():
    film = _film([_slip("OHIO", 1600, 1000)])
    film["scenes"][1]["props"]["cam"][1]["at"] = "L1-0.7"

    assert any("camera keys not rising" in line for line in layout_problems(film, _lines()))


def test_a_label_under_the_host_is_reported_in_the_film():
    host = {"at": "L1+2.0", "until": "L2e", "x": 330, "y": 1010}
    under = _slip("OHIO", 1600 + (330 - 960) / 0.9, 1000 + (800 - 540) / 0.9)

    found = layout_problems(_film([under], host=host), _lines())

    assert len(found) == 1 and "behind the host in the film" in found[0]


def test_the_host_is_pulled_to_the_middle_in_a_short_so_he_covers_other_pieces_there():
    host = {"at": "L1+2.0", "until": "L2e", "x": 330, "y": 1010}
    tall_x = 960 + (330 - 960) * 0.54
    under_in_short = _slip("OHIO", 1600 + (tall_x - 960) / 0.9, 1000 + (800 - 540) / 0.9)
    film = _film([under_in_short], host=host)

    assert layout_problems(film, _lines()) == []
    found = layout_problems(film, _lines(short_from=1))
    assert len(found) == 1 and "behind the host in the Short" in found[0]


def test_a_piece_that_lifts_before_the_host_arrives_is_not_behind_him():
    host = {"at": "L2+2.0", "until": "L2e", "x": 330, "y": 1010}
    gone = _slip("OHIO", 1600 + (330 - 960) / 0.9, 1000 + (800 - 540) / 0.9, until="L1+5.0")

    assert layout_problems(_film([gone], host=host), _lines()) == []


def test_scenes_other_than_sheets_are_skipped():
    film = _film([_slip("OHIO", 1600, 1000)])
    film["scenes"][1]["type"] = "setpiece"
    film["scenes"][1]["props"] = {}

    assert layout_problems(film, _lines()) == []


def test_scenes_in_shorts_are_the_ones_holding_a_short_sections_lines():
    film = _film([])

    assert scenes_in_shorts(film, _lines()) == set()
    assert scenes_in_shorts(film, _lines(short_from=2)) == {"map"}


def test_cue_seconds_reads_line_starts_ends_shifts_and_frame_counts():
    lines = _lines()

    assert cue_seconds("L2", lines, 0.0) == 20.0
    assert cue_seconds("L2e", lines, 0.0) == 28.0
    assert cue_seconds("L2+1.5", lines, 0.0) == 21.5
    assert cue_seconds("L2e-0.5", lines, 0.0) == 27.5
    assert cue_seconds(60, lines, 9.0) == 11.0


def test_camera_at_eases_between_keys_and_holds_outside_them():
    keys = [(0.0, 100.0, 100.0, 1.0), (10.0, 300.0, 100.0, 2.0)]

    assert camera_at(keys, -1.0) == (100.0, 100.0, 1.0)
    assert camera_at(keys, 5.0) == (200.0, 100.0, 1.5)
    assert camera_at(keys, 99.0) == (300.0, 100.0, 2.0)


def test_pasted_letters_are_wider_than_their_size_and_kinds_without_a_box_return_none():
    left, top, right, bottom = piece_box(VIEW, {"kind": "ransom", "text": "A MILLION", "size": 100, "pos": {"x": 0, "y": 0}})

    assert round(right - left) == 930 and round(bottom - top) == 130
    assert piece_box(VIEW, {"kind": "route", "pts": []}) is None


def test_the_host_box_follows_the_zoom():
    host = {"x": 960, "y": 1010}

    near = host_box(host, (1600.0, 1000.0, 2.0), tall=False)
    far = host_box(host, (1600.0, 1000.0, 0.5), tall=False)

    assert (near[2] - near[0]) * 4 == far[2] - far[0]


def test_the_check_does_not_change_the_film_it_reads():
    film = _film([_slip("OHIO", 1600, 1000)], host={"at": "L1+2.0", "until": "L2e", "x": 330, "y": 1010})
    before = copy.deepcopy(film)

    layout_problems(film, _lines(short_from=1))

    assert film == before


# ---- the planner runs the check

@pytest.fixture(scope="module")
def plan_film():
    spec = importlib.util.spec_from_file_location("plan_film_layout", CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_planner_stops_on_a_layout_finding(tmp_path, capsys, monkeypatch, plan_film):
    root, var = write_tree(tmp_path)
    monkeypatch.setattr(plan_film, "layout_problems", lambda film, lines: ["map: slip 'OHIO' overlaps slip 'MICHIGAN'"])

    with pytest.raises(SystemExit) as stop:
        plan_film.main([BRAND, EP], root=root, var=var)

    assert stop.value.code == 1
    assert "overlaps slip 'MICHIGAN'" in capsys.readouterr().out
    assert not (var / "episodes" / f"{BRAND}-{EP}" / "plan.json").exists()


def test_a_film_the_layout_check_cannot_read_is_a_problem_not_a_traceback(tmp_path, capsys, monkeypatch, plan_film):
    root, var = write_tree(tmp_path)

    def broken(film, lines):
        raise KeyError("view")

    monkeypatch.setattr(plan_film, "layout_problems", broken)

    with pytest.raises(SystemExit) as stop:
        plan_film.main([BRAND, EP], root=root, var=var)

    assert stop.value.code == 1
    assert "layout check could not read the film: 'view'" in capsys.readouterr().out


def test_a_sheet_scene_that_is_not_a_map_is_left_alone():
    film = _film([_slip("OHIO", 1600, 1000), _slip("MICHIGAN", 1610, 1005)])
    film["scenes"][1]["props"] = {"notes": [{"beat": "stamp", "at": "L1"}]}

    assert layout_problems(film, _lines()) == []


def test_a_film_whose_sheets_are_not_maps_still_plans(tmp_path, plan_film):
    root, var = write_tree(tmp_path)

    assert plan_film.main([BRAND, EP], root=root, var=var) == 0


def test_a_film_with_no_recording_yet_is_not_given_layout_findings(tmp_path, capsys, monkeypatch, plan_film):
    root, var = write_tree(tmp_path, recording=False)
    monkeypatch.setattr(plan_film, "layout_problems", lambda film, lines: ["map: slip 'OHIO' overlaps slip 'MICHIGAN'"])

    plan_film.main([BRAND, EP, "--check"], root=root, var=var)

    assert "overlaps" not in capsys.readouterr().out
