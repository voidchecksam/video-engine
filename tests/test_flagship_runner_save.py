"""Windows refuses to replace state.json for a moment while anything has it open: a run must not die of that."""
import json

import pytest

from clipnet.flagship import runner


def _busy(times: int, real):
    calls = {"n": 0}

    def replace(src, dst):
        calls["n"] += 1
        if calls["n"] <= times:
            raise PermissionError(5, "Access is denied")
        real(src, dst)
    return replace


def test_saving_state_waits_for_a_reader_to_let_go(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "REPLACE_WAIT_S", 0)
    monkeypatch.setattr(runner.os, "replace", _busy(3, runner.os.replace))
    runner._save_state(tmp_path / "state.json", {"mix": {"status": "ok"}})
    assert json.loads((tmp_path / "state.json").read_text())["mix"]["status"] == "ok"


def test_a_file_that_stays_locked_is_still_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "REPLACE_WAIT_S", 0)
    monkeypatch.setattr(runner.os, "replace", _busy(10_000, runner.os.replace))
    with pytest.raises(PermissionError):
        runner._save_state(tmp_path / "state.json", {})
