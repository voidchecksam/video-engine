"""A layer that is not ready when a frame is captured shows up as a few dark or bright frames. They must never ship."""
from __future__ import annotations

import numpy as np

from clipnet.flagship.flicker import flashes, unexplained


def steady(n: int = 200, level: float = 80.0) -> np.ndarray:
    return np.full(n, level, np.float32)


def test_a_steady_picture_has_no_flashes() -> None:
    assert flashes(steady()) == []


def test_a_few_dark_frames_are_one_flash() -> None:
    m = steady()
    m[100:104] = 4.0
    assert flashes(m) == [(100, 103)]


def test_a_bright_frame_is_a_flash_too() -> None:
    m = steady()
    m[60] = 180.0
    assert flashes(m) == [(60, 60)]


def test_a_cut_to_a_darker_scene_is_not_a_flash() -> None:
    m = np.concatenate([steady(100, 120.0), steady(100, 20.0)])
    assert flashes(m) == []


def test_a_slow_fade_is_not_a_flash() -> None:
    assert flashes(np.linspace(120, 10, 200, dtype=np.float32)) == []


def test_flashes_on_planned_turns_are_explained_and_the_rest_are_not() -> None:
    found = [(100, 103), (150, 152)]
    assert unexplained(found, turns=[98], reach=20) == [(150, 152)]
    assert unexplained(found, turns=[], reach=20) == found
