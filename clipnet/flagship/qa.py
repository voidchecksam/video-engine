"""Measured QA for films and their Shorts: how long the picture sits near-still, whether the Shorts are distinct,
non-overlapping cuts of a usable length, and what a film shape (length, Shorts, holds) wants. The gate's result is
written as data (`write_result`)."""
from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Shape:
    """What a film must look like: its length range in seconds, its inclusive Shorts count range and how long a section
    that becomes a Short may be. A `shorts` set has no film: its length range is each Short's."""

    length: tuple[float, float]
    shorts: tuple[int, int]
    segment: tuple[float, float] = (35.0, 50.0)


SHAPES = {
    "mini": Shape((45, 240), (1, 3), (12, 50)),       # a short film, for trying the engine
    "floor": Shape((480, 600), (2, 3)),
    "spotlight": Shape((600, 840), (2, 3)),
    "shorts": Shape((25, 50), (1, 3)),       # standalone Shorts (clipnet.flagship.shorts_set)
}


def _still(frames: np.ndarray, fps: float, thresh: float, lag_s: float) -> np.ndarray:
    """Per sample: True when the frame differs from the one `lag_s` earlier by under `thresh` (mean abs,
    0-255)."""
    lag = max(1, int(round(lag_s * fps)))
    return np.abs(frames[lag:] - frames[:-lag]).mean(axis=(1, 2)) < thresh


def still_runs(frames: np.ndarray, fps: float = 2.0, thresh: float = 3.0, lag_s: float = 2.0,
               over: float = 0.0) -> list[tuple[float, float]]:
    """Every near-still stretch longer than `over` seconds, as (seconds, start second)."""
    lag = max(1, int(round(lag_s * fps)))
    runs, n = [], 0
    for i, s in enumerate(list(_still(frames, fps, thresh, lag_s)) + [False]):
        if s:
            n += 1
            continue
        if n and n / fps > over:
            runs.append((n / fps, (i + lag - n) / fps))
        n = 0
    return runs


def longest_still(frames: np.ndarray, fps: float = 2.0, thresh: float = 3.0,
                  lag_s: float = 2.0) -> tuple[float, float]:
    """The longest near-still stretch as (seconds, start second); (0.0, 0.0) when the picture never rests."""
    return max(still_runs(frames, fps, thresh, lag_s), default=(0.0, 0.0))


def shorts_problems(shorts: list[dict[str, Any]], fps: int = 30, count: tuple[int, int] = (7, 7),
                    lo: float = 20.0, hi: float = 55.0) -> list[str]:
    """Why an episode's Shorts don't pass: a count outside the inclusive `count` range, overlapping each
    other, or too short or long to stand alone."""
    fewest, most = count
    wanted = f"{fewest}" if fewest == most else f"{fewest}-{most}"
    probs = [] if fewest <= len(shorts) <= most else [f"expected {wanted} Shorts, found {len(shorts)}"]
    spans = sorted((s["from"], s["to"], s["id"]) for s in shorts)
    for (a0, b0, i0), (a1, _b1, i1) in zip(spans, spans[1:]):
        if a1 < b0:
            probs.append(f"{i0} and {i1} overlap by {(b0 - a1) / fps:.1f} s")
    for s in shorts:
        dur = (s["to"] - s["from"] + s.get("cold_frames", 0)) / fps
        if not lo <= dur <= hi:
            probs.append(f"{s['id']} is {dur:.1f} s ({lo:g}-{hi:g})")
    return probs


def real_blacks(starts: list[float], duration: float, tail: float = 1.0) -> list[float]:
    """Black stretches that are faults: one starting in the last `tail` seconds is the ending fade."""
    return [t for t in starts if t < duration - tail]


def music_gap_problems(gaps: list[float], expected: int, lo: float = 9.0, hi: float = 16.0) -> list[str]:
    """Why the Shorts' music check fails: a Short whose mix was never measured, or music outside `lo`-`hi`
    dB under the voice. Every Short must be measured: a missing measurement is a failure, never a skipped
    check."""
    probs = [] if len(gaps) == expected else [f"music measured in {len(gaps)} of {expected} Shorts"]
    probs += [f"Short {i} music {g:.1f} dB under the voice ({lo:g}-{hi:g})"
              for i, g in enumerate(gaps, 1) if not lo <= g <= hi]
    return probs


def hold_still_problems(frames: np.ndarray, holds: list[tuple[float, float]], fps: float = 2.0,
                        thresh: float = 3.0, need: float = 4.0) -> list[str]:
    """One line per designed hold whose window `(from, to)` seconds does not contain `need` seconds of
    picture that stays near-still (mean abs difference between neighbouring samples under `thresh`,
    0-255). The samples see a still frame for one sample period less than it is shown, so a run of k still
    steps counts as (k + 1) / fps seconds: a still 4.0 s hold passes whatever its start time."""
    probs = []
    for n, (start, end) in enumerate(holds, 1):
        window = frames[round(start * fps):round(end * fps) + 1]
        steps = np.abs(np.diff(window, axis=0)).mean(axis=(1, 2)) < thresh
        if (_longest_true(steps) + 1) / fps < need:
            probs.append(f"hold {n} ({start:.1f}-{end:.1f} s) is not still")
    return probs


def _longest_true(flags: np.ndarray) -> int:
    best = run = 0
    for flag in flags:
        run = run + 1 if flag else 0
        best = max(best, run)
    return best


def _well_formed(hold: tuple[float, float]) -> bool:
    start, end = hold
    return math.isfinite(start) and math.isfinite(end) and 0 <= start < end


def hold_window_problems(holds: list[tuple[float, float]], lo: float = 4.0, hi: float = 6.0) -> list[str]:
    """Why a film's declared hold windows can't be trusted: a window that isn't a finite `from` >= 0 before
    `to`, one shorter than `lo` or longer than `hi` seconds, or two that overlap (identical ones included).
    Holds are exempt from the still and freeze checks, so the plan must not be able to declare the whole
    film a hold. Each line names the hold by its 1-based number."""
    probs = []
    for n, (start, end) in enumerate(holds, 1):
        if not _well_formed((start, end)):
            probs.append(f"hold {n} ({start:g}-{end:g} s) has an invalid window")
        elif not lo - 1e-9 <= end - start <= hi + 1e-9:
            probs.append(f"hold {n} ({start:.1f}-{end:.1f} s) is {end - start:.1f} s long ({lo:g}-{hi:g})")
    sound = [n for n, hold in enumerate(holds, 1) if _well_formed(hold)]
    ordered = sorted(sound, key=lambda n: (holds[n - 1][0], n))
    for before, after in pairwise(ordered):
        if holds[after - 1][0] < holds[before - 1][1]:
            probs.append(f"hold {before} and hold {after} overlap")
    return probs


def valid_holds(holds: list[tuple[float, float]], lo: float = 4.0,
                hi: float = 6.0) -> list[tuple[float, float]]:
    """The hold windows that count: well-formed, `lo`-`hi` seconds long, and not overlapping an earlier one,
    sorted by start. Three identical entries are one hold."""
    kept: list[tuple[float, float]] = []
    for hold in sorted(holds, key=lambda h: (h[0] if math.isfinite(h[0]) else math.inf, h[1])):
        sound = _well_formed(hold) and lo - 1e-9 <= hold[1] - hold[0] <= hi + 1e-9
        if sound and (not kept or hold[0] >= kept[-1][1]):
            kept.append(hold)
    return kept


def outside_holds(runs: list[tuple[float, float]], holds: list[tuple[float, float]],
                  slack: float = 2.0) -> list[tuple[float, float]]:
    """The near-still runs `(seconds, start second)` that are not a designed hold: a hold stretch is exempt
    from the 'still too long' check when the run lies inside the hold window, give or take `slack`
    seconds."""
    def inside(run: tuple[float, float]) -> bool:
        return any(start - slack <= run[1] and run[1] + run[0] <= end + slack for start, end in holds)

    return [r for r in runs if not inside(r)]


def freezes_outside_holds(starts: list[float], holds: list[tuple[float, float]],
                          slack: float = 2.0) -> list[float]:
    """The freeze starts (seconds) that are faults: a designed hold is a frozen frame on purpose, so a
    freeze starting inside a hold window, give or take `slack` seconds, is the hold."""
    return [t for t in starts if not any(a - slack <= t <= b + slack for a, b in holds)]


def write_json(path: Path, data: dict[str, Any]) -> None:
    """Write `data` to `path` through a temp file in the same folder and `os.replace`, so a crash leaves the
    old file or the new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_result(path: Path, shape: str, video: Path, results: list[tuple[bool, str]], *,
                 size: int | None = None, mtime: float | None = None) -> dict[str, Any]:
    """Write the gate's verdict to `path` (temp file in the same folder, then `os.replace`) and return it.
        It names the video it checked (absolute path, size, mtime), so a later re-render cannot borrow an old
        pass. Pass `size` and `mtime` taken before the checks started; they default to a fresh stat."""
    stat = video.stat() if size is None or mtime is None else None
    out = {
        "passed": all(ok for ok, _ in results),
        "shape": shape,
        "video": str(video.resolve()),
        "video_size": size if size is not None else stat.st_size,
        "video_mtime": mtime if mtime is not None else stat.st_mtime,
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": [{"ok": ok, "line": line} for ok, line in results],
    }
    write_json(path, out)
    return out
