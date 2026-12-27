"""The quality check for a folder that holds only Shorts (a fixed Short rendered again beside its episode).

Pure functions: the ffprobe/ffmpeg answers come in as a `Probe` that the caller measured, so nothing in here
runs a program. `tools/flagship/qa_gate.py --shorts-only` measures, calls these and writes the result
(`kind: "shorts"`). A Short opens on a designed freeze, so there is no freeze or stillness check.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from clipnet.flagship.qa import real_blacks, write_json

SHORT_GLOB = "short-*.mp4"
WIDTH, HEIGHT = 1080, 1920
LENGTH = (20.0, 55.0)         # the numbers `qa.shorts_problems` uses
MUSIC_GAP = (9.0, 16.0)       # dB under the voice
_NAME = re.compile(r"short-(\d+)\.mp4", re.IGNORECASE)
_MUSIC = re.compile(r"short-(\d+) music (-?[0-9.]+) dB under the voice")

Result = tuple[bool, str]


@dataclass(frozen=True)
class Probe:
    """What was measured on one Short: picture size, whether it has an audio stream, its length in seconds
    and where each black stretch over 0.4 s starts."""

    width: int
    height: int
    has_audio: bool
    seconds: float
    black_starts: tuple[float, ...]
    freeze_starts: tuple[float, ...] = ()    # of the picture window; measured for a set's Shorts only


def shorts_folder_problem(folder: Path) -> str | None:
    """Why `folder` is not one the Shorts check may write into, or None: it has no render folder (a mistyped
    path must not get one), or its render/qa.json is a film's result, which the check would overwrite. A
    result that cannot be read is not a film's."""
    render = folder / "render"
    if not render.is_dir():
        return f"{folder} has no render folder: --shorts-only checks the Shorts in <dir>/render"
    try:
        qa = json.loads((render / "qa.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(qa, dict) and qa.get("kind") != "shorts":
        return f"{render / 'qa.json'} holds a film result, which --shorts-only would overwrite"
    return None


def short_files(render: Path) -> list[Path]:
    """The `short-*.mp4` files of a render folder, in Short-number order (a name without a number last)."""
    def order(path: Path) -> tuple[int, str]:
        match = _NAME.fullmatch(path.name)
        return (int(match.group(1)) if match else 10**9, path.name.casefold())

    return sorted((p for p in render.glob(SHORT_GLOB) if p.is_file()), key=order)


def file_stamps(files: list[Path]) -> list[dict[str, Any]]:
    """Name, size and mtime of each file as they are now. Read this BEFORE the checks run: the result must
    name the files the checks are about."""
    stamps = []
    for path in files:
        stat = path.stat()
        stamps.append({"name": path.name, "size": stat.st_size, "mtime": stat.st_mtime})
    return stamps


def last_music_gaps(log_text: str) -> dict[int, float]:
    """The music gap (dB under the voice) per Short number from shorts.log; the LAST line of a number wins."""
    return {int(n): float(db) for n, db in _MUSIC.findall(log_text)}


def short_results(name: str, probe: Probe, music_db: float | None, length: tuple[float, float] = LENGTH,
                  moving: bool = False) -> list[Result]:
    """The five PASS/FAIL checks of one Short. A set's Short (`moving`) is live from its first frame, so it has a
    sixth: its picture never freezes."""
    lo, hi = length
    glo, ghi = MUSIC_GAP
    blacks = [f"{t:g}" for t in real_blacks(list(probe.black_starts), probe.seconds)]
    music = ("not measured" if music_db is None else f"{music_db:.1f} dB under the voice ({glo:g}-{ghi:g})")
    out = [
        ((probe.width, probe.height) == (WIDTH, HEIGHT),
         f"{name} picture {probe.width}x{probe.height} (must be {WIDTH}x{HEIGHT})"),
        (probe.has_audio, f"{name} has an audio stream" if probe.has_audio else f"{name} has no audio stream"),
        (lo <= probe.seconds <= hi, f"{name} length {probe.seconds:.1f} s ({lo:g}-{hi:g})"),
        (not blacks, f"{name} black over 0.4 s: {', '.join(blacks) or 'none'}"),
        (music_db is not None and glo <= music_db <= ghi, f"{name} music {music}"),
    ]
    if moving:
        frozen = ", ".join(f"{t:g}" for t in probe.freeze_starts) or "none"
        out.append((not probe.freeze_starts, f"{name} picture frozen over 2.5 s: {frozen}"))
    return out


def run_checks(render: Path, files: list[Path], log_text: str, probe: Callable[[Path], Probe],
               length: tuple[float, float] = LENGTH, moving: bool = False) -> list[Result]:
    """Every Short's checks. A Short whose measuring raises gets one failed line and the others still run."""
    gaps = last_music_gaps(log_text)
    results: list[Result] = []
    for path in files:
        match = _NAME.fullmatch(path.name)
        music = gaps.get(int(match.group(1))) if match else None
        try:
            results += short_results(path.name, probe(path), music, length, moving)
        except Exception as err:  # noqa: BLE001 - a failed measurement is a failed check, written as data
            reason = " ".join(str(err).split())
            results.append((False, f"{path.name} could not be checked: {type(err).__name__}: {reason}"))
    return results


def write_shorts_result(path: Path, stamps: list[dict[str, Any]], results: list[Result]) -> dict[str, Any]:
    """Write the verdict (temp file, then `os.replace`) and return it. No `video`, `video_size`,
    `video_mtime` or `shape` keys: the files are named with the size and mtime they had before the checks."""
    out = {
        "passed": all(ok for ok, _ in results),
        "kind": "shorts",
        "files": stamps,
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": [{"ok": ok, "line": line} for ok, line in results],
    }
    write_json(path, out)
    return out
