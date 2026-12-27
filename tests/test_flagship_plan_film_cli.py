"""tools/flagship/plan_film.py: reads a film's files, validates before it writes, writes via temp files."""

import importlib.util
import json
import wave
from pathlib import Path
from types import ModuleType

import pytest

from clipnet.flagship.episode import frames
from tests.plan_film_helpers import BRAND, EP, LINES, SR, film, snapshot, write_tree

CLI = Path(__file__).resolve().parents[1] / "tools" / "flagship" / "plan_film.py"
ARGS = [BRAND, EP]


@pytest.fixture(scope="module")
def plan_film() -> ModuleType:
    spec = importlib.util.spec_from_file_location("plan_film_cli", CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def folders(root: Path, var: Path) -> tuple[Path, Path, Path]:
    return var / "episodes" / f"{BRAND}-{EP}", root / "video/src/brands" / BRAND / "episodes", var / "tmp"


def test_problems_stop_the_planner_before_it_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path, film(lines=118))  # the recording has 40
    with pytest.raises(SystemExit) as stop:
        plan_film.main(ARGS, root=root, var=var)
    assert stop.value.code == 1
    episode, out, _ = folders(root, var)
    assert not (episode / "plan.json").exists() and not (episode / "voice.wav").exists()
    assert not (episode / "shorts.json").exists() and not out.exists()
    assert "film.json was written for 118 narration lines, the recording has 40" in capsys.readouterr().out


def test_unreadable_files_are_listed_before_the_film_is_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    the_film = film()
    the_film["holds"][0]["at"] = "L30"
    root, var = write_tree(tmp_path, the_film)
    (var / "episodes" / f"{BRAND}-{EP}" / "words.json").unlink()
    with pytest.raises(SystemExit):
        plan_film.main(ARGS, root=root, var=var)
    out = capsys.readouterr().out.splitlines()
    assert any("words.json" in x for x in out)
    assert len(out) == 1  # the film is only checked once every file could be read


def test_a_film_with_several_problems_lists_them_all(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    the_film = film(brand="other")
    the_film["holds"][0]["at"] = "L30"
    root, var = write_tree(tmp_path, the_film)
    with pytest.raises(SystemExit):
        plan_film.main(ARGS, root=root, var=var)
    out = capsys.readouterr().out.splitlines()
    assert "film.json is for brand 'other', not 'orbit'" in out
    assert any(x.startswith("hold 1 is centred") for x in out)


def test_the_episode_in_film_json_must_match_the_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path, film(ep="ep09"))
    with pytest.raises(SystemExit):
        plan_film.main(ARGS, root=root, var=var)
    assert "film.json is for episode 'ep09', not 'ep05'" in capsys.readouterr().out


def test_missing_and_unreadable_files_are_problems_not_tracebacks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path)
    episode = var / "episodes" / f"{BRAND}-{EP}"
    (episode / "cold.json").unlink()
    (episode / "narration.wav").unlink()
    (episode / "lines.json").write_text("{not json", encoding="utf-8")
    (root / f"video/src/brands/{BRAND}/sound.json").unlink()
    with pytest.raises(SystemExit):
        plan_film.main(ARGS, root=root, var=var)
    out = capsys.readouterr().out
    for name in ("cold.json", "narration.wav", "lines.json", "sound.json"):
        assert name in out
    assert "Traceback" not in out


@pytest.mark.parametrize("brand,ep", [("../x", "ep05"), ("orbit", "a b"), ("orbit", "")])
def test_unsafe_names_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType, brand: str, ep: str
) -> None:
    root, var = write_tree(tmp_path)
    with pytest.raises(SystemExit) as stop:
        plan_film.main([brand, ep], root=root, var=var)
    assert stop.value.code == 2 and "letters, digits" in capsys.readouterr().out


def test_a_run_writes_the_plan_the_voice_the_shorts_and_both_typescript_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path)
    assert plan_film.main(ARGS, root=root, var=var) == 0
    episode, out, _ = folders(root, var)
    plan = json.loads((episode / "plan.json").read_text(encoding="utf-8"))
    assert list(plan) == ["fps", "seconds", "lines", "words", "sfx", "ambience", "music", "holds"]
    assert len(plan["holds"]) == 3 and plan["lines"][0]["start"] == 0.6
    shorts = json.loads((episode / "shorts.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in shorts] == ["short-1", "short-2"] and all("words" not in s for s in shorts)
    with wave.open(str(episode / "voice.wav")) as w:
        assert w.getframerate() == SR and w.getnframes() == 2000 + round(0.6 * SR) + round(3.6 * SR)
    ts = (out / "ep05.ts").read_text(encoding="utf-8")
    assert ts.startswith("// Generated by tools/flagship/plan_film.py") and "export const EP05: Film = " in ts
    short_ts = (out / "ep05-shorts.ts").read_text(encoding="utf-8")
    assert "export const EP05_SHORTS: ShortProps[] = " in short_ts
    assert '"audio": "episodes/orbit-ep05/short-1.m4a"' in short_ts
    assert sorted(p.name for p in out.iterdir()) == ["ep05-shorts.ts", "ep05.ts"]
    assert not list(episode.glob("*.tmp"))
    capsys.readouterr()


def test_every_file_it_writes_has_unix_line_endings(tmp_path: Path, plan_film: ModuleType) -> None:
    root, var = write_tree(tmp_path)
    plan_film.main(ARGS, root=root, var=var)
    episode, out, _ = folders(root, var)
    for path in (episode / "plan.json", episode / "shorts.json", out / "ep05.ts", out / "ep05-shorts.ts"):
        assert b"\r" not in path.read_bytes(), path.name


def test_a_run_prints_the_old_planners_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path)
    plan_film.main(ARGS, root=root, var=var)
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("3 scenes, ") and out[0].endswith("3711 frames (123.7 s)")
    assert "  S1: lines 2-15, 41.5 s" in out and any(x.startswith("  shorts: [") for x in out)
    assert out[-1].startswith("  close ")


def test_a_second_run_replaces_the_first(tmp_path: Path, plan_film: ModuleType) -> None:
    root, var = write_tree(tmp_path)
    plan_film.main(ARGS, root=root, var=var)
    episode, out, _ = folders(root, var)
    (episode / "plan.json").write_text("old", encoding="utf-8")
    (out / "ep05.ts").write_text("old", encoding="utf-8")
    plan_film.main(ARGS, root=root, var=var)
    assert (episode / "plan.json").read_text(encoding="utf-8").startswith("{")
    assert (out / "ep05.ts").read_text(encoding="utf-8").startswith("// Generated")


def test_the_data_folder_comes_from_the_environment_when_none_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path)
    monkeypatch.setenv("CLIPNET_VAR", str(var))
    assert plan_film.main(ARGS, root=root) == 0
    assert (var / "episodes" / f"{BRAND}-{EP}" / "plan.json").exists()


def two_pieces(shape: str) -> dict:
    the_film = film(shape=shape)
    extra = {"id": "again", "type": "setpiece", "line": 36, "turn": "slide", "component": "A"}
    the_film["scenes"].append(extra)
    return the_film


def test_two_set_pieces_fail_a_new_shape_film(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path, two_pieces("floor"))
    with pytest.raises(SystemExit):
        plan_film.main(ARGS, root=root, var=var)
    assert "exactly one set piece" in capsys.readouterr().out


def test_check_with_a_recording_writes_only_the_resolved_film(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path)
    episode, out, tmp = folders(root, var)
    before = snapshot(episode, root / "video")
    assert plan_film.main([*ARGS, "--check"], root=root, var=var) == 0
    assert snapshot(episode, root / "video") == before
    target = tmp / "film-check" / f"{BRAND}-{EP}.json"
    out = capsys.readouterr().out
    assert str(target) in out and "no problems" in out
    resolved = json.loads(target.read_text(encoding="utf-8"))
    assert resolved["durationInFrames"] == 3711 and len(resolved["holds"]) == 3
    assert resolved["scenes"][0]["props"]["notes"][0]["at"] == frames(7.6)


def test_check_with_a_recording_fails_on_any_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    the_film = film()
    the_film["holds"][0]["at"] = "L30"
    root, var = write_tree(tmp_path, the_film)
    with pytest.raises(SystemExit) as stop:
        plan_film.main([*ARGS, "--check"], root=root, var=var)
    assert stop.value.code == 1 and "hold 1 is centred" in capsys.readouterr().out


def test_check_without_a_recording_counts_stand_in_lines_from_the_script(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path, recording=False)
    before = snapshot(root / "video", var)
    assert plan_film.main([*ARGS, "--check"], root=root, var=var) == 0
    out = capsys.readouterr().out
    assert "40 stand-in lines of 3.0 s from 2026-12-09-orbit-ep05-performance.md" in out
    target = var / "tmp/film-check" / f"{BRAND}-{EP}.json"
    resolved = json.loads(target.read_text(encoding="utf-8"))
    assert resolved["durationInFrames"] == frames(40 * 3.0 + 0.6 + 3.6)
    after = snapshot(root / "video", var)
    assert set(after) - set(before) == {str(target)} and all(after[k] == v for k, v in before.items())


def test_check_stand_in_timing_problems_wait_for_the_recording(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    the_film = film()
    the_film["holds"][0]["at"] = "L30"
    root, var = write_tree(tmp_path, the_film, recording=False)
    assert plan_film.main([*ARGS, "--check"], root=root, var=var) == 0
    out = capsys.readouterr().out
    assert "unchecked until recorded:" in out and "hold 1 is centred" in out
    assert out.index("unchecked until recorded:") < out.index("hold 1 is centred")


def test_check_stand_in_structure_problems_still_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    the_film = film()
    the_film["shorts"]["hooks"] = {"S1": ["a", "b"]}
    root, var = write_tree(tmp_path, the_film, recording=False)
    with pytest.raises(SystemExit) as stop:
        plan_film.main([*ARGS, "--check"], root=root, var=var)
    assert stop.value.code == 1 and "shorts has 1 hooks" in capsys.readouterr().out


def test_check_without_a_script_uses_the_lines_count_in_film_json_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path, recording=False, script=False)
    assert plan_film.main([*ARGS, "--check"], root=root, var=var) == 0
    assert "no performance script, so film.json's 40 lines" in capsys.readouterr().out


def test_check_takes_the_film_from_another_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path)
    other = tmp_path / "draft.json"
    other.write_text(json.dumps(film(lines=118)), encoding="utf-8")
    with pytest.raises(SystemExit):
        plan_film.main([*ARGS, "--check", "--film", str(other)], root=root, var=var)
    assert "118 narration lines" in capsys.readouterr().out


def test_film_path_without_check_is_refused(tmp_path: Path, plan_film: ModuleType) -> None:
    root, var = write_tree(tmp_path)
    with pytest.raises(SystemExit) as stop:
        plan_film.main([*ARGS, "--film", str(tmp_path / "x.json")], root=root, var=var)
    assert stop.value.code == 2


def test_a_lines_file_with_noise_still_plans(tmp_path: Path, plan_film: ModuleType) -> None:
    root, var = write_tree(tmp_path, lines=[{**x, "start": x["start"] + 0.05, "end": x["end"] + 0.05}
                                           for x in LINES])
    assert plan_film.main(ARGS, root=root, var=var) == 0


def _record_replaces(monkeypatch: pytest.MonkeyPatch, plan_film: ModuleType,
                     fail_at: int | None = None) -> list[str]:
    """Wrap os.replace in the CLI: log each target's name, and raise OSError on call number `fail_at`."""
    real, names = plan_film.os.replace, []

    def replace(src: str, dst: str) -> None:
        names.append(Path(dst).name)
        if len(names) == fail_at:
            raise OSError("disk full")
        real(src, dst)

    monkeypatch.setattr(plan_film.os, "replace", replace)
    return names


def test_plan_json_is_replaced_last_because_it_marks_the_step_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path)
    names = _record_replaces(monkeypatch, plan_film)
    assert plan_film.main(ARGS, root=root, var=var) == 0
    assert names == ["voice.wav", "shorts.json", f"{EP}.ts", f"{EP}-shorts.ts", "plan.json"]


@pytest.mark.parametrize("position", [1, 2, 3, 4, 5])
def test_a_replace_that_fails_leaves_no_temp_file_and_no_plan_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan_film: ModuleType, position: int
) -> None:
    root, var = write_tree(tmp_path)
    episode, out, _ = folders(root, var)
    (episode / "plan.json").write_text('{"stale": true}', encoding="utf-8")  # an earlier run's plan
    _record_replaces(monkeypatch, plan_film, fail_at=position)
    with pytest.raises(OSError, match="disk full"):
        plan_film.main(ARGS, root=root, var=var)
    assert not list(episode.glob("*.tmp")) and not list(out.glob("*.tmp"))
    assert not (episode / "plan.json").exists()


def test_stand_in_writes_a_films_scene_files_and_nothing_else(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType
) -> None:
    root, var = write_tree(tmp_path, recording=False)
    before = snapshot(root / "video", var)
    assert plan_film.main([*ARGS, "--stand-in"], root=root, var=var) == 0
    written = set(snapshot(root / "video", var)) - set(before)
    out = root / "video/src/brands" / BRAND / "episodes"
    assert written == {str(out / f"{EP}.ts"), str(out / f"{EP}-shorts.ts")}
    assert "durationInFrames" in (out / f"{EP}.ts").read_text(encoding="utf-8")
    assert not (var / "episodes" / f"{BRAND}-{EP}" / "plan.json").exists()
