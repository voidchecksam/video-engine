"""tools/flagship/plan_film.py on roster films: the brand's roster types, the film's footage, the early row
warning and the chapter summary. A film with no roster must come out exactly as before."""

import importlib.util
import json
import shutil
import wave
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

from tests.film_helpers import RECIPES
from tests.plan_film_helpers import fake_library
from tests.roster_fixtures import KINDS, roster_film

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "tools" / "flagship" / "plan_film.py"
BRAND, EP = "rostertest", "ep05"
ARGS = [BRAND, EP]
# a recorded film that passes: the first entry at 29.9 s, each hold on a board, the verdict 30 s
RECORDED_LINES = [10, 25, 32, 36, 42, 48, 52, 58, 70, 74, 80, 86, 90, 98, 110]
HOLD_LINES = (28, 63, 103)


@pytest.fixture(scope="module")
def plan_film() -> ModuleType:
    spec = importlib.util.spec_from_file_location("plan_film_roster", CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def beat_of(i: int) -> str:
    return "s1" if 2 <= i <= 15 else "s2" if 20 <= i <= 33 else "intro"


def recorded_film() -> dict:
    film = roster_film(5)
    for sc, line in zip(film["scenes"][1:], RECORDED_LINES, strict=True):
        sc["line"] = line
    film["holds"] = [{**h, "at": f"L{n}"} for h, n in zip(film["holds"], HOLD_LINES, strict=True)]
    return film


def write_wav(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(1000)
        w.writeframes(np.full(2000, 100, np.int16).tobytes())


def write_recording(episode: Path, n: int) -> None:
    lines = [{"i": i, "beat": beat_of(i), "text": f"Line {i}.", "start": 3.0 * i, "end": 3.0 * i + 2.5}
             for i in range(n)]
    put(episode / "lines.json", json.dumps(lines))
    put(episode / "words.json", "[]")
    put(episode / "cold.json", json.dumps({"S1": {"seconds": 4.0, "words": []},
                                           "S2": {"seconds": 3.5, "words": []}}))
    write_wav(episode / "narration.wav")


def write_tree(base: Path, film: dict | None = None, recording: bool = False, roster: str | None = None,
               footage: dict | None = None) -> tuple[Path, Path]:
    root, var = base / "root", base / "var"
    brand_dir = root / "video/src/brands" / BRAND
    the_film = film or roster_film(5)
    put(brand_dir / "films" / EP / "film.json", json.dumps(the_film))
    put(brand_dir / "sound.json", json.dumps(RECIPES))
    fake_library(root, the_film, RECIPES)
    put(brand_dir / "scenes/roster.json", roster if roster is not None else json.dumps(
        {"open": KINDS.open, "entry": KINDS.entry, "board": KINDS.board, "handoff": KINDS.handoff}))
    if footage is not None:
        put(brand_dir / "films" / EP / "footage.json", json.dumps(footage))
    (var / "episodes" / f"{BRAND}-{EP}").mkdir(parents=True)
    if recording:
        write_recording(var / "episodes" / f"{BRAND}-{EP}", the_film["lines"])
    return root, var


def run(plan_film: ModuleType, args: list[str], root: Path, var: Path) -> int:
    try:
        return plan_film.main(args, root=root, var=var)
    except SystemExit as stop:
        return int(stop.code)


def test_check_on_a_roster_film_with_bad_order_exits_1_and_names_the_scene(tmp_path, capsys, plan_film):
    film = roster_film(5)
    film["scenes"][2]["props"]["fill"] = "e4"
    root, var = write_tree(tmp_path, film)
    assert run(plan_film, [*ARGS, "--check"], root, var) == 1
    assert "scene 'b1' fills 'e4' before the chapter of entry 'e4'" in capsys.readouterr().out


def test_check_without_recording_lists_cold_open_under_unchecked(tmp_path, capsys, plan_film):
    root, var = write_tree(tmp_path)
    assert run(plan_film, [*ARGS, "--check"], root, var) == 0
    out = capsys.readouterr().out
    assert "unchecked until recorded:" in out and "the cold open runs" in out
    assert out.index("unchecked until recorded:") < out.index("the cold open runs")


def test_check_with_a_recording_fails_a_long_cold_open(tmp_path, capsys, plan_film):
    root, var = write_tree(tmp_path, roster_film(5), recording=True)
    assert run(plan_film, [*ARGS, "--check"], root, var) == 1
    assert "the cold open runs 59.9 s before the first entry; at most 45" in capsys.readouterr().out


def test_check_refuses_an_uncredited_gameplay_clip(tmp_path, capsys, plan_film):
    film = roster_film(5)
    film["scenes"][1]["props"]["clip"] = {"src": "footage/g/a.mp4", "from": 0, "until": 5}
    footage = {"footage/g/a.mp4": {"kind": "gameplay", "channel": "Some Player", "title": "t",
                                   "url": "https://example.invalid/v", "commentary": False}}
    root, var = write_tree(tmp_path, film, footage=footage)
    put(root / "video/public/footage/g/a.mp4", "x")
    assert run(plan_film, [*ARGS, "--check"], root, var) == 1
    assert "scene 'x1': clip 'footage/g/a.mp4' needs the credit 'Some Player'" in capsys.readouterr().out


def test_an_unreadable_footage_json_is_a_hard_problem(tmp_path, capsys, plan_film):
    root, var = write_tree(tmp_path)
    put(root / "video/src/brands" / BRAND / "films" / EP / "footage.json", "{nope")
    assert run(plan_film, [*ARGS, "--check"], root, var) == 1
    assert "footage.json cannot be read" in capsys.readouterr().out


def test_unreadable_roster_json_is_a_hard_problem(tmp_path, capsys, plan_film):
    root, var = write_tree(tmp_path, roster='{"open": "welcome"}')
    assert run(plan_film, [*ARGS, "--check"], root, var) == 1
    assert "scenes/roster.json must name four different" in capsys.readouterr().out


def previous_film(var: Path, ep: str, film: dict) -> None:
    folder = var / "evidence" / BRAND / ep
    put(folder / "film.json", json.dumps({**film, "ep": ep}))
    lines = [{"i": i, "start": 3.0 * i, "end": 3.0 * i + 2.5} for i in range(film["lines"])]
    put(folder / "plan.json", json.dumps({"lines": lines, "seconds": 3.0 * film["lines"] + 3.6}))
    put(folder / "row.json", json.dumps({"passed": True, "made_at": "2026-12-10T00:00:00+00:00"}))
    (folder / "row.jpg").write_bytes(b"\xff")


def test_early_row_warning_never_changes_the_exit_code(tmp_path, capsys, plan_film):
    root, var = write_tree(tmp_path)
    previous_film(var, "ep04", roster_film(5))
    assert run(plan_film, [*ARGS, "--check"], root, var) == 0
    out = capsys.readouterr().out.splitlines()
    early = [x for x in out if x.startswith("row check (early, never fails): ")]
    assert any("same scene types in the same order as ep04" in x for x in early)
    assert any("set piece 'Verdict' was already shown in ep04" in x for x in early)


def test_no_early_row_lines_without_previous_films(tmp_path, capsys, plan_film):
    root, var = write_tree(tmp_path)
    assert run(plan_film, [*ARGS, "--check"], root, var) == 0
    assert "row check" not in capsys.readouterr().out


def test_a_real_plan_run_prints_the_chapters(tmp_path, capsys, plan_film):
    root, var = write_tree(tmp_path, recorded_film(), recording=True)
    assert run(plan_film, ARGS, root, var) == 0
    out = capsys.readouterr().out.splitlines()
    assert "cold open 29.9 s, verdict 30.2 s" in out
    assert [x.split(":")[0] for x in out if x.startswith("  chapter ")] == [
        f"  chapter e{k}" for k in range(1, 6)]
    film_ts = (root / "video/src/brands" / BRAND / "episodes" / f"{EP}.ts").read_text(encoding="utf-8")
    data = json.loads(film_ts.split(": Film = ", 1)[1].rstrip().rstrip(";"))
    assert [s["id"] for s in data["roster"]["timeline"]] == ["e1", "e2", "e3", "e4", "e5"]


# ---- a film with no roster: the roster code must not change a thing ----

def orbit_tree(base: Path, recording: bool) -> tuple[Path, Path]:
    root, var = base / "root", base / "var"
    src = REPO / "video/src/brands/orbit"
    for rel in ("films/ep05/film.json", "sound.json"):
        put(root / "video/src/brands/orbit" / rel, (src / rel).read_text(encoding="utf-8"))
    script = next((REPO / "docs/episodes").glob("*-orbit-ep05-performance.md"))
    put(root / "docs/episodes" / script.name, script.read_text(encoding="utf-8"))
    episode = var / "episodes/orbit-ep05"
    episode.mkdir(parents=True)
    if recording:
        for name in ("lines.json", "words.json", "cold.json"):
            shutil.copyfile(REPO / "var/episodes/orbit-ep05" / name, episode / name)
        write_wav(episode / "narration.wav")
    return root, var
