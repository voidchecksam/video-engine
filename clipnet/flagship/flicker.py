"""Find moments where the picture flashes dark or bright for a few frames: a layer captured before it was ready."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

WINDOW = 9             # frames either side that say what the picture should be
FLOOR = 5.0            # luma steps smaller than this are never a flash
RATIO = 0.22           # nor are steps smaller than this share of the local level
JOIN = 3               # flashes this close together are one
Span = tuple[int, int]


def luma(path: Path) -> np.ndarray:
    """Mean brightness (0-255) of every frame."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 36 * 64).mean(axis=1)


def flashes(m: np.ndarray) -> list[Span]:
    """Runs of frames whose brightness is far from the median of their neighbourhood."""
    out: list[Span] = []
    for i in range(WINDOW, len(m) - WINDOW):
        level = float(np.median(m[i - WINDOW:i + WINDOW + 1]))
        if abs(float(m[i]) - level) <= max(FLOOR, RATIO * level):
            continue
        out = [*out[:-1], (out[-1][0], i)] if out and i - out[-1][1] <= JOIN else [*out, (i, i)]
    # a cut leaves the two sides at different levels for good; a flash comes back
    return [(a, b) for a, b in out if abs(float(m[max(0, a - 4)]) - float(m[min(len(m) - 1, b + 4)])) < abs(float(m[a:b + 1].mean()) - float(m[max(0, a - 4)]))]


def unexplained(found: list[Span], turns: list[int], reach: int) -> list[Span]:
    """Flashes that do not sit within `reach` frames of a planned chapter turn."""
    return [(a, b) for a, b in found if not any(t - reach <= a <= t + reach for t in turns)]
