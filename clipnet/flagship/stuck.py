"""Says when a job has stopped moving. It only tells: nothing here ends a job. A job moves when one of its files does:
its log, its folder of takes, its render folder."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

WORK_S = 15 * 60          # a working step writes far more often than this
CARD_S = 60 * 60          # a wait for the graphics card may be a whole recording or render long
HELD_BY = "waiting for the lease held by "
ASLEEP_S = 10 * 60        # nobody looked for this long: the computer slept, and that is not the job standing still


class Quiet:
    """How long nothing has changed. `signs` is anything that differs when the job has moved."""

    def __init__(self, signs: Callable[[], Any], limit_s: Callable[[], float], clock: Callable[[], float] = time.time) -> None:
        self.signs, self.limit_s, self.clock = signs, limit_s, clock
        self.last, self.since = signs(), clock()
        self.looked = self.since

    def minutes(self) -> int | None:
        """Minutes without a change once that is past the limit, else None."""
        now, at = self.signs(), self.clock()
        if now != self.last or at - self.looked > ASLEEP_S:
            self.last, self.since = now, at
        self.looked = at
        still = at - self.since
        return int(still // 60) if still >= self.limit_s() else None


def _stat(path: Path) -> tuple[str, int, int] | None:
    try:
        s = path.stat()
        return str(path), s.st_size, s.st_mtime_ns
    except OSError:
        return None


def _logs(episode: Path) -> list[Path]:
    """The newest step log of the film."""
    return sorted((episode / "logs").glob("*.log"), key=lambda p: (_stat(p) or ("", 0, 0))[2])[-1:]


def signs(episode: Path, log: Path | None = None) -> tuple:
    """What a job has written so far. A folder changes when a file in it appears or gets its final name."""
    render = episode / "render"
    files: Iterable[Path] = [*([log] if log else []), *_logs(episode), episode / "state.json", episode / "takes2", render, *render.glob("*")]
    return tuple(_stat(p) for p in files)


def waiting_for(logs: Iterable[Path]) -> str:
    """Who has the graphics card, when the newest log ends in a wait for it; "" otherwise."""
    found = [(s[2], p) for p in logs if (s := _stat(p))]
    if not found:
        return ""
    try:
        with max(found)[1].open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 2000))
            lines = f.read().decode("utf-8", "replace").strip().splitlines()
    except OSError:
        return ""
    return lines[-1].removeprefix(HELD_BY).strip() if lines and lines[-1].startswith(HELD_BY) else ""


def watch(episode: Path, log: Path | None = None, clock: Callable[[], float] = time.time) -> tuple[Quiet, Callable[[], str]]:
    """The watch over one job, and who it is waiting for."""
    def holder() -> str:
        return waiting_for([*([log] if log else []), *_logs(episode)])

    def moved() -> tuple:
        # a new name in front of the queue is not progress: five batches in a row once kept a render waiting for hours
        return ("waiting",) if holder() else signs(episode, log)

    return Quiet(moved, lambda: CARD_S if holder() else WORK_S, clock), holder


def sentence(what: str, minutes: int, holder: str) -> str:
    if holder:
        return f"{what} has waited {minutes} minutes for the graphics card, which {holder.rpartition(':')[0] or holder} has"
    return f"{what} has made no progress for {minutes} minutes; it is still running"
