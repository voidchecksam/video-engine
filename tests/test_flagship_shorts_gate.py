"""The Shorts-only quality check: the pure checks in clipnet.flagship.shorts_gate and
`qa_gate.py --shorts-only`. The ffprobe/ffmpeg measuring is replaced by a fake prober, so nothing runs."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from clipnet.flagship.shorts_gate import (
    Probe,
    file_stamps,
    last_music_gaps,
    run_checks,
    short_files,
    short_results,
)
from tools.flagship import qa_gate

GOOD = Probe(1080, 1920, True, 31.0, ())


def with_(**changes) -> Probe:
    return Probe(**{**GOOD.__dict__, **changes})


def failing(results) -> list[str]:
    return [line for ok, line in results if not ok]


# --- the pure checks -------------------------------------------------------------------------------------

def test_a_good_short_passes_all_five_checks():
    results = short_results("short-1.mp4", GOOD, 12.0)

    assert len(results) == 5 and failing(results) == []


@pytest.mark.parametrize("width,height", [(1920, 1080), (1080, 1920 - 2), (1079, 1920), (720, 1280)])
def test_a_picture_that_is_not_1080_by_1920_fails(width, height):
    results = short_results("short-1.mp4", with_(width=width, height=height), 12.0)

    assert failing(results) == [f"short-1.mp4 picture {width}x{height} (must be 1080x1920)"]


def test_a_short_without_an_audio_stream_fails():
    assert failing(short_results("short-1.mp4", with_(has_audio=False), 12.0)) == [
        "short-1.mp4 has no audio stream"]


@pytest.mark.parametrize("seconds,ok", [(19.9, False), (20.0, True), (55.0, True), (55.1, False)])
def test_the_length_must_be_20_to_55_seconds(seconds, ok):
    results = short_results("short-1.mp4", with_(seconds=seconds), 12.0)

    assert (failing(results) == []) is ok


def test_black_over_0_4_seconds_fails_but_the_ending_fade_is_allowed():
    mid = short_results("short-1.mp4", with_(black_starts=(5.0,)), 12.0)
    fade = short_results("short-1.mp4", with_(black_starts=(30.5,)), 12.0)

    assert failing(mid) == ["short-1.mp4 black over 0.4 s: 5"] and failing(fade) == []


@pytest.mark.parametrize("db,ok", [(8.9, False), (9.0, True), (16.0, True), (16.1, False), (None, False)])
def test_the_music_must_sit_9_to_16_db_under_the_voice(db, ok):
    results = short_results("short-1.mp4", GOOD, db)

    assert (failing(results) == []) is ok


def test_a_short_with_no_music_line_says_not_measured():
    assert failing(short_results("short-1.mp4", GOOD, None)) == ["short-1.mp4 music not measured"]


def test_the_last_music_line_of_a_short_counts():
    log = ("short-1 music 20.0 dB under the voice\nshort-2 music 11.0 dB under the voice\n"
           "short-1 music 12.5 dB under the voice\nnoise short-x music 1.0 dB\n")

    assert last_music_gaps(log) == {1: 12.5, 2: 11.0}


def test_short_files_are_in_number_order_and_only_the_short_mp4s(tmp_path):
    for name in ("short-10.mp4", "short-2.mp4", "short-1.mp4", "ep04.mp4", "short-3.wav", "picture.mp4"):
        (tmp_path / name).write_bytes(b"x")

    assert [p.name for p in short_files(tmp_path)] == ["short-1.mp4", "short-2.mp4", "short-10.mp4"]


def test_a_probe_that_raises_fails_that_short_and_the_others_are_still_checked(tmp_path):
    files = [tmp_path / "short-1.mp4", tmp_path / "short-2.mp4"]

    def probe(path: Path) -> Probe:
        if path.name == "short-1.mp4":
            raise RuntimeError("ffprobe\nfailed")
        return GOOD

    results = run_checks(tmp_path, files, "short-2 music 12.0 dB under the voice", probe)

    assert failing(results) == ["short-1.mp4 could not be checked: RuntimeError: ffprobe failed"]
    assert len(results) == 6


def test_each_short_reads_its_own_music_line(tmp_path):
    files = [tmp_path / "short-1.mp4", tmp_path / "short-2.mp4"]

    results = run_checks(tmp_path, files, "short-1 music 12.0 dB under the voice\n", lambda _p: GOOD)

    assert failing(results) == ["short-2.mp4 music not measured"]


# --- qa_gate.py --shorts-only ---------------------------------------------------------------------------

def folder(tmp_path: Path, names=("short-1.mp4", "short-2.mp4"), log: str | None = None) -> Path:
    d = tmp_path / "var" / "orbit-ep04-v2"
    (d / "render").mkdir(parents=True)
    for n, name in enumerate(names, 1):
        (d / "render" / name).write_bytes(b"short" * n)
    if log is None:
        log = "".join(f"short-{n} music 12.0 dB under the voice\n" for n in (1, 2))
    (d / "render" / "shorts.log").write_text(log, encoding="utf-8")
    return d


def saved(d: Path) -> dict:
    return json.loads((d / "render" / "qa.json").read_text(encoding="utf-8"))


def run_gate(d: Path, prober=lambda _p: GOOD, *extra: str) -> int:
    return qa_gate.main([str(d), "--shorts-only", *extra], prober=prober)


def test_shorts_only_writes_a_shorts_result_naming_the_files(tmp_path, capsys):
    d = folder(tmp_path)

    code = run_gate(d)

    qa = saved(d)
    assert code == 0 and qa["passed"] is True and qa["kind"] == "shorts"
    assert [f["name"] for f in qa["files"]] == ["short-1.mp4", "short-2.mp4"]
    stat = (d / "render" / "short-2.mp4").stat()
    assert qa["files"][1] == {"name": "short-2.mp4", "size": stat.st_size, "mtime": stat.st_mtime}
    assert not {"video", "video_size", "video_mtime", "shape"} & set(qa)
    assert datetime.fromisoformat(qa["checked_at"]).utcoffset().total_seconds() == 0
    assert len(qa["checks"]) == 10 and all(c["ok"] for c in qa["checks"])
    assert capsys.readouterr().out.count("PASS short-") == 10


def test_a_failing_short_fails_the_gate_and_prints_a_fail_line(tmp_path, capsys):
    d = folder(tmp_path)

    code = run_gate(d, lambda p: with_(seconds=10.0) if p.name == "short-2.mp4" else GOOD)

    assert code == 1 and saved(d)["passed"] is False
    assert "FAIL short-2.mp4 length 10.0 s (20-55)" in capsys.readouterr().out


@pytest.mark.parametrize("extra", [["--video", "x.mp4"], ["--reveal", "3"], ["--shape", "floor"]])
def test_shorts_only_with_another_mode_flag_is_an_argument_error(tmp_path, extra):
    d = folder(tmp_path)

    with pytest.raises(SystemExit) as stop:
        run_gate(d, lambda _p: GOOD, *extra)

    assert stop.value.code == 2 and not (d / "render" / "qa.json").exists()


def test_no_shorts_is_a_failed_result_and_exit_one(tmp_path, capsys):
    d = folder(tmp_path, names=("ep04.mp4",))

    code = run_gate(d)

    qa = saved(d)
    assert code == 1 and qa["passed"] is False and qa["kind"] == "shorts" and qa["files"] == []
    assert f"FAIL no Shorts found in {d}/render" in capsys.readouterr().out


def test_the_result_says_the_gate_did_not_finish_while_the_checks_run(tmp_path):
    d = folder(tmp_path)
    seen = []

    def peek(_path: Path) -> Probe:
        seen.append(saved(d))
        return GOOD

    run_gate(d, peek)

    assert seen[0]["passed"] is False and seen[0]["checks"] == [{"ok": False, "line": "gate did not finish"}]
    assert saved(d)["passed"] is True


def test_a_crash_leaves_a_failed_result_even_over_an_old_pass(tmp_path):
    d = folder(tmp_path)
    run_gate(d)
    assert saved(d)["passed"] is True

    def boom(_path: Path) -> Probe:
        raise OSError("disk went away")

    code = run_gate(d, boom)

    qa = saved(d)
    assert code == 1 and qa["passed"] is False
    assert any("could not be checked: OSError: disk went away" in c["line"] for c in qa["checks"])


def test_an_error_outside_the_checks_is_still_written_as_a_failed_result(tmp_path, monkeypatch):
    d = folder(tmp_path)
    def broken(_render):
        raise RuntimeError("log folder is locked")

    monkeypatch.setattr(qa_gate, "short_log_text", broken)

    code = run_gate(d)

    qa = saved(d)
    assert code == 1 and qa["passed"] is False
    assert qa["checks"] == [{"ok": False, "line": "gate crashed: RuntimeError: log folder is locked"}]


def test_the_files_are_named_as_they_were_before_the_checks_ran(tmp_path):
    d = folder(tmp_path)
    before = (d / "render" / "short-1.mp4").stat()

    def rewrite(path: Path) -> Probe:
        path.write_bytes(b"rendered again while the gate ran" * 10)
        return GOOD

    run_gate(d, rewrite)

    first = saved(d)["files"][0]
    assert first["size"] == before.st_size and first["mtime"] == before.st_mtime


def test_file_stamps_name_size_and_mtime(tmp_path):
    path = tmp_path / "short-1.mp4"
    path.write_bytes(b"abc")

    assert file_stamps([path]) == [{"name": "short-1.mp4", "size": 3, "mtime": path.stat().st_mtime}]


def test_a_short_with_no_music_line_fails_the_gate_with_not_measured(tmp_path, capsys):
    d = folder(tmp_path, log="short-1 music 12.0 dB under the voice\n")

    code = run_gate(d)

    assert code == 1 and "FAIL short-2.mp4 music not measured" in capsys.readouterr().out


def test_a_missing_shorts_log_fails_every_music_check(tmp_path):
    d = folder(tmp_path)
    (d / "render" / "shorts.log").unlink()

    code = run_gate(d)

    assert code == 1
    assert [c["line"] for c in saved(d)["checks"] if not c["ok"]] == [
        "short-1.mp4 music not measured", "short-2.mp4 music not measured"]
