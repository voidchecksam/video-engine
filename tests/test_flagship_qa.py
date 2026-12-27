"""QA gate pieces: how long the picture sits still, the Shorts, the film shapes, the holds and qa.json."""
import json
from pathlib import Path

import numpy as np
import pytest

from clipnet.flagship.qa import (
    SHAPES,
    freezes_outside_holds,
    hold_still_problems,
    hold_window_problems,
    longest_still,
    music_gap_problems,
    outside_holds,
    real_blacks,
    shorts_problems,
    still_runs,
    valid_holds,
    write_result,
)
from tools.flagship import qa_gate


def test_longest_still_finds_the_frozen_stretch():
    fr = np.random.default_rng(1).integers(0, 255, (40, 54, 96)).astype(np.float32)
    fr[10:30] = fr[10]                      # 10 s frozen at 2 fps

    secs, at = longest_still(fr)

    assert 7.5 <= secs <= 10.0 and 5.0 <= at <= 7.0


def test_still_runs_lists_every_stretch_over_the_limit():
    fr = np.random.default_rng(2).integers(0, 255, (80, 54, 96)).astype(np.float32)
    fr[10:30] = fr[10]                      # ~8 s still
    fr[50:58] = fr[50]                      # ~2 s still

    runs = still_runs(fr, 2.0, 3.0, 2.0, over=6.0)

    assert len(runs) == 1 and 7.5 <= runs[0][0] <= 10.0


def test_shorts_problems_catch_overlap_and_count():
    sh = [{"id": f"short-{i}", "from": i * 1200, "to": i * 1200 + 1300} for i in range(6)]

    probs = shorts_problems(sh)

    assert "expected 7 Shorts, found 6" in probs and any("overlap" in p for p in probs)


def test_shorts_problems_pass_seven_clean_shorts():
    sh = [{"id": f"short-{i}", "from": i * 1500, "to": i * 1500 + 1300, "cold_frames": 75} for i in range(7)]

    assert shorts_problems(sh) == []


def test_a_black_in_the_last_second_is_the_ending_fade_not_a_fault():
    assert real_blacks([92.5, 314.7], duration=315.3) == [92.5]


def test_music_gap_problems_pass_every_short_measured_in_range():
    assert music_gap_problems([11.5, 11.6, 12.0], 3) == []


def test_music_gap_problems_fail_when_no_short_was_measured():
    # shorts.log missing or unmatched: the old gate skipped the check and passed
    assert music_gap_problems([], 7) == ["music measured in 0 of 7 Shorts"]


def test_music_gap_problems_fail_when_some_shorts_were_not_measured():
    assert music_gap_problems([11.5] * 5, 7) == ["music measured in 5 of 7 Shorts"]


def test_music_gap_problems_name_a_short_outside_the_band():
    assert music_gap_problems([11.5, 17.2], 2) == ["Short 2 music 17.2 dB under the voice (9-16)"]


def test_floor_shape_wants_two_or_three_shorts():
    two = [{"id": "short-1", "from": 0, "to": 900}, {"id": "short-2", "from": 2000, "to": 2900}]

    assert shorts_problems(two, count=SHAPES["floor"].shorts) == []
    assert shorts_problems(two[:1], count=SHAPES["floor"].shorts) == ["expected 2-3 Shorts, found 1"]


def test_floor_shape_rejects_four_shorts():
    four = [{"id": f"short-{i}", "from": i * 2000, "to": i * 2000 + 900} for i in range(4)]

    assert shorts_problems(four, count=SHAPES["floor"].shorts) == ["expected 2-3 Shorts, found 4"]


def _hold_frames() -> np.ndarray:
    still = np.zeros((20, 54, 96), np.float32)
    moving = np.arange(20, dtype=np.float32)[:, None, None] * 9 * np.ones((1, 54, 96), np.float32)
    return np.concatenate([moving, still, moving])      # 2 fps: still from 10 s to 20 s


def test_hold_must_sit_still_for_four_seconds():
    frames = _hold_frames()

    assert hold_still_problems(frames, [(12.0, 17.0)]) == []
    assert hold_still_problems(frames, [(2.0, 7.0)]) == ["hold 1 (2.0-7.0 s) is not still"]


def test_hold_problems_number_each_hold_and_keep_the_input_intact():
    frames = _hold_frames()
    holds = [(12.0, 17.0), (2.0, 7.0), (30.0, 35.0)]

    probs = hold_still_problems(frames, holds)

    assert probs == ["hold 2 (2.0-7.0 s) is not still", "hold 3 (30.0-35.0 s) is not still"]
    assert holds == [(12.0, 17.0), (2.0, 7.0), (30.0, 35.0)]


def test_hold_shorter_than_four_seconds_fails_even_when_still():
    assert hold_still_problems(_hold_frames(), [(12.0, 15.0)]) == ["hold 1 (12.0-15.0 s) is not still"]


def _still_between(start: float, seconds: float, total: float = 30.0, fps: float = 2.0,
                   moving_at: tuple[float, ...] = ()) -> np.ndarray:
    """The gate's 2 fps samples of a film that moves all the time except for one frame shown from `start` up
    to (not including) `start + seconds`; sample k is the picture at k / fps. `moving_at` breaks the still."""
    times = np.arange(int(total * fps)) / fps
    still = (times >= start) & (times < start + seconds) & ~np.isin(times, moving_at)
    values = np.where(still, 1000.0, times * 18)       # moving: 9 per sample; the still frame is far from all
    return values.astype(np.float32)[:, None, None] * np.ones((1, 54, 96), np.float32)


@pytest.mark.parametrize("start", [round(10.0 + n / 10, 1) for n in range(10)])
def test_a_still_hold_at_the_four_second_minimum_passes_whatever_its_start(start):
    frames = _still_between(start, 4.0)

    assert hold_still_problems(frames, [(start, start + 4.0)]) == []


def test_a_hold_with_motion_in_its_middle_still_fails():
    frames = _still_between(10.0, 10.0, moving_at=(14.5,))

    assert hold_still_problems(frames, [(12.0, 17.0)]) == ["hold 1 (12.0-17.0 s) is not still"]


def test_three_still_seconds_inside_a_four_second_hold_still_fail():
    frames = _still_between(10.5, 3.0)

    assert hold_still_problems(frames, [(10.0, 14.0)]) == ["hold 1 (10.0-14.0 s) is not still"]


def test_result_records_the_file_it_checked(tmp_path):
    video = tmp_path / "ep05.mp4"
    video.write_bytes(b"x" * 10)

    out = write_result(tmp_path / "qa.json", "floor", video,
                       [(True, "length 512.0 s"), (False, "black over 0.4 s: 31")])

    saved = json.loads((tmp_path / "qa.json").read_text(encoding="utf-8"))
    assert out["passed"] is False and out["video_size"] == 10 and saved["shape"] == "floor"
    assert saved == out and saved["video"] == str(video.resolve())
    assert saved["video_mtime"] == video.stat().st_mtime and saved["checked_at"].endswith("+00:00")
    assert saved["checks"] == [{"ok": True, "line": "length 512.0 s"},
                               {"ok": False, "line": "black over 0.4 s: 31"}]
    assert [p.name for p in tmp_path.iterdir()] == ["ep05.mp4", "qa.json"]     # no temp file left


def test_result_passes_only_when_every_check_passes(tmp_path):
    video = tmp_path / "f.mp4"
    video.write_bytes(b"x")

    out = write_result(tmp_path / "render" / "qa.json", "legacy", video, [(True, "a"), (True, "b")])

    assert out["passed"] is True and (tmp_path / "render" / "qa.json").exists()


def test_a_freeze_that_starts_inside_a_hold_is_the_hold_not_a_fault():
    holds = [(100.0, 106.0), (200.0, 205.0)]

    assert freezes_outside_holds([99.0, 201.5, 150.0, 300.0], holds) == [150.0, 300.0]
    assert freezes_outside_holds([150.0], []) == [150.0]


def test_a_still_run_inside_a_hold_window_is_exempt_from_the_still_limit():
    runs = [(8.0, 10.0), (7.0, 40.0), (9.0, 14.0)]       # (seconds, start second)

    assert outside_holds(runs, [(12.0, 22.0)]) == [(7.0, 40.0)]
    assert outside_holds(runs, []) == runs


# --- hold windows are bounded: plan.json must not be a bypass ---------------------------------------------


def test_hold_windows_must_be_four_to_six_seconds_long():
    assert hold_window_problems([(10.0, 15.0), (30.0, 34.0), (50.0, 56.0)]) == []
    assert hold_window_problems([(10.0, 13.9)]) == ["hold 1 (10.0-13.9 s) is 3.9 s long (4-6)"]
    assert hold_window_problems([(10.0, 16.1)]) == ["hold 1 (10.0-16.1 s) is 6.1 s long (4-6)"]


def test_a_whole_film_hold_window_is_refused():
    assert hold_window_problems([(0.0, 400.0)]) == ["hold 1 (0.0-400.0 s) is 400.0 s long (4-6)"]


def test_hold_windows_must_be_well_formed():
    probs = hold_window_problems([(-1.0, 4.0), (20.0, 20.0), (30.0, 25.0), (float("nan"), 9.0),
                                  (40.0, float("inf"))])

    assert [p.split(" (")[0] for p in probs] == ["hold 1", "hold 2", "hold 3", "hold 4", "hold 5"]
    assert all("invalid window" in p for p in probs)


def test_identical_or_overlapping_hold_windows_are_refused():
    assert hold_window_problems([(10.0, 15.0)] * 3) == ["hold 1 and hold 2 overlap",
                                                        "hold 2 and hold 3 overlap"]
    assert hold_window_problems([(30.0, 35.0), (10.0, 15.0), (14.0, 19.0)]) == ["hold 2 and hold 3 overlap"]
    assert hold_window_problems([(10.0, 15.0), (15.0, 20.0)]) == []      # touching is not overlapping


def test_valid_holds_keeps_one_of_each_distinct_sound_window():
    holds = [(10.0, 15.0), (10.0, 15.0), (0.0, 400.0), (30.0, 35.0), (float("nan"), 5.0), (-2.0, 3.0)]

    assert valid_holds(holds) == [(10.0, 15.0), (30.0, 35.0)]
    assert valid_holds([(10.0, 15.0)] * 3) == [(10.0, 15.0)]


# --- the gate's own decisions (no ffmpeg: pictures are synthetic) -----------------------------------------


def _three_hold_frames() -> np.ndarray:
    """2 fps picture with a still stretch at 5-11 s, 16-22 s and 27-33 s, moving in between."""
    moving = np.arange(10, dtype=np.float32)[:, None, None] * 9 * np.ones((1, 54, 96), np.float32)
    still = np.zeros((12, 54, 96), np.float32)
    return np.concatenate([moving, still, moving, still, moving, still, moving])


def _plan(tmp_path, holds):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"holds": [{"from": a, "to": b} for a, b in holds]}), encoding="utf-8")
    return plan


GOOD_HOLDS = [(5.5, 10.5), (16.5, 21.5), (27.5, 32.5)]


def test_read_holds_returns_none_without_a_file_or_a_key(tmp_path):
    assert qa_gate.read_holds(tmp_path / "plan.json") is None
    (tmp_path / "plan.json").write_text('{"fps": 30}', encoding="utf-8")
    assert qa_gate.read_holds(tmp_path / "plan.json") is None


def test_read_holds_reads_from_and_to(tmp_path):
    assert qa_gate.read_holds(_plan(tmp_path, GOOD_HOLDS)) == GOOD_HOLDS


def test_floor_film_with_fewer_than_three_holds_fails(tmp_path):
    exempt, lines = qa_gate.hold_results(_plan(tmp_path, GOOD_HOLDS[:2]), _three_hold_frames())

    assert (False, "holds: 2 valid (need 3)") in lines and exempt == GOOD_HOLDS[:2]


def test_floor_film_with_three_good_holds_passes_and_exempts_them(tmp_path):
    exempt, lines = qa_gate.hold_results(_plan(tmp_path, GOOD_HOLDS), _three_hold_frames())

    assert all(ok for ok, _ in lines) and exempt == GOOD_HOLDS


def test_floor_film_with_no_plan_fails_the_hold_count(tmp_path):
    exempt, lines = qa_gate.hold_results(tmp_path / "plan.json", _three_hold_frames())

    assert lines == [(False, "holds: 0 valid (need 3)")] and exempt == []


def test_malformed_holds_give_a_fail_line_not_a_traceback(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text('{"holds": [{"from": 1}]}', encoding="utf-8")

    exempt, lines = qa_gate.hold_results(plan, _three_hold_frames())

    assert exempt == [] and any(not ok and "malformed" in line for ok, line in lines)


def test_invalid_hold_windows_fail_the_gate_and_exempt_nothing(tmp_path):
    holds = [(0.0, 400.0), (10.0, 15.0), (10.0, 15.0)]

    exempt, lines = qa_gate.hold_results(_plan(tmp_path, holds), _three_hold_frames())

    assert exempt == []
    assert (False, "holds: 1 valid (need 3)") in lines
    assert any(not ok and "hold 1 (0.0-400.0 s) is 400.0 s long" in line for ok, line in lines)


# --- a gate that crashes must not leave a passing qa.json behind ------------------------------------------


def _episode(tmp_path):
    video = tmp_path / "ep05" / "render" / "ep05.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"x" * 10)
    return tmp_path / "ep05", video


def _argv(d, video, *extra):
    return [str(d), "--video", str(video), *extra]


def test_a_crashed_check_leaves_a_failed_qa_json_even_over_an_old_pass(tmp_path, capsys):
    d, video = _episode(tmp_path)
    qa_json = d / "render" / "qa.json"
    qa_gate.write_result(qa_json, "legacy", video, [(True, "length 404.3 s (360-450)")])

    def boom(*_args):
        raise ValueError("shorts.json is broken")

    code = qa_gate.main(_argv(d, video), checker=boom)

    saved = json.loads(qa_json.read_text(encoding="utf-8"))
    assert code == 1 and saved["passed"] is False
    assert saved["checks"] == [{"ok": False, "line": "gate crashed: ValueError: shorts.json is broken"}]
    assert "FAIL gate crashed: ValueError: shorts.json is broken" in capsys.readouterr().out


def test_qa_json_says_the_gate_did_not_finish_while_the_checks_run(tmp_path):
    d, video = _episode(tmp_path)
    qa_json = d / "render" / "qa.json"
    qa_gate.write_result(qa_json, "legacy", video, [(True, "old pass")])
    seen = []

    def peek(*_args):
        seen.append(json.loads(qa_json.read_text(encoding="utf-8")))
        return [(True, "length ok")]

    code = qa_gate.main(_argv(d, video), checker=peek)

    assert seen[0]["passed"] is False and seen[0]["checks"] == [{"ok": False, "line": "gate did not finish"}]
    assert code == 0 and json.loads(qa_json.read_text(encoding="utf-8"))["passed"] is True


def test_a_finished_check_writes_its_own_result_and_exit_code(tmp_path, capsys):
    d, video = _episode(tmp_path)

    code = qa_gate.main(_argv(d, video, "--shape", "floor"),
                        checker=lambda *_a: [(True, "length ok"), (False, "black over 0.4 s: 31")])

    saved = json.loads((d / "render" / "qa.json").read_text(encoding="utf-8"))
    assert code == 1 and saved["shape"] == "floor" and saved["passed"] is False
    assert capsys.readouterr().out == "PASS length ok\nFAIL black over 0.4 s: 31\n"


def test_reveal_is_an_argument_error_for_floor(tmp_path):
    d, video = _episode(tmp_path)

    with pytest.raises(SystemExit) as raised:
        qa_gate.main(_argv(d, video, "--shape", "floor", "--reveal", "3"), checker=lambda *_a: [])

    assert raised.value.code == 2 and not (d / "render" / "qa.json").exists()


def _film_episode(tmp_path, folder="orbit-ep05", shape="floor"):
    """An episode folder under var/ and, unless shape is None, its film.json under a fake repository root."""
    root, ep = tmp_path / "root", folder.partition("-")[2]
    if shape is not None:
        film = root / "video/src/brands/orbit/films" / ep / "film.json"
        film.parent.mkdir(parents=True)
        film.write_text(json.dumps({"composition": "Orbit", "shape": shape}), encoding="utf-8")
    video = tmp_path / "var" / folder / "render" / f"{ep}.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"x" * 10)
    return root, tmp_path / "var" / folder, video


def _saved_shape(d):
    return json.loads((d / "render" / "qa.json").read_text(encoding="utf-8"))["shape"]


@pytest.mark.parametrize("shape", ["floor", "spotlight"])
def test_the_gate_takes_the_shape_from_film_json(tmp_path, shape):
    root, d, video = _film_episode(tmp_path, shape=shape)
    seen = []

    code = qa_gate.main(_argv(d, video), checker=lambda *a: seen.append(a[2]) or [(True, "ok")], root=root)

    assert code == 0 and seen == [shape] and _saved_shape(d) == shape


def test_the_gate_accepts_a_shape_that_matches_film_json(tmp_path):
    root, d, video = _film_episode(tmp_path)
    assert qa_gate.main(_argv(d, video, "--shape", "floor"), checker=lambda *_a: [], root=root) == 0
    assert _saved_shape(d) == "floor"


def test_the_gate_refuses_a_shape_that_differs_from_film_json(tmp_path, capsys):
    root, d, video = _film_episode(tmp_path)

    with pytest.raises(SystemExit) as raised:
        qa_gate.main(_argv(d, video, "--shape", "legacy"), checker=lambda *_a: [], root=root)

    err = capsys.readouterr().err
    assert raised.value.code == 2 and "legacy" in err and "floor" in err
    assert not (d / "render" / "qa.json").exists()


def test_reveal_is_an_argument_error_when_film_json_says_floor(tmp_path):
    root, d, video = _film_episode(tmp_path)
    with pytest.raises(SystemExit) as raised:
        qa_gate.main(_argv(d, video, "--reveal", "3"), checker=lambda *_a: [], root=root)
    assert raised.value.code == 2 and not (d / "render" / "qa.json").exists()


def test_a_folder_name_splits_at_its_first_hyphen_for_film_json_and_the_default_video(tmp_path):
    """The shape is the base episode's (ep05, not ep05-v2); the default video keeps the folder's own part."""
    root, d, video = _film_episode(tmp_path, folder="orbit-ep05-v2", shape=None)
    film = root / "video/src/brands/orbit/films/ep05/film.json"
    film.parent.mkdir(parents=True)
    film.write_text(json.dumps({"composition": "Orbit", "shape": "spotlight"}), encoding="utf-8")

    code = qa_gate.main([str(d)], checker=lambda *_a: [], root=root)

    saved = json.loads((d / "render" / "qa.json").read_text(encoding="utf-8"))
    assert code == 0 and saved["shape"] == "spotlight"
    assert Path(saved["video"]).name == "ep05-v2.mp4" == video.name


def test_the_stamp_is_taken_before_the_checks_run(tmp_path):
    d, video = _episode(tmp_path)

    def replace_the_video(*_args):
        video.write_bytes(b"y" * 99)             # a re-render lands mid-run
        return [(True, "length ok")]

    qa_gate.main(_argv(d, video), checker=replace_the_video)

    assert json.loads((d / "render" / "qa.json").read_text(encoding="utf-8"))["video_size"] == 10


def test_write_result_accepts_an_earlier_stamp(tmp_path):
    video = tmp_path / "f.mp4"
    video.write_bytes(b"x" * 10)

    out = write_result(tmp_path / "qa.json", "legacy", video, [(True, "a")], size=7, mtime=123.5)

    assert out["video_size"] == 7 and out["video_mtime"] == 123.5
