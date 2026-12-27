"""A cue with no sound in the channel's kit or the shared folder is named before the render, not by the mix after it."""
from pathlib import Path

from clipnet.flagship.sound_check import sound_problems


def library(tmp_path: Path) -> Path:
    for rel in ("pop", "kits/ledger/cash"):
        (tmp_path / rel).mkdir(parents=True)
        (tmp_path / rel / "1.wav").write_bytes(b"x")
    (tmp_path / "kits/willow/print").mkdir(parents=True)
    (tmp_path / "kits/willow/print/1.wav").write_bytes(b"x")
    return tmp_path


RECIPES = {"turn": [{"cue": "pop", "offset": 0, "gain": -12}],
           "beats": {"till": [{"cue": "cash", "offset": 0, "gain": -12}], "bell": [{"cue": "gong", "offset": 0, "gain": -12}]}}


def film(**more):
    return {"scenes": [{"id": "open", "props": {"beats": [{"at": "L1", "beat": "till"}]}}], **more}


def test_every_cue_has_a_sound(tmp_path: Path) -> None:
    assert sound_problems(film(), RECIPES, "ledger", library(tmp_path)) == []


def test_ledger_ep06_a_cue_only_another_channel_has(tmp_path: Path) -> None:
    out = sound_problems(film(sounds=[{"at": "L1", "cue": "print", "gain": -12}]), RECIPES, "ledger", library(tmp_path))
    assert len(out) == 1 and "'print'" in out[0]


def test_a_beat_the_film_uses_is_checked_and_one_it_does_not_use_is_not(tmp_path: Path) -> None:
    used = {"scenes": [{"id": "open", "props": {"beats": [{"at": "L1", "beat": "bell"}]}}]}
    assert "'gong'" in sound_problems(used, RECIPES, "ledger", library(tmp_path))[0]


def test_no_library_or_a_broken_film_is_not_its_business(tmp_path: Path) -> None:
    assert sound_problems(film(), RECIPES, "ledger", tmp_path / "nowhere") == []
    assert sound_problems(None, None, "ledger", library(tmp_path)) == []
