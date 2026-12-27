"""Run the row-of-videos gate for one film, or backfill a row for an older one. `tools/flagship/row_gate.py`
is the command line. Everything is read from and written to the `root` and `var` it is given, so a test never
touches the real tree. Returns the `row.json` it wrote."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from clipnet.flagship.rowgate import (
    NEEDS_WATCH,
    SHEET_PREVIOUS,
    VERDICT_FILE,
    collect,
    evidence_dir,
    film_record,
    previous_films,
    prior_record,
    read_json,
    row_frames,
    sha256_of,
    structure_problems,
    verdict_problems,
)
from clipnet.flagship.rowsheet import Run, make_row, make_sheet, probe_duration
from clipnet.flagship.runner import newest_script

NO_SCRIPT = Path("no-performance-script.md")     # names no file: `collect` skips what it cannot find


def write_row(dest: Path, row: dict[str, Any]) -> None:
    """`row.json`, whole or not at all (temp file in the folder, then `os.replace`)."""
    dest.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest, prefix="row.json.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(row, fh, indent=2)
        os.replace(tmp, dest / "row.json")
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextmanager
def _scratch(var: Path) -> Iterator[Path]:
    """A fresh folder under `<var>/tmp/rowgate/`, removed afterwards."""
    base = var / "tmp" / "rowgate"
    base.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=base))
    try:
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _row_base(brand: str, ep: str, made_at: datetime, checked_at: datetime) -> dict[str, Any]:
    """`made_at` is when the film first got a row; `checked_at` is this run."""
    return {"brand": brand, "ep": ep, "made_at": made_at.isoformat(), "checked_at": checked_at.isoformat(),
            "passed": False, "problems": [], "frames": [], "video_size": None, "video_mtime": None,
            "sheet_sha256": "", "previous": []}


def _first_made(dest: Path, default: datetime) -> datetime:
    """The `made_at` the film's row already has (kept on every later run), else `default`."""
    row = read_json(dest / "row.json")
    try:
        when = datetime.fromisoformat(row["made_at"])
    except (KeyError, TypeError, ValueError):
        return default
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _holds(plan: dict) -> tuple[list[tuple[float, float]], list[str]]:
    try:
        return [(float(h["from"]), float(h["to"])) for h in plan.get("holds") or []], []
    except (KeyError, TypeError, ValueError):
        return [], ["plan.json holds are malformed"]


def _inputs(film_file: Path, plan_file: Path, video: Path) -> tuple[dict, dict, list[str]]:
    problems: list[str] = []
    loaded: list[dict] = []
    for path in (film_file, plan_file):
        if not path.is_file():
            problems.append(f"{path} is missing")
        body = read_json(path)
        if path.is_file() and not isinstance(body, dict):
            problems.append(f"{path} cannot be read")
        loaded.append(body if isinstance(body, dict) else {})
    if not video.is_file():
        problems.append(f"{video} is missing")
    return loaded[0], loaded[1], problems


def _images(video: Path, times: list[float], previous: list[Path], dest: Path, var: Path,
            run: Run) -> str | None:
    """Make `row.jpg` and `sheet.jpg` in `dest`; why not, or None."""
    with _scratch(var) as tmp:
        return (make_row(video, times, dest / "row.jpg", tmp / "row", run)
                or make_sheet(dest / "row.jpg", previous, dest / "sheet.jpg", tmp / "sheet", run))


def _checks(brand: str, ep: str, film: dict, plan: dict, var: Path) -> list[str]:
    """The structure check against every earlier film of the brand that has a row."""
    try:
        new = film_record(ep, film, plan)
    except ValueError as exc:
        return [str(exc)]
    return structure_problems(new, [prior_record(name, d) for name, d in previous_films(var, brand, ep)])


def _watch_problems(dest: Path) -> list[str]:
    sheet = dest / "sheet.jpg"
    return [f"{NEEDS_WATCH}: look at {sheet} and write {VERDICT_FILE}" if p == NEEDS_WATCH else p
            for p in verdict_problems(dest, sheet)]


def _gate_body(brand: str, ep: str, root: Path, var: Path, run: Run) -> dict[str, Any]:
    episode, dest = var / "episodes" / f"{brand}-{ep}", evidence_dir(var, brand, ep)
    film_dir = root / "video/src/brands" / brand / "films" / ep
    video = episode / "render" / f"{ep}.mp4"
    film, plan, problems = _inputs(film_dir / "film.json", episode / "plan.json", video)
    holds, bad = _holds(plan)
    problems += bad
    if not problems:
        problems += _checks(brand, ep, film, plan, var)
    previous = previous_films(var, brand, ep)[:SHEET_PREVIOUS]
    times, err = _frames(video, holds, run)
    if times and not err:
        err = _images(video, times, [d / "row.jpg" for _, d in previous], dest, var, run)
    built = bool(times) and not err
    stat = video.stat() if video.is_file() else None
    problems += [err] if err else []
    problems += _copy_inputs(brand, ep, root, episode, film_dir, dest)
    problems += _watch_problems(dest) if built else []
    return {"problems": problems, "frames": times, "previous": [name for name, _ in previous],
            "video_size": stat.st_size if stat else None, "video_mtime": stat.st_mtime if stat else None,
            "sheet_sha256": sha256_of(dest / "sheet.jpg") if built else "", "passed": built and not problems}


def _frames(video: Path, holds: list[tuple[float, float]], run: Run) -> tuple[list[float], str | None]:
    """The times of the row's frames from the video's own length; why not when it cannot be measured."""
    if not video.is_file():
        return [], None
    seconds, err = probe_duration(video, run)
    return (row_frames(seconds, holds) if seconds else []), err


def _copy_inputs(brand: str, ep: str, root: Path, episode: Path, film_dir: Path, dest: Path) -> list[str]:
    """Keep the film's inputs and results in the evidence folder; the problems it found doing so."""
    try:
        script, problems = newest_script(root, brand, ep), []
    except ValueError:
        script, problems = NO_SCRIPT, [f"no performance script for {brand} {ep} to keep as evidence"]
    collect(episode, film_dir, script, dest)
    return problems


def gate(brand: str, ep: str, root: Path, var: Path, run: Run = subprocess.run,
         now: datetime | None = None) -> dict[str, Any]:
    """Run the gate for `<brand> <ep>`: build the row and the sheet, run the checks, keep the evidence and
    write `row.json`. A first `row.json` saying the gate did not finish goes down before anything else, so a
    crash never leaves an older pass in place."""
    dest = evidence_dir(var, brand, ep)
    now = now or datetime.now(UTC)
    base = _row_base(brand, ep, _first_made(dest, now), now)
    write_row(dest, {**base, "problems": ["the gate did not finish"]})
    row = {**base, **_gate_body(brand, ep, root, var, run)}
    write_row(dest, row)
    return row


def backfill(brand: str, ep: str, video: Path, var: Path, run: Run = subprocess.run) -> dict[str, Any]:
    """Save a row for an older film: fifteen evenly spaced frames, no checks, `passed` null. Its `made_at` is
    the video's own time, so films backfilled in any order are still ordered by age. Refuses to replace the
    result of a real gate run."""
    dest, now = evidence_dir(var, brand, ep), datetime.now(UTC)
    old = read_json(dest / "row.json")
    if isinstance(old, dict) and not old.get("backfill"):
        return {**_row_base(brand, ep, now, now),
                "problems": [f"{brand} {ep} already has a gate result; backfill is for older films"]}
    if not video.is_file():
        return {**_row_base(brand, ep, now, now), "problems": [f"{video} is missing"]}
    stat = video.stat()
    made = _first_made(dest, datetime.fromtimestamp(stat.st_mtime, UTC))
    row = {**_row_base(brand, ep, made, now), "passed": None, "backfill": True,
           "video_size": stat.st_size, "video_mtime": stat.st_mtime}
    seconds, err = probe_duration(video, run)
    times = row_frames(seconds, []) if seconds else []
    dest.mkdir(parents=True, exist_ok=True)
    if times and not err:
        with _scratch(var) as tmp:
            err = make_row(video, times, dest / "row.jpg", tmp, run)
    if err:
        return {**row, "passed": False, "problems": [err]}
    row = {**row, "frames": times}
    write_row(dest, row)
    return row
