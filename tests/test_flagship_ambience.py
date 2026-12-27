"""Generated ambience beds: deterministic, quiet at the edges, never clipping, and audible on a phone."""
from __future__ import annotations

import numpy as np
import pytest

from clipnet.flagship.ambience import KINDS, ambience, ambience_layer
from clipnet.flagship.mix import band_rms_db

SR = 48000


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_length_channels_and_headroom(kind: str) -> None:
    x = ambience(kind, 3.0, SR)
    assert x.shape == (3 * SR, 2)
    assert 0.05 < np.abs(x).max() <= 1.0


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_fades_in_and_out(kind: str) -> None:
    x = np.abs(ambience(kind, 4.0, SR))
    assert x[:480].max() < 0.05 and x[-480:].max() < 0.05


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_same_call_same_sound(kind: str) -> None:
    assert np.array_equal(ambience(kind, 1.5, SR), ambience(kind, 1.5, SR))


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_phone_band_has_something_in_it(kind: str) -> None:
    assert band_rms_db(ambience(kind, 3.0, SR), SR) > -45


def test_kinds_sound_different() -> None:
    a, b = ambience("wind", 2.0, SR), ambience("rain", 2.0, SR)
    assert not np.allclose(a, b, atol=0.05)


def test_unknown_kind_is_an_error() -> None:
    with pytest.raises(ValueError, match="ambience"):
        ambience("submarine", 1.0, SR)


def test_layer_places_beds_at_their_level() -> None:
    lay = ambience_layer([{"kind": "wind", "from": 1.0, "to": 3.0, "level": -30.0}], 5 * SR, SR)
    assert lay.shape == (5 * SR, 2)
    assert np.abs(lay[: SR // 2]).max() == 0 and np.abs(lay[4 * SR:]).max() == 0
    assert -33 < band_rms_db(lay[int(1.6 * SR):int(2.4 * SR)], SR) < -27


def test_bed_running_past_the_end_is_cut() -> None:
    lay = ambience_layer([{"kind": "rain", "from": 1.0, "to": 9.0, "level": -30.0}], 2 * SR, SR)
    assert lay.shape == (2 * SR, 2)


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_no_bed_whistles(kind: str) -> None:
    """A steady pitch above 2 kHz is what a listener calls piercing: none may stand 12 dB out of the air around it."""
    x = ambience(kind, 20, SR).mean(1).astype(np.float64)
    power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    bins = power[2000 * 20:12000 * 20].reshape(-1, 80).sum(1)          # 4 Hz each
    around = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(bins, 50, "edge"), 101), axis=1)
    assert 10 * np.log10((bins / around).max()) < 12
