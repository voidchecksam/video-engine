"""The ffmpeg half of the row-of-videos gate: fifteen frames of a film tiled into `row.jpg`, and `sheet.jpg`,
this row above the previous films' saved rows. Every subprocess call goes through the injectable `run`
(list argv, no shell, never checked); a failure comes back as a sentence, never as an exception. No text is
drawn on the images (`drawtext` has no font configuration on this machine)."""
from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from clipnet.flagship.rowgate import ROW_FRAMES

FRAME_WIDTH = 320
ROW_WIDTH = FRAME_WIDTH * ROW_FRAMES
TIMEOUT_S = 300

Run = Callable[..., Any]


def _call(run: Run, argv: list[str], what: str) -> tuple[Any, str | None]:
    """(the finished process, None), or (None, a sentence saying why `what` failed)."""
    try:
        proc = run(argv, capture_output=True, text=True, check=False, timeout=TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"{what} could not run ({type(exc).__name__}: {exc})"
    if proc.returncode != 0:
        tail = [ln for ln in str(proc.stderr or "").strip().splitlines() if ln.strip()]
        return None, f"{what} failed (exit {proc.returncode})" + (f": {tail[-1].strip()}" if tail else "")
    return proc, None


def probe_duration(video: Path, run: Run) -> tuple[float | None, str | None]:
    """(seconds, None) or (None, why not)."""
    argv = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)]
    proc, err = _call(run, argv, "ffprobe")
    if err:
        return None, err
    try:
        seconds = float(str(proc.stdout).strip())
    except ValueError:
        return None, f"ffprobe gave no length for {video.name}"
    if not seconds > 0 or seconds == float("inf"):
        return None, f"ffprobe gave no length for {video.name}"
    return seconds, None


def _frame(video: Path, at: float, out: Path, run: Run) -> str | None:
    argv = ["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1",
            "-vf", f"scale={FRAME_WIDTH}:-2", "-q:v", "3", str(out)]
    _, err = _call(run, argv, f"ffmpeg (frame at {at:.1f} s)")
    if err is None and not out.is_file():
        return f"ffmpeg gave no frame at {at:.1f} s"
    return err


def make_row(video: Path, times: list[float], dest: Path, tmp: Path, run: Run) -> str | None:
    """Write the frames at `times` as one row of tiles to `dest`; None on success, else why not."""
    tmp.mkdir(parents=True, exist_ok=True)
    for i, at in enumerate(times):
        if err := _frame(video, at, tmp / f"f{i:02d}.jpg", run):
            return err
    out = tmp / "row.jpg"
    argv = ["ffmpeg", "-v", "error", "-y", "-framerate", "1", "-i", str(tmp / "f%02d.jpg"),
            "-vf", f"tile={len(times)}x1", "-frames:v", "1", "-q:v", "3", str(out)]
    _, err = _call(run, argv, "ffmpeg (row)")
    if err is None and not out.is_file():
        return "ffmpeg made no row"
    if err is None:
        shutil.copyfile(out, dest)
    return err


def make_sheet(row: Path, previous: list[Path], dest: Path, tmp: Path, run: Run) -> str | None:
    """Stack `row` above the `previous` rows into `dest`; None on success, else why not."""
    if not previous:
        shutil.copyfile(row, dest)
        return None
    tmp.mkdir(parents=True, exist_ok=True)
    rows = [row, *previous]
    scaled = ";".join(f"[{i}:v]scale={ROW_WIDTH}:-2[v{i}]" for i in range(len(rows)))
    stack = "".join(f"[v{i}]" for i in range(len(rows))) + f"vstack=inputs={len(rows)}"
    out = tmp / "sheet.jpg"
    argv = ["ffmpeg", "-v", "error", "-y", *(a for r in rows for a in ("-i", str(r))),
            "-filter_complex", f"{scaled};{stack}", "-frames:v", "1", "-q:v", "3", str(out)]
    _, err = _call(run, argv, "ffmpeg (sheet)")
    if err is None and not out.is_file():
        return "ffmpeg made no sheet"
    if err is None:
        shutil.copyfile(out, dest)
    return err
