"""The mascot's mouth follows the narration: open on syllables, shut in the pauses, no flicker."""
from __future__ import annotations

import numpy as np

from clipnet.flagship.mouth import mouth_track

SR, FPS = 48000, 30


def voice(seconds: float, level: float = 0.2) -> np.ndarray:
    """A buzzy tone with four syllables a second, which is how speech energy moves."""
    t = np.arange(int(seconds * SR)) / SR
    return level * np.sin(2 * np.pi * 180 * t) * np.clip(np.sin(2 * np.pi * 4 * t), 0, 1)


def levels(track: str) -> np.ndarray:
    return np.array([int(c) for c in track])


def test_one_digit_per_frame() -> None:
    track = mouth_track(voice(2.0), SR, FPS, 75)
    assert len(track) == 75 and track.isdigit()


def test_silence_keeps_the_mouth_shut() -> None:
    assert set(mouth_track(np.zeros(SR), SR, FPS, 30)) == {"0"}


def test_pause_between_lines_closes_the_mouth() -> None:
    x = np.concatenate([voice(1.0), np.zeros(SR), voice(1.0)])
    lv = levels(mouth_track(x, SR, FPS, 90))
    assert lv[:28].max() >= 7 and lv[62:88].max() >= 7
    assert lv[40:56].max() == 0


def test_room_noise_is_not_speech() -> None:
    noise = np.random.default_rng(1).normal(0, 0.0012, SR)
    lv = levels(mouth_track(np.concatenate([voice(1.0), noise]), SR, FPS, 60))
    assert lv[40:].max() == 0


def test_mouth_moves_with_syllables_not_held_open() -> None:
    lv = levels(mouth_track(voice(3.0), SR, FPS, 90))
    assert lv.max() >= 7 and lv[10:80].min() <= 2


def test_quiet_take_still_moves_the_mouth() -> None:
    assert levels(mouth_track(voice(2.0, 0.03), SR, FPS, 60)).max() >= 7


def test_no_single_frame_jump_bigger_than_six() -> None:
    lv = levels(mouth_track(voice(3.0), SR, FPS, 90))
    assert np.abs(np.diff(lv)).max() <= 6


def test_frames_past_the_audio_are_shut() -> None:
    assert mouth_track(voice(1.0), SR, FPS, 60)[40:] == "0" * 20
