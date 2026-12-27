"""Tests read no settings from this computer: the data folder and engine.toml of the repository are not theirs."""
from __future__ import annotations

import pytest

from clipnet import settings


@pytest.fixture(autouse=True)
def _clean_settings(monkeypatch: pytest.MonkeyPatch):
    for name in settings.KEYS.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings, "CONFIG", "engine.test.toml")
