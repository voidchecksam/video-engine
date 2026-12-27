"""qa_gate.py and the folders it is pointed at: a re-rendered film in a `-v...` folder is checked as its base
episode's shape, and `--shorts-only` refuses a folder that is not a Shorts folder."""
import json
from pathlib import Path

import pytest

from clipnet.flagship.qa import write_result
from clipnet.flagship.runner import base_episode
from tools.flagship import qa_gate


def put_film(root: Path, brand: str, ep: str, shape: str) -> None:
    path = root / "video/src/brands" / brand / "films" / ep / "film.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"brand": brand, "ep": ep, "shape": shape, "composition": "Comp"}),
                    encoding="utf-8")


def folder(tmp_path: Path, name: str, video: str) -> Path:
    d = tmp_path / "var" / name
    (d / "render").mkdir(parents=True)
    (d / "render" / video).write_bytes(b"x" * 10)
    return d


def saved(d: Path) -> dict:
    return json.loads((d / "render" / "qa.json").read_text(encoding="utf-8"))


# --- the base episode ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("part,base", [
    ("ep05-v2", "ep05"), ("ep05-v2a", "ep05"), ("ep05-v10b", "ep05"), ("proof-v3", "proof"),
    ("ep05", "ep05"), ("proof", "proof"), ("ep05-v", "ep05"), ("ep05-final", "ep05"),
    ("ep05-v2-v3", "ep05")])
def test_base_episode_drops_whatever_follows_the_ep_number(part, base):
    assert base_episode(part) == base


# --- a film re-rendered in a -v folder ---------------------------------------------------------------------

def test_a_v_folder_is_checked_as_the_shape_of_its_base_episode(tmp_path):
    put_film(tmp_path / "root", "orbit", "ep05", "floor")
    d = folder(tmp_path, "orbit-ep05-v2", "ep05-v2.mp4")
    seen = []

    def checker(_d, video, shape):
        seen.append((video.name, shape))
        return [(True, "ok")]

    code = qa_gate.main([str(d)], checker=checker, root=tmp_path / "root")

    assert code == 0 and seen == [("ep05-v2.mp4", "floor")]
    assert saved(d)["shape"] == "floor"


def test_a_given_shape_that_differs_from_the_base_episodes_is_still_an_argument_error(tmp_path, capsys):
    put_film(tmp_path / "root", "orbit", "ep05", "floor")
    d = folder(tmp_path, "orbit-ep05-v2", "ep05-v2.mp4")

    with pytest.raises(SystemExit) as stop:
        qa_gate.main([str(d), "--shape", "spotlight"], checker=lambda *_a: [(True, "ok")], root=tmp_path / "root")

    assert stop.value.code == 2 and not (d / "render" / "qa.json").exists()
    assert "--shape spotlight differs from the shape floor in film.json" in capsys.readouterr().err


# --- --shorts-only refuses what is not a Shorts folder -----------------------------------------------------

def refused(d: Path, capsys, fragment: str) -> None:
    with pytest.raises(SystemExit) as stop:
        qa_gate.main([str(d), "--shorts-only"], prober=lambda _p: pytest.fail("nothing may be measured"))

    assert stop.value.code == 2 and fragment in capsys.readouterr().err


def test_shorts_only_refuses_a_folder_whose_result_is_a_films(tmp_path, capsys):
    d = folder(tmp_path, "orbit-ep04", "ep04.mp4")
    (d / "render" / "short-1.mp4").write_bytes(b"short")
    write_result(d / "render" / "qa.json", "floor", d / "render" / "ep04.mp4", [(True, "length ok")])
    before = (d / "render" / "qa.json").read_bytes()

    refused(d, capsys, "holds a film result")

    assert (d / "render" / "qa.json").read_bytes() == before


def test_shorts_only_refuses_a_folder_without_a_render_folder_and_creates_nothing(tmp_path, capsys):
    d = tmp_path / "var" / "orbit-ep04-v3"      # a mistyped path

    refused(d, capsys, "has no render folder")

    assert not d.exists()


def test_shorts_only_may_replace_an_earlier_shorts_result(tmp_path):
    d = folder(tmp_path, "orbit-ep04-v2", "short-1.mp4")
    (d / "render" / "shorts.log").write_text("short-1 music 12.0 dB under the voice\n", encoding="utf-8")
    (d / "render" / "qa.json").write_text(json.dumps({"kind": "shorts", "passed": False}), encoding="utf-8")

    code = qa_gate.main([str(d), "--shorts-only"], prober=lambda _p: qa_gate.Probe(
        1080, 1920, True, 30.0, ()))

    assert code == 0 and saved(d)["kind"] == "shorts" and saved(d)["passed"] is True


def test_shorts_only_may_overwrite_a_result_that_cannot_be_read(tmp_path):
    d = folder(tmp_path, "orbit-ep04-v2", "short-1.mp4")
    (d / "render" / "shorts.log").write_text("short-1 music 12.0 dB under the voice\n", encoding="utf-8")
    (d / "render" / "qa.json").write_text("{broken", encoding="utf-8")

    code = qa_gate.main([str(d), "--shorts-only"], prober=lambda _p: qa_gate.Probe(
        1080, 1920, True, 30.0, ()))

    assert code == 0 and saved(d)["kind"] == "shorts"
