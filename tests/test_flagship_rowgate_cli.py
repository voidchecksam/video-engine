"""tools/flagship/row_gate.py end to end on a temporary root and var, with a 3-second synthetic video."""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest

from clipnet.flagship.rowgate import evidence_dir
from clipnet.flagship.rowrun import gate

CLI = Path(__file__).resolve().parents[1] / "tools" / "flagship" / "row_gate.py"
BRAND = "orbit"
needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not on PATH")


@pytest.fixture(scope="module")
def row_gate() -> ModuleType:
    spec = importlib.util.spec_from_file_location("row_gate_cli", CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("synthetic") / "testsrc.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=160x90:rate=10",
                    "-pix_fmt", "yuv420p", str(path)], check=True, capture_output=True)
    return path


def make_film(root: Path, var: Path, video: Path, ep: str, types: list[str], piece: str,
              shape: str = "floor") -> None:
    scenes = [{"id": f"s{i}", "type": t, "line": i, "turn": "cut"} for i, t in enumerate(types)]
    for scene in scenes:
        if scene["type"] == "setpiece":
            scene["component"] = piece
    film_dir = root / "video/src/brands" / BRAND / "films" / ep
    film_dir.mkdir(parents=True, exist_ok=True)
    (film_dir / "film.json").write_text(json.dumps({"brand": BRAND, "ep": ep, "scenes": scenes}))
    folder = var / "episodes" / f"{BRAND}-{ep}"
    (folder / "render").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(video, folder / "render" / f"{ep}.mp4")
    lines = [{"i": i, "start": float(i), "end": i + 0.9} for i in range(3)]
    holds = [{"from": 0.2, "to": 0.4}, {"from": 1.2, "to": 1.4}, {"from": 2.2, "to": 2.4}]
    (folder / "plan.json").write_text(json.dumps({"seconds": 3.0, "lines": lines, "holds": holds}))
    stat = (folder / "render" / f"{ep}.mp4").stat()
    qa = {"shape": shape, "passed": True, "video_size": stat.st_size, "video_mtime": stat.st_mtime}
    (folder / "render" / "qa.json").write_text(json.dumps(qa))
    script_dir = root / "docs" / "episodes"
    script_dir.mkdir(parents=True, exist_ok=True)
    (script_dir / f"2026-12-10-{BRAND}-{ep}-performance.md").write_text("# script\n")


@pytest.fixture
def tree(tmp_path: Path, video: Path) -> tuple[Path, Path]:
    root, var = tmp_path / "root", tmp_path / "var"
    make_film(root, var, video, "ep01", ["sheet", "setpiece", "sheet"], "Walk")
    return root, var


def run_gate(row_gate: ModuleType, root: Path, var: Path, ep: str, *extra: str, **kw) -> int:
    return row_gate.main([BRAND, ep, *extra], root=root, var=var, **kw)


def row_json(var: Path, ep: str) -> dict:
    return json.loads((evidence_dir(var, BRAND, ep) / "row.json").read_text())


def pass_film(row_gate: ModuleType, root: Path, var: Path, ep: str) -> None:
    """Gate the film, have the final watch pass its sheet, and gate it again: it is now a previous film."""
    run_gate(row_gate, root, var, ep)
    verdict = {"verdict": "pass", "reason": "looks new", "sheet_sha256": row_json(var, ep)["sheet_sha256"]}
    (evidence_dir(var, BRAND, ep) / "row_verdict.json").write_text(json.dumps(verdict))
    assert run_gate(row_gate, root, var, ep) == 0


def size_of(path: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True, check=True).stdout.strip()
    w, h = out.split(",")
    return int(w), int(h)


@needs_ffmpeg
def test_gate_builds_the_row_and_waits_for_the_final_watch(row_gate, tree, capsys):
    root, var = tree
    assert run_gate(row_gate, root, var, "ep01") == 1
    dest = evidence_dir(var, BRAND, "ep01")
    row = row_json(var, "ep01")
    assert row["passed"] is False and row["previous"] == [] and len(row["frames"]) == 15
    watch = f"needs the final watch: look at {dest / 'sheet.jpg'} and write row_verdict.json"
    assert row["problems"] == [watch]
    assert row["sheet_sha256"] == hashlib.sha256((dest / "sheet.jpg").read_bytes()).hexdigest()
    assert size_of(dest / "row.jpg")[0] == 15 * 320
    assert size_of(dest / "sheet.jpg") == size_of(dest / "row.jpg")
    assert {"film.json", "plan.json", "qa.json", "row.jpg", "sheet.jpg", "row.json",
            "2026-12-10-orbit-ep01-performance.md"} <= {p.name for p in dest.iterdir()}
    assert "needs the final watch" in capsys.readouterr().out


@needs_ffmpeg
def test_a_final_watch_for_this_sheet_lets_the_film_through(row_gate, tree):
    root, var = tree
    run_gate(row_gate, root, var, "ep01")
    dest = evidence_dir(var, BRAND, "ep01")
    sha = row_json(var, "ep01")["sheet_sha256"]
    verdict = {"verdict": "pass", "reason": "first film of the channel", "sheet_sha256": sha}
    (dest / "row_verdict.json").write_text(json.dumps(verdict))
    assert run_gate(row_gate, root, var, "ep01") == 0
    assert row_json(var, "ep01")["passed"] is True and row_json(var, "ep01")["problems"] == []
    assert (dest / "row_verdict.json").exists()


@needs_ffmpeg
def test_a_second_film_sees_the_first_as_previous(row_gate, tree, video):
    root, var = tree
    pass_film(row_gate, root, var, "ep01")
    make_film(root, var, video, "ep02", ["map", "sheet", "setpiece"], "Canal")
    assert run_gate(row_gate, root, var, "ep02") == 1
    row = row_json(var, "ep02")
    assert row["previous"] == ["ep01"]
    dest = evidence_dir(var, BRAND, "ep02")
    assert size_of(dest / "sheet.jpg")[1] == 2 * size_of(dest / "row.jpg")[1]
    assert [p for p in row["problems"] if not p.startswith("needs the final watch")] == []


@needs_ffmpeg
def test_a_reused_set_piece_fails_the_gate(row_gate, tree, video, capsys):
    root, var = tree
    pass_film(row_gate, root, var, "ep01")
    make_film(root, var, video, "ep02", ["map", "sheet", "setpiece"], "Walk")
    assert run_gate(row_gate, root, var, "ep02") == 1
    assert "set piece 'Walk' was already shown in ep01" in row_json(var, "ep02")["problems"]
    assert "FAIL set piece 'Walk' was already shown in ep01" in capsys.readouterr().out


@needs_ffmpeg
def test_the_same_scene_types_in_the_same_order_fail_the_gate(row_gate, tree, video):
    root, var = tree
    make_film(root, var, video, "ep02", ["sheet", "map", "paper"], "-")
    pass_film(row_gate, root, var, "ep02")
    make_film(root, var, video, "ep03", ["sheet", "map", "paper"], "-")
    assert run_gate(row_gate, root, var, "ep03") == 1
    assert ("same scene types in the same order as ep02 for 100.0% of its length (limit 50%)"
            in row_json(var, "ep03")["problems"])


@needs_ffmpeg
def test_a_rerun_keeps_the_final_watch_valid_and_other_films_untouched(row_gate, tree, video):
    root, var = tree
    pass_film(row_gate, root, var, "ep01")
    first = evidence_dir(var, BRAND, "ep01")
    before = {p.name: p.read_bytes() for p in first.iterdir()}
    make_film(root, var, video, "ep02", ["map", "sheet", "setpiece"], "Canal")
    run_gate(row_gate, root, var, "ep02")
    run_gate(row_gate, root, var, "ep02")
    assert {p.name: p.read_bytes() for p in first.iterdir()} == before
    sha = row_json(var, "ep02")["sheet_sha256"]
    (evidence_dir(var, BRAND, "ep02") / "row_verdict.json").write_text(json.dumps(
        {"verdict": "pass", "reason": "different maps", "sheet_sha256": sha}))
    assert run_gate(row_gate, root, var, "ep02") == 0


@needs_ffmpeg
def test_a_failing_ffmpeg_is_a_problem_not_a_traceback(row_gate, tree, capsys):
    root, var = tree
    real = subprocess.run

    def run(argv, **kw):
        if argv[0] == "ffmpeg":
            return subprocess.CompletedProcess(argv, 1, "", "Invalid data found when processing input\n")
        return real(argv, **kw)

    assert run_gate(row_gate, root, var, "ep01", run=run) == 1
    row = row_json(var, "ep01")
    assert row["passed"] is False and any("ffmpeg" in p for p in row["problems"])
    assert "FAIL" in capsys.readouterr().out
    assert not (evidence_dir(var, BRAND, "ep01") / "sheet.jpg").exists()


def test_ffmpeg_missing_from_the_machine_is_a_problem(row_gate, tmp_path):
    root, var = tmp_path / "root", tmp_path / "var"
    dummy = tmp_path / "dummy.mp4"
    dummy.write_bytes(b"not a video")
    make_film(root, var, dummy, "ep01", ["sheet", "setpiece", "sheet"], "Walk")

    def run(argv, **kw):
        raise FileNotFoundError(argv[0])

    assert run_gate(row_gate, root, var, "ep01", run=run) == 1
    assert any("ffprobe" in p for p in row_json(var, "ep01")["problems"])


@needs_ffmpeg
def test_a_gate_that_crashes_never_leaves_an_old_pass(row_gate, tree):
    root, var = tree
    pass_film(row_gate, root, var, "ep01")
    assert row_json(var, "ep01")["passed"] is True

    def run(argv, **kw):
        raise RuntimeError("the gate crashed")

    with pytest.raises(RuntimeError, match="crashed"):
        run_gate(row_gate, root, var, "ep01", run=run)
    row = row_json(var, "ep01")
    assert row["passed"] is False and row["problems"] == ["the gate did not finish"]


@needs_ffmpeg
def test_missing_inputs_are_problems(row_gate, tree):
    root, var = tree
    (var / "episodes" / f"{BRAND}-ep01" / "plan.json").unlink()
    assert run_gate(row_gate, root, var, "ep01") == 1
    assert any("plan.json" in p for p in row_json(var, "ep01")["problems"])


@needs_ffmpeg
def test_temp_files_are_removed(row_gate, tree):
    root, var = tree
    run_gate(row_gate, root, var, "ep01")
    assert list((var / "tmp" / "rowgate").iterdir()) == []


@needs_ffmpeg
def test_backfill_saves_fifteen_evenly_spaced_frames_and_runs_no_checks(row_gate, tmp_path, video):
    var = tmp_path / "var"
    assert row_gate.main([BRAND, "ep01", "--backfill", str(video)], root=tmp_path / "root", var=var) == 0
    dest = evidence_dir(var, BRAND, "ep01")
    row = row_json(var, "ep01")
    assert row["passed"] is None and row["backfill"] is True and row["problems"] == []
    assert row["frames"] == pytest.approx([3.0 * (k + 1) / 16 for k in range(15)], abs=0.01)
    assert size_of(dest / "row.jpg")[0] == 15 * 320
    assert sorted(p.name for p in dest.iterdir()) == ["row.jpg", "row.json"]


@needs_ffmpeg
def test_a_backfilled_film_is_a_previous_film_without_a_structure(row_gate, tree, video):
    root, var = tree
    other = var.parent / "old.mp4"
    shutil.copyfile(video, other)
    assert row_gate.main([BRAND, "ep00", "--backfill", str(other)], root=root, var=var) == 0
    run_gate(row_gate, root, var, "ep01")
    row = row_json(var, "ep01")
    assert row["previous"] == ["ep00"]
    assert not any("same scene types" in p for p in row["problems"])


@needs_ffmpeg
def test_backfill_will_not_overwrite_a_gate_result(row_gate, tree, video):
    root, var = tree
    run_gate(row_gate, root, var, "ep01")
    assert row_gate.main([BRAND, "ep01", "--backfill", str(video)], root=root, var=var) == 1
    assert row_json(var, "ep01")["passed"] is False


def test_backfill_of_a_missing_video_is_a_problem(row_gate, tmp_path, capsys):
    missing = str(tmp_path / "nope.mp4")
    code = row_gate.main([BRAND, "ep01", "--backfill", missing], root=tmp_path, var=tmp_path / "v")
    assert code == 1 and "nope.mp4" in capsys.readouterr().out


@pytest.mark.parametrize("brand,ep", [("../x", "ep01"), ("orbit", "ep 01"), ("orbit", "a/b")])
def test_unsafe_names_are_refused_before_anything_is_written(row_gate, tmp_path, brand, ep):
    assert row_gate.main([brand, ep], root=tmp_path, var=tmp_path / "v") == 2
    assert not (tmp_path / "v").exists()


# ---- which films count as previous, end to end -----------------------------------------------------------

@needs_ffmpeg
def test_a_remade_film_is_not_refused_for_resembling_its_failed_first_version(row_gate, tree, video):
    root, var = tree
    run_gate(row_gate, root, var, "ep01")                                   # never passes: no final watch
    make_film(root, var, video, "ep01-v2", ["sheet", "setpiece", "sheet"], "Walk")
    assert run_gate(row_gate, root, var, "ep01-v2") == 1
    row = row_json(var, "ep01-v2")
    assert row["previous"] == []
    assert [p for p in row["problems"] if not p.startswith("needs the final watch")] == []


@needs_ffmpeg
def test_a_remade_film_is_not_compared_with_its_passed_first_version(row_gate, tree, video):
    root, var = tree
    pass_film(row_gate, root, var, "ep01")
    make_film(root, var, video, "ep01-v2", ["sheet", "setpiece", "sheet"], "Walk")
    run_gate(row_gate, root, var, "ep01-v2")
    row = row_json(var, "ep01-v2")
    assert row["previous"] == []
    assert [p for p in row["problems"] if not p.startswith("needs the final watch")] == []


@needs_ffmpeg
def test_a_later_film_sees_only_the_newest_version_of_an_earlier_one(row_gate, tree, video):
    root, var = tree
    pass_film(row_gate, root, var, "ep01")
    make_film(root, var, video, "ep01-v2", ["map", "sheet", "setpiece"], "Canal")
    pass_film(row_gate, root, var, "ep01-v2")
    make_film(root, var, video, "ep02", ["paper", "map", "setpiece"], "Mine")
    run_gate(row_gate, root, var, "ep02")
    assert row_json(var, "ep02")["previous"] == ["ep01-v2"]


@needs_ffmpeg
def test_a_failed_film_is_never_on_a_later_sheet(row_gate, tree, video):
    root, var = tree
    run_gate(row_gate, root, var, "ep01")
    make_film(root, var, video, "ep02", ["map", "sheet", "setpiece"], "Canal")
    run_gate(row_gate, root, var, "ep02")
    dest = evidence_dir(var, BRAND, "ep02")
    assert row_json(var, "ep02")["previous"] == []
    assert size_of(dest / "sheet.jpg") == size_of(dest / "row.jpg")


@needs_ffmpeg
def test_the_sheet_shows_at_most_the_five_newest_previous_films(row_gate, tree, video):
    root, var = tree
    now = datetime.now(UTC).timestamp()
    for n in range(6):
        old = var.parent / f"old{n}.mp4"
        shutil.copyfile(video, old)
        os.utime(old, (now - 1000 + n, now - 1000 + n))
        assert row_gate.main([BRAND, f"old{n}", "--backfill", str(old)], root=root, var=var) == 0
    run_gate(row_gate, root, var, "ep01")
    dest = evidence_dir(var, BRAND, "ep01")
    assert row_json(var, "ep01")["previous"] == ["old5", "old4", "old3", "old2", "old1"]
    assert size_of(dest / "sheet.jpg")[1] == 6 * size_of(dest / "row.jpg")[1]


# ---- made_at, checked_at and the video the pass belongs to -----------------------------------------------

@needs_ffmpeg
def test_made_at_is_kept_on_every_run_and_checked_at_moves(tree):
    root, var = tree
    first = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    gate(BRAND, "ep01", root, var, now=first)
    gate(BRAND, "ep01", root, var, now=first + timedelta(days=3))
    row = row_json(var, "ep01")
    assert row["made_at"] == first.isoformat()
    assert row["checked_at"] == (first + timedelta(days=3)).isoformat()


@needs_ffmpeg
def test_the_row_names_the_video_it_was_made_from(row_gate, tree):
    root, var = tree
    run_gate(row_gate, root, var, "ep01")
    stat = (var / "episodes" / f"{BRAND}-ep01" / "render" / "ep01.mp4").stat()
    row = row_json(var, "ep01")
    assert row["video_size"] == stat.st_size and row["video_mtime"] == stat.st_mtime


@needs_ffmpeg
def test_a_film_with_other_pictures_needs_a_new_final_watch(row_gate, tree):
    root, var = tree
    pass_film(row_gate, root, var, "ep01")
    folder = var / "episodes" / f"{BRAND}-ep01"
    other = var.parent / "bars.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "smptebars=duration=3:size=160x90:rate=10",
                    "-pix_fmt", "yuv420p", str(other)], check=True, capture_output=True)
    shutil.copyfile(other, folder / "render" / "ep01.mp4")
    assert run_gate(row_gate, root, var, "ep01") == 1
    assert "the final watch was written for a different contact sheet" in row_json(var, "ep01")["problems"]


@needs_ffmpeg
def test_backfill_keeps_the_first_made_at_and_records_the_video(row_gate, tmp_path, video):
    var = tmp_path / "var"
    row_gate.main([BRAND, "ep01", "--backfill", str(video)], root=tmp_path, var=var)
    first = row_json(var, "ep01")["made_at"]
    row_gate.main([BRAND, "ep01", "--backfill", str(video)], root=tmp_path, var=var)
    row = row_json(var, "ep01")
    assert row["made_at"] == first and row["checked_at"] >= first
    assert row["video_size"] == video.stat().st_size
