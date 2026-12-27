"""The row-of-videos gate: structure checks, the row of frames, the final-watch verdict, the evidence
folder. Pure code only; the command line is in test_flagship_rowgate_cli.py."""
import hashlib
import json
from pathlib import Path

import pytest

from clipnet.flagship.rowgate import (
    collect,
    film_record,
    row_frames,
    same_order_share,
    structure_problems,
    verdict_problems,
)

SAME = ["sheet", "paper-steps", "sheet"]
OTHER = ["map", "sheet", "paper-list"]


def film(piece: str | None = None, order: str = "same", ep: str = "ep05") -> dict:
    types = SAME if order == "same" else OTHER
    return {"ep": ep, "structure": [(t, 100.0) for t in types], "pieces": [piece] if piece else []}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- the brief's five ------------------------------------------------------------------------------------

def test_same_types_in_the_same_order_fail():
    prev = [("sheet", 40), ("paper-steps", 10), ("sheet", 45), ("sheet", 45)]
    new = [("sheet", 50), ("paper-steps", 12), ("sheet", 40), ("setpiece", 60)]
    assert same_order_share(prev, new) == pytest.approx(102 / 162)
    other = [("setpiece", 60), ("sheet", 50), ("paper-list", 20), ("sheet", 40)]
    assert same_order_share(prev, other) == pytest.approx(50 / 170)


def test_reused_set_piece_fails():
    got = structure_problems(film(piece="HillWalk"), [film(piece="HillWalk", order="other", ep="ep04")])
    assert got == ["set piece 'HillWalk' was already shown in ep04"]


def test_row_is_three_holds_and_twelve_frames():
    row = row_frames(520.0, [(110, 114.5), (250, 254.5), (430, 434.5)])
    assert len(row) == 15 and row[:3] == [112.25, 252.25, 432.25]


def test_verdict_must_be_for_this_sheet(tmp_path):
    sheet = tmp_path / "sheet.jpg"
    sheet.write_bytes(b"a")
    (tmp_path / "row_verdict.json").write_text(json.dumps({
        "verdict": "pass", "reason": "the canal set piece and the two-map split are new",
        "sheet_sha256": "0" * 64}))
    assert verdict_problems(tmp_path, sheet) == ["the final watch was written for a different contact sheet"]


def test_evidence_is_copied_not_moved(tmp_path):
    ep, films, dest = tmp_path / "ep", tmp_path / "films", tmp_path / "evidence"
    for d in (ep, films):
        d.mkdir()
    (ep / "plan.json").write_text("{}")
    (films / "film.json").write_text("{}")
    script = tmp_path / "script.md"
    script.write_text("x")
    got = collect(ep, films, script, dest)
    assert {p.name for p in got} == {"plan.json", "film.json", "script.md"}
    assert (ep / "plan.json").exists() and (dest / "plan.json").exists()


# ---- same_order_share ------------------------------------------------------------------------------------

def test_share_of_empty_lists_is_zero():
    assert same_order_share([], [("sheet", 5)]) == 0.0
    assert same_order_share([("sheet", 5)], []) == 0.0
    assert same_order_share([], []) == 0.0


def test_share_of_lists_of_different_lengths_is_still_a_share_of_the_new_film():
    assert same_order_share([("a", 1)], [("a", 30), ("b", 70)]) == pytest.approx(0.3)
    assert same_order_share([("a", 1), ("b", 1), ("c", 1)], [("a", 10), ("b", 10)]) == 1.0


def test_share_uses_the_longest_run_not_the_sum_of_runs():
    prev = [("a", 0), ("b", 0), ("c", 0), ("d", 0)]
    new = [("a", 10), ("b", 10), ("x", 10), ("c", 10), ("d", 10)]
    assert same_order_share(prev, new) == pytest.approx(20 / 50)


def test_a_short_scene_added_in_front_does_not_hide_a_copy():
    prev = [("sheet", 40), ("paper-steps", 10), ("sheet", 45)]
    same = [("sheet", 1), ("sheet", 40), ("paper-steps", 10), ("sheet", 45)]
    other = [("map", 1), ("sheet", 40), ("paper-steps", 10), ("sheet", 45)]
    assert same_order_share(prev, same) == pytest.approx(95 / 96)
    assert same_order_share(prev, other) == pytest.approx(95 / 96)


def test_a_scene_dropped_from_the_middle_still_matches_the_two_halves():
    prev = [("a", 1), ("b", 1), ("c", 1), ("d", 1)]
    assert same_order_share(prev, [("a", 30), ("b", 30), ("d", 40)]) == pytest.approx(0.6)


def test_set_pieces_never_match_each_other():
    prev = [("setpiece", 100)]
    assert same_order_share(prev, [("setpiece", 100)]) == 0.0
    assert same_order_share([("setpiece", 50), ("setpiece", 50)], [("setpiece", 60), ("setpiece", 40)]) == 0.0


def test_a_set_piece_ends_a_run():
    prev = [("a", 1), ("setpiece", 1), ("b", 1)]
    assert same_order_share(prev, [("a", 25), ("setpiece", 50), ("b", 25)]) == pytest.approx(0.25)


def test_of_two_runs_of_the_same_length_the_one_covering_most_seconds_counts():
    prev = [("a", 1), ("b", 1), ("c", 1)]
    new = [("a", 10), ("b", 10), ("x", 10), ("a", 20), ("b", 50)]
    assert same_order_share(prev, new) == pytest.approx(70 / 100)


def test_a_run_covering_more_seconds_beats_one_with_more_scenes():
    prev = [("a", 1), ("b", 1), ("c", 1)]
    assert same_order_share(prev, [("a", 100), ("x", 1), ("b", 1), ("c", 1)]) == pytest.approx(100 / 103)


def test_the_run_with_most_seconds_wins_when_another_run_has_more_scenes():
    prev = [("a", 1), ("b", 1), ("c", 1)]
    new = [("a", 5), ("b", 5), ("c", 5), ("x", 1), ("a", 60)]
    assert same_order_share(prev, new) == pytest.approx(60 / 76)


# ---- structure_problems ----------------------------------------------------------------------------------

def test_order_problem_names_the_earlier_film_and_the_share():
    new = {"ep": "ep05", "pieces": [], "structure": [("sheet", 63), ("setpiece", 37)]}
    prev = {"ep": "ep04", "pieces": [], "structure": [("sheet", 50), ("x", 50)]}
    assert structure_problems(new, [prev]) == [
        "same scene types in the same order as ep04 for 63.0% of its length (limit 50%)"]


def test_the_share_is_shown_with_one_decimal_so_a_near_miss_is_not_a_tie():
    new = {"ep": "ep05", "pieces": [], "structure": [("sheet", 504), ("a", 496)]}
    prev = {"ep": "ep04", "pieces": [], "structure": [("sheet", 50), ("b", 50)]}
    assert structure_problems(new, [prev]) == [
        "same scene types in the same order as ep04 for 50.4% of its length (limit 50%)"]


def test_order_share_at_the_limit_passes():
    new = {"ep": "ep05", "pieces": [], "structure": [("sheet", 50), ("a", 50)]}
    prev = {"ep": "ep04", "pieces": [], "structure": [("sheet", 50), ("b", 50)]}
    assert structure_problems(new, [prev]) == []


def test_a_previous_film_without_structure_is_skipped_for_the_order_check():
    older = {"ep": "ep03", "pieces": [], "structure": [(t, 100.0) for t in SAME]}
    bare = {"ep": "ep04", "pieces": [], "structure": None}
    got = structure_problems(film(), [bare, older])
    assert got == ["same scene types in the same order as ep03 for 100.0% of its length (limit 50%)"]
    assert structure_problems(film(), [bare]) == []
    assert structure_problems(film(), []) == []


def test_set_piece_names_the_newest_film_that_used_it():
    old, new = film("Canal", ep="ep02"), film("Canal", ep="ep03")
    assert structure_problems(film("Canal", order="other"), [new, old]) == [
        "set piece 'Canal' was already shown in ep03"]


def test_a_new_set_piece_passes():
    assert structure_problems(film("Wall", order="other"), [film("Canal", ep="ep04")]) == []


def test_film_record_reads_types_seconds_and_set_pieces():
    scenes = [{"id": "a", "type": "sheet", "line": 0},
              {"id": "b", "type": "setpiece", "line": 1, "component": "Kong"},
              {"id": "c", "type": "sheet", "line": 2}]
    starts = [0.6, 4.0, 7.5]
    plan = {"seconds": 10.0, "lines": [{"i": i, "start": s} for i, s in enumerate(starts)]}
    got = film_record("ep05", {"scenes": scenes}, plan)
    assert got == {"ep": "ep05", "pieces": ["Kong"],
                   "structure": [("sheet", 4.0), ("setpiece", 3.5), ("sheet", 2.5)]}


def test_film_record_refuses_a_plan_that_does_not_fit_the_film():
    with pytest.raises(ValueError, match="structure"):
        film_record("ep05", {"scenes": [{"id": "a", "type": "sheet", "line": 0},
                                        {"id": "b", "type": "sheet", "line": 9}]},
                    {"seconds": 5.0, "lines": [{"i": 0, "start": 0.0}]})


# ---- row_frames ------------------------------------------------------------------------------------------

def test_row_with_no_holds_is_fifteen_evenly_spaced_frames():
    row = row_frames(160.0, [])
    assert row == [10.0 * (k + 1) for k in range(15)]


def test_evenly_spaced_frames_never_land_on_the_ends():
    row = row_frames(520.0, [(110, 114.5), (250, 254.5), (430, 434.5)])
    assert all(0 < t < 520.0 for t in row)
    assert row[3:] == pytest.approx([520.0 * (k + 1) / 13 for k in range(12)])


def test_a_hold_past_the_end_is_pulled_inside_the_film():
    assert max(row_frames(10.0, [(50, 60)])) < 10.0


# ---- verdict_problems ------------------------------------------------------------------------------------

def verdict(tmp_path: Path, **fields) -> list[str]:
    sheet = tmp_path / "sheet.jpg"
    sheet.write_bytes(b"sheet")
    body = {"verdict": "pass", "reason": "new picture grammar", "sheet_sha256": sha(sheet), **fields}
    (tmp_path / "row_verdict.json").write_text(json.dumps(body))
    return verdict_problems(tmp_path, sheet)


def test_a_matching_passing_verdict_has_no_problems(tmp_path):
    assert verdict(tmp_path) == []


def test_missing_verdict_needs_the_final_watch(tmp_path):
    sheet = tmp_path / "sheet.jpg"
    sheet.write_bytes(b"x")
    assert verdict_problems(tmp_path, sheet) == ["needs the final watch"]


def test_failed_verdict_gives_its_reason(tmp_path):
    assert verdict(tmp_path, verdict="fail", reason="same maps as ep04") == [
        "the final watch failed this film: same maps as ep04"]


@pytest.mark.parametrize("reason", ["", "   ", None])
def test_verdict_without_a_reason_is_refused(tmp_path, reason):
    assert verdict(tmp_path, reason=reason) == ["the final watch gave no reason"]


def test_verdict_with_no_reason_key_is_refused(tmp_path):
    sheet = tmp_path / "sheet.jpg"
    sheet.write_bytes(b"x")
    (tmp_path / "row_verdict.json").write_text(json.dumps({"verdict": "pass", "sheet_sha256": sha(sheet)}))
    assert verdict_problems(tmp_path, sheet) == ["the final watch gave no reason"]


@pytest.mark.parametrize("text", ["{", "[]", '"pass"', json.dumps({"verdict": "maybe", "reason": "x"}), ""])
def test_unreadable_or_malformed_verdict_never_raises(tmp_path, text):
    sheet = tmp_path / "sheet.jpg"
    sheet.write_bytes(b"x")
    (tmp_path / "row_verdict.json").write_bytes(text.encode())
    assert verdict_problems(tmp_path, sheet) == ["row_verdict.json cannot be read"]


def test_verdict_that_is_a_folder_never_raises(tmp_path):
    sheet = tmp_path / "sheet.jpg"
    sheet.write_bytes(b"x")
    (tmp_path / "row_verdict.json").mkdir()
    assert verdict_problems(tmp_path, sheet) == ["row_verdict.json cannot be read"]


def test_a_changed_sheet_invalidates_the_verdict(tmp_path):
    assert verdict(tmp_path) == []
    (tmp_path / "sheet.jpg").write_bytes(b"another sheet")
    assert verdict_problems(tmp_path, tmp_path / "sheet.jpg") == [
        "the final watch was written for a different contact sheet"]


# ---- collect ---------------------------------------------------------------------------------------------

def test_collect_replaces_a_changed_file_and_leaves_other_evidence_alone(tmp_path):
    ep, films, dest = tmp_path / "ep", tmp_path / "films", tmp_path / "evidence"
    (ep / "render").mkdir(parents=True)
    films.mkdir()
    dest.mkdir()
    (ep / "plan.json").write_text("new")
    (ep / "render" / "qa.json").write_text("qa")
    (dest / "plan.json").write_text("old")
    (dest / "row_verdict.json").write_text("the watcher's file")
    (dest / "notes.txt").write_text("mine")
    script = tmp_path / "s.md"
    script.write_text("s")
    got = collect(ep, films, script, dest)
    assert (dest / "plan.json").read_text() == "new"
    assert (dest / "row_verdict.json").read_text() == "the watcher's file"
    assert (dest / "notes.txt").read_text() == "mine"
    assert (dest / "qa.json").read_text() == "qa"
    assert {p.name for p in got} == {"plan.json", "qa.json", "s.md"}
    assert all(p.parent == dest for p in got)


def test_collect_takes_every_named_file_that_exists(tmp_path):
    ep, films, dest = tmp_path / "ep", tmp_path / "films", tmp_path / "evidence"
    (ep / "render").mkdir(parents=True)
    films.mkdir()
    names = ["plan.json", "sources.md"]
    for name in names:
        (ep / name).write_text(name)
    (ep / "render" / "qa.json").write_text("{}")
    (films / "film.json").write_text("{}")
    script = tmp_path / "2026-12-10-orbit-ep05-performance.md"
    script.write_text("s")
    dest.mkdir()
    (dest / "row.jpg").write_bytes(b"r")
    (dest / "sheet.jpg").write_bytes(b"s")
    got = {p.name for p in collect(ep, films, script, dest)}
    assert got == {*names, "qa.json", "film.json", script.name, "row.jpg", "sheet.jpg"}
    assert (dest / "row.jpg").read_bytes() == b"r"
