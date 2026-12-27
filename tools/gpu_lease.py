"""Run a GPU command while holding the shared SQLite GPU lease (`gpu.lease` in `kv`)."""
from __future__ import annotations

import argparse
import functools
import os
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import psutil

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from clipnet import settings  # noqa: E402
from clipnet.db import connect, iso, parse_iso, utc_now  # noqa: E402
from clipnet.flagship.memory import headroom_gb  # noqa: E402
from clipnet.restyle.gpu import SEAT_KEY, SEAT_MB, SETTLE_S, acquire_lease, fresh_seats, lease_holder, release_lease  # noqa: E402

TERMINATE_WAIT_S = 10
NO_MEMORY_EXIT = 75
POLL_S = 5                  # the same for every job: when pictures looked more often than the rest, they nearly always went first
VOICE_MB = 3500             # what one copy of the voice takes on the card (tools/pilot/perform.py COPY_MB)
SHORT_WAIT_MIN = 5.0        # how long a step gives memory to come free before it starts anyway
WAIT_KEY = "gpu.wait."      # a job waiting for the card: gpu.wait.<holder> = "<waiting since>|<last looked>"
LOOK_S = 15                 # how often a waiting job says it is still there
LINE_STALE_S = 60           # one that has not said so for this long is not waited for
HELD_ENV = "CLIPNET_GPU_LEASE_HOLDER"      # set for everything started under the lease


def process_gone(pid: int) -> bool:
    """True when neither the holder's process nor anything it started is left: a wrapper killed on its own
    can leave its render running, and that render still needs the card. Windows gives a number out again, so a live
    process counts only when it is this program."""
    try:
        return not any(Path(x).name == "gpu_lease.py" for x in psutil.Process(pid).cmdline())
    except psutil.AccessDenied:
        return False
    except psutil.NoSuchProcess:
        pass
    return not any(p.info["ppid"] == pid for p in psutil.process_iter(["ppid"]))


class Line:
    """The jobs waiting for the card, the longest wait first. Without this the first job to look takes a free card, and a
    render can be passed again and again by jobs that came after it."""

    def __init__(self, conn: sqlite3.Connection, holder: str, since: datetime) -> None:
        self.conn, self.holder, self.since = conn, holder, since
        self.looked: datetime | None = None

    def ahead(self, now: datetime) -> str | None:
        """Stand in the line, and name the job that goes first when that is another one."""
        if self.looked is None or (now - self.looked).total_seconds() >= LOOK_S:
            self.conn.execute("insert or replace into kv (key, value) values (?, ?)",
                              (WAIT_KEY + self.holder, f"{iso(self.since)}|{iso(now)}"))
            self.conn.commit()
            self.looked = now
        waiting = [(iso(self.since), self.holder)]
        for key, value in self.conn.execute("select key, value from kv where substr(key, 1, ?) = ?", (len(WAIT_KEY), WAIT_KEY)):
            since, _, looked = value.partition("|")
            if (now - parse_iso(looked)).total_seconds() <= LINE_STALE_S:
                waiting.append((since, key[len(WAIT_KEY):]))
        first = min(waiting)[1]
        return None if first == self.holder else first

    def leave(self) -> None:
        if self.looked is not None:
            self.conn.execute("delete from kv where key=?", (WAIT_KEY + self.holder,))
            self.conn.commit()
            self.looked = None


def _drop_dead(conn: sqlite3.Connection, holder: str, gone: Callable[[int], bool]) -> bool:
    """Release the lease of a `name:pid` holder that no longer runs, so nobody waits for its lease to expire."""
    pid = holder.rpartition(":")[2]
    if not pid.isdigit() or not gone(int(pid)):
        return False
    print(f"releasing the lease of {holder}: it is no longer running", flush=True)
    release_lease(conn, holder)
    return True


def _terminate_proc(proc: Any, timeout_s: float = TERMINATE_WAIT_S) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _memory_ready(
    conn: sqlite3.Connection, holder: str, need_gb: float, headroom: Callable[[], float]
) -> bool:
    """Check free memory while holding the lease; release it if memory is short or the probe fails."""
    try:
        ready = need_gb <= 0 or headroom() >= need_gb
    except BaseException:
        release_lease(conn, holder)
        raise
    if not ready:
        release_lease(conn, holder)
    return ready


def _acquire_with_memory(
    conn: sqlite3.Connection,
    holder: str,
    minutes: int,
    poll_s: float,
    need_gb: float,
    wait_minutes: float,
    clock: Callable[[], datetime],
    sleep: Callable[[float], Any],
    headroom: Callable[[], float],
    gone: Callable[[int], bool],
    beside: Callable[[], bool] | None = None,
    soft: bool = False,
) -> datetime | None:
    """`_wait_for_card` with a place in the line, given up however the wait ends."""
    line = Line(conn, holder, clock())
    try:
        return _wait_for_card(conn, holder, minutes, poll_s, need_gb, wait_minutes, clock, sleep, headroom, gone, beside, soft, line)
    finally:
        line.leave()


def _wait_for_card(
    conn: sqlite3.Connection,
    holder: str,
    minutes: int,
    poll_s: float,
    need_gb: float,
    wait_minutes: float,
    clock: Callable[[], datetime],
    sleep: Callable[[float], Any],
    headroom: Callable[[], float],
    gone: Callable[[int], bool],
    beside: Callable[[], bool] | None,
    soft: bool,
    line: Line,
) -> datetime | None:
    """Take the lease once `need_gb` is free. When memory stayed short for `wait_minutes`: None, or with `soft` the lease all
    the same.

    The memory check runs after the lease is taken. When it fails the lease is released before sleeping,
    so a step that is waiting for memory never blocks another holder. While another holder has the lease it
    prints `waiting for the lease held by <holder>`, and again only when the holder changes. `beside` is asked
    on every turn another job has the card: once it says there is room next to that job, this one starts without the lease.
    A free card goes to the job that has waited longest; one that waits for memory lets the others pass and keeps its place.
    """
    memory_deadline: datetime | None = None
    waiting_for: str | None = None
    while True:
        now = clock()
        first = line.ahead(now)
        if first is not None or not acquire_lease(conn, holder, now, minutes):
            other = lease_holder(conn, now)
            if other is not None and _drop_dead(conn, other, gone):
                continue
            if beside is not None and beside():
                if waiting_for:
                    print(f"starting beside {other}", flush=True)
                return now
            if other is not None and other != waiting_for:     # one line per holder change, no timeout
                print(f"waiting for the lease held by {other}", flush=True)
                waiting_for = other
            elif other is None and first is not None and first != waiting_for:
                print(f"{first} is next in line", flush=True)
                waiting_for = first
            sleep(poll_s)
            continue
        line.leave()
        if _memory_ready(conn, holder, need_gb, headroom):
            if waiting_for:
                print("got the graphics card", flush=True)
            return now
        if memory_deadline is None:
            memory_deadline = now + timedelta(minutes=wait_minutes)
            if soft:
                print(f"{headroom():.1f} GB of memory free, this step has used up to {need_gb:g}: giving it {wait_minutes:g} minutes", flush=True)
        if now >= memory_deadline:
            if not soft:
                return None
            print("memory is still short: starting anyway", flush=True)
            need_gb = 0
            continue
        sleep(poll_s)


def run_with_lease(
    conn: sqlite3.Connection,
    holder: str,
    cmd: list[str],
    minutes: int = 30,
    poll_s: float = 30,
    renew_s: float = 300,
    clock: Callable[[], datetime] = utc_now,
    sleep: Callable[[float], Any] = time.sleep,
    popen: Callable[..., Any] = subprocess.Popen,
    need_gb: float = 0.0,
    wait_minutes: float = 30.0,
    headroom: Callable[[], float] = headroom_gb,
    gone: Callable[[int], bool] = process_gone,
    beside: Callable[[], bool] | None = None,
    soft: bool = False,
    claim: bool = False,
) -> int:
    """Wait for the GPU lease and `need_gb` of free memory, run `cmd` while renewing the lease, then release. With `claim`
    a job that started beside another takes the lease itself as soon as it is free.

    If memory stayed short for `wait_minutes` it returns NO_MEMORY_EXIT (75) without starting `cmd`, or with `soft` starts it.
    """
    if minutes <= 0:
        raise ValueError(f"minutes must be > 0, got {minutes}")
    if poll_s <= 0:
        raise ValueError(f"poll_s must be > 0, got {poll_s}")
    if renew_s <= 0:
        raise ValueError(f"renew_s must be > 0, got {renew_s}")
    if need_gb < 0:
        raise ValueError(f"need_gb must be >= 0, got {need_gb}")
    if wait_minutes < 0:
        raise ValueError(f"wait_minutes must be >= 0, got {wait_minutes}")

    effective_renew_s = min(renew_s, minutes * 60 / 2)
    step = min(poll_s, effective_renew_s)

    now = _acquire_with_memory(conn, holder, minutes, poll_s, need_gb, wait_minutes, clock, sleep, headroom, gone, beside, soft)
    if now is None:
        return NO_MEMORY_EXIT
    leased = lease_holder(conn, now) == holder

    last_renew = now
    lost = False
    proc: Any = None
    rc: int | None = None
    try:
        proc = popen(cmd)
        while (rc := proc.poll()) is None:
            sleep(step)
            now = clock()
            if claim and not leased:
                try:
                    leased = acquire_lease(conn, holder, now, minutes)
                except sqlite3.Error:                   # asked again on the next turn
                    leased = False
                if leased:
                    last_renew = now
                    print("got the graphics card", flush=True)
            if leased and (now - last_renew).total_seconds() >= effective_renew_s:
                last_renew = now
                try:
                    kept = acquire_lease(conn, holder, now, minutes)
                except sqlite3.Error as err:            # the job is worth more than its place in the queue
                    print(f"the lease could not be renewed ({err}); going on", flush=True)
                    continue
                if not kept and not lost:
                    print(f"{lease_holder(conn, now)} took the card while this job was away; going on beside it", flush=True)
                lost = not kept
        return int(rc)
    finally:
        if proc is not None and rc is None and proc.poll() is None:
            _terminate_proc(proc)
        release_lease(conn, holder)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    raw = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="gpu_lease.py",
        usage="python -I tools/gpu_lease.py --holder HOLDER [--minutes MINUTES] [--need-gb GB] "
        "[--wait-minutes MINUTES] -- <cmd...>",
        description="Run a command while holding clipnet's shared GPU lease.",
    )
    parser.add_argument("--holder", required=True, help="Lease holder name (e.g. flagship)")
    parser.add_argument("--minutes", type=int, default=30, help="Lease duration in minutes (default: 30)")
    parser.add_argument("--need-gb", type=float, default=0.0,
                        help="What this step has been seen to use (GB): with less free it waits --wait-minutes, then starts anyway")
    parser.add_argument("--wait-minutes", type=float, default=SHORT_WAIT_MIN,
                        help=f"How long to give memory to come free before starting anyway (default: {SHORT_WAIT_MIN:g})")
    if "--" in raw:
        sep = raw.index("--")
        own_args, cmd = raw[:sep], raw[sep + 1:]
        args = parser.parse_args(own_args)
        if not cmd:
            parser.error("command is required after --")
        args.cmd = cmd
    else:
        parser.add_argument("cmd", nargs="+", help="Command to execute under the lease")
        args = parser.parse_args(raw)
    if args.minutes <= 0:
        parser.error("--minutes must be > 0")
    if args.need_gb < 0:
        parser.error("--need-gb must be >= 0")
    if args.wait_minutes < 0:
        parser.error("--wait-minutes must be >= 0")
    return args


def _own_program(cmd: list[str]) -> list[str]:
    """`cmd` with a relative program path made absolute. Windows looks such a path up along PATH first, so
    `.venv/Scripts/python.exe` could start another project's Python. A bare name (`node`) is left alone."""
    program = Path(cmd[0])
    if len(program.parts) < 2 or not program.is_file():
        return cmd
    return [os.path.abspath(program), *cmd[1:]]


def card_free_mb() -> int:
    """Free memory on the graphics card, 0 when it cannot be read."""
    try:
        free = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True,
                              text=True, check=True, timeout=20).stdout.split()[0]
        return int(free)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def take_seat(conn: sqlite3.Connection, holder: str, now: datetime, free_mb: Callable[[], int] = card_free_mb,
              gone: Callable[[int], bool] = process_gone) -> bool:
    """Room for a batch of test pictures beside whatever holds the card. A batch that has only just started does not show
    in the free memory yet, so its share is set aside: several waiting batches never all take the same gap."""
    if not holder.startswith("stills-"):
        return False
    free = free_mb()
    if free < SEAT_MB:
        return False
    conn.execute("begin immediate")         # look and sit down in one go
    try:
        for (key,) in conn.execute("select key from kv where substr(key, 1, ?) = ?", (len(SEAT_KEY), SEAT_KEY)).fetchall():
            if gone(int(key.rpartition(":")[2])):
                conn.execute("delete from kv where key=?", (key,))
        room = free >= SEAT_MB * (fresh_seats(conn, now) + 1)
        if room:
            conn.execute("insert or replace into kv (key, value) values (?, ?)", (SEAT_KEY + holder, iso(now)))
        conn.commit()
        return room
    except BaseException:
        conn.rollback()
        raise


class Beside:
    """May this batch of test pictures start next to the job that has the card? A job that got it a moment ago is still loading,
    so the card looks emptier than it is: several copies of the voice can fill
    a 12 GB card, and one batch more makes every take crawl. With little memory free in the computer the batch waits for its turn instead."""

    def __init__(self, conn: sqlite3.Connection, holder: str, need_gb: float, clock: Callable[[], datetime] = utc_now,
                 free_mb: Callable[[], int] = card_free_mb, headroom: Callable[[], float] = headroom_gb,
                 gone: Callable[[int], bool] = process_gone) -> None:
        self.conn, self.holder, self.need_gb, self.clock = conn, holder, need_gb, clock
        self.free_mb, self.headroom, self.gone = free_mb, headroom, gone
        self.other: str | None = None
        self.since = clock()

    def __call__(self) -> bool:
        now = self.clock()
        other = lease_holder(self.conn, now)
        if other != self.other:
            self.other, self.since = other, now
        if other is None or (now - self.since).total_seconds() < SETTLE_S or self.headroom() < self.need_gb:
            return False
        return take_seat(self.conn, self.holder, now, self.free_mb, self.gone)


class BesidePictures:
    """May this voice start next to the test pictures that have the card? Pictures are drawn mostly by the processor.
    It never starts beside anything but pictures. One batch's share is left over for a batch that is still loading."""

    def __init__(self, conn: sqlite3.Connection, need_gb: float, clock: Callable[[], datetime] = utc_now,
                 free_mb: Callable[[], int] = card_free_mb, headroom: Callable[[], float] = headroom_gb) -> None:
        self.conn, self.need_gb, self.clock, self.free_mb, self.headroom = conn, need_gb, clock, free_mb, headroom

    def __call__(self) -> bool:
        now = self.clock()
        if not (lease_holder(self.conn, now) or "").startswith("stills-") or self.headroom() < self.need_gb:
            return False
        return self.free_mb() >= VOICE_MB + SEAT_MB * max(1, fresh_seats(self.conn, now))


def _beside(conn: sqlite3.Connection, holder: str, need_gb: float) -> Callable[[], bool] | None:
    if holder.startswith("stills-"):
        return Beside(conn, holder, need_gb)
    return BesidePictures(conn, need_gb) if holder.startswith("voice-") else None


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    tmp_dir = settings.var_dir() / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TEMP"] = str(tmp_dir)
    env["TMP"] = str(tmp_dir)

    holder = f"{args.holder}:{os.getpid()}"
    outer = os.environ.get(HELD_ENV)

    conn = connect(settings.var_dir() / "engine.db")
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT)")
        if outer and lease_holder(conn, utc_now()) == outer:
            # started inside a job that holds the lease: waiting for it would be waiting for ourselves
            print(f"running inside the lease of {outer}", flush=True)
            return subprocess.call(_own_program(args.cmd), env=env)
        env[HELD_ENV] = holder
        try:
            return run_with_lease(
                conn,
                holder,
                _own_program(args.cmd),
                minutes=args.minutes,
                poll_s=POLL_S,
                need_gb=args.need_gb,
                wait_minutes=args.wait_minutes,
                soft=True,                  # it says so and gives way for a while, it never refuses
                popen=functools.partial(subprocess.Popen, env=env),
                beside=_beside(conn, holder, args.need_gb),
                claim=holder.startswith("voice-"),
            )
        finally:
            conn.execute("delete from kv where key=?", (SEAT_KEY + holder,))
            conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
