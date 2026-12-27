"""Room tone for scenes, synthesised so it is free, repeatable and as long as the scene: night air, wind, rain, a car,
candles. Levels are set in the phone band, like the music."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from clipnet.flagship.mix import band_rms_db

FADE_S = 0.6
PEAK = 0.8


def _noise(n: int, rng: np.random.Generator, shape: Callable[[np.ndarray], np.ndarray], sr: int) -> np.ndarray:
    """Noise with the given spectrum (a function of frequency in Hz)."""
    spec = np.fft.rfft(rng.normal(0, 1, n))
    x = np.fft.irfft(spec * shape(np.fft.rfftfreq(n, 1 / sr)), n)
    return x / max(1e-9, float(np.abs(x).max()))


def _band(lo: float, hi: float) -> Callable[[np.ndarray], np.ndarray]:
    return lambda f: 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 4)


def _swell(n: int, sr: int, rng: np.random.Generator, period: float, depth: float) -> np.ndarray:
    t = np.arange(n) / sr
    a, b, c = rng.uniform(0, 2 * np.pi, 3)
    wave = 0.5 * np.sin(2 * np.pi * t / period + a) + 0.3 * np.sin(2 * np.pi * t / (period * 0.43) + b) + 0.2 * np.sin(2 * np.pi * t / (period * 2.1) + c)
    return 1 - depth * (0.5 + 0.5 * wave)


def _ticks(n: int, sr: int, rng: np.random.Generator, per_s: float, length: float, lo: float, hi: float) -> np.ndarray:
    """Short random bursts: raindrops, candle crackle."""
    x = np.zeros(n)
    m = int(length * sr)
    env = np.exp(-np.arange(m) / (m / 5))
    for start in rng.integers(0, max(1, n - m), int(per_s * n / sr)):
        x[start:start + m] += env * rng.normal(0, 1, m) * rng.uniform(0.2, 1.0)
    return _filter(x, sr, _band(lo, hi))


def _filter(x: np.ndarray, sr: int, shape: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    y = np.fft.irfft(np.fft.rfft(x) * shape(np.fft.rfftfreq(len(x), 1 / sr)), len(x))
    return y / max(1e-9, float(np.abs(y).max()))


def _wind(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    low = _noise(n, rng, _band(140, 700), sr) * _swell(n, sr, rng, 5.5, 0.7)
    whistle = _noise(n, rng, _band(900, 1700), sr) * _swell(n, sr, rng, 3.7, 0.95) * 0.35
    return low + whistle


def _rain(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    return _noise(n, rng, _band(700, 7000), sr) * 0.6 + _ticks(n, sr, rng, 60, 0.012, 1200, 7000) * 0.7


def _car(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / sr
    hum = sum(np.sin(2 * np.pi * f * t + 0.4 * np.sin(2 * np.pi * 0.7 * t)) * g for f, g in ((86, 0.5), (172, 0.3), (258, 0.18), (344, 0.12)))
    return 0.35 * hum + _noise(n, rng, _band(180, 1400), sr) * _swell(n, sr, rng, 2.3, 0.3)


def _fire(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    return _noise(n, rng, _band(160, 900), sr) * 0.45 * _swell(n, sr, rng, 1.7, 0.5) + _ticks(n, sr, rng, 9, 0.02, 900, 6000)


def _night(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    """Still air."""
    return _noise(n, rng, _band(160, 900), sr) * _swell(n, sr, rng, 8.0, 0.35)


def _space(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / sr
    pad = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) * g * _swell(n, sr, rng, p, 0.8) for f, g, p in ((110, 0.4, 9.0), (220.6, 0.3, 7.0), (331, 0.22, 11.0), (441.8, 0.14, 5.0)))
    return pad + _noise(n, rng, _band(250, 1300), sr) * 0.35 * _swell(n, sr, rng, 6.0, 0.6)


KINDS: dict[str, Callable[[int, int, np.random.Generator], np.ndarray]] = {
    "wind": _wind, "rain": _rain, "car": _car, "fire": _fire, "night": _night, "space": _space}


def ambience(kind: str, seconds: float, sr: int) -> np.ndarray:
    """A stereo bed, faded at both ends, peaking at PEAK."""
    if kind not in KINDS:
        raise ValueError(f"unknown ambience {kind!r}; have {sorted(KINDS)}")
    n = int(seconds * sr)
    seed = sorted(KINDS).index(kind)
    left = KINDS[kind](n, sr, np.random.default_rng(100 + seed))
    right = KINDS[kind](n, sr, np.random.default_rng(200 + seed))
    x = np.stack([left * 0.8 + right * 0.2, right * 0.8 + left * 0.2], axis=1)
    x *= PEAK / max(1e-9, float(np.abs(x).max()))
    f = min(n // 2, int(FADE_S * sr))
    ramp = np.sin(np.linspace(0, np.pi / 2, f)) ** 2
    env = np.ones(n)
    env[:f], env[n - f:] = ramp, ramp[::-1]
    return (x * env[:, None]).astype(np.float32)


def ambience_layer(beds: list[dict[str, Any]], n: int, sr: int) -> np.ndarray:
    """All beds of a plan ({kind, from, to, level in phone-band dBFS}) as one stereo layer of n samples."""
    lay = np.zeros((n, 2), np.float32)
    for bed in beds:
        x = ambience(bed["kind"], bed["to"] - bed["from"], sr)
        x = x * 10 ** ((bed["level"] - band_rms_db(x, sr)) / 20)
        a = int(bed["from"] * sr)
        b = min(n, a + len(x))
        if b > a:
            lay[a:b] += x[: b - a]
    return lay
