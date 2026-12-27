"""Tests for tools/gpu_lease.py (shared GPU lease wrapper)."""
from __future__ import annotations

import os
import sqlite3
import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from clipnet.db import iso, parse_iso
from clipnet.restyle.gpu import LEASE_KEY, lease_holder
from tools import gpu_lease
from tools.gpu_lease import run_with_lease

UTC = timezone.utc


class _FakeClock:
    def __init__(self, start: datetime) -> None:
        self.current = start

    def __call__(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> None:
        self.current = self.current + timedelta(seconds=seconds)


class _FakeProc:
    """Fake Popen handle whose poll() returns None twice, then the exit code."""

    def __init__(
        self,
        exit_code: int = 0,
        on_poll: Callable[[], None] | None = None,
        polls: list[int | None] | None = None,
        timeout_on_wait: bool = False,
    ) -> None:
        self._polls: list[int | None] = list(polls) if polls is not None else [None, None, exit_code]
        self._on_poll = on_poll
        self._timeout_on_wait = timeout_on_wait
        self._returncode: int | None = None
        self.terminate_calls = 0
        self.kill_calls = 0
        self.wait_calls: list[float | None] = []

    def poll(self) -> int | None:
        if self._returncode is not None:
            return self._returncode
        if self._on_poll is not None:
            self._on_poll()
        rc = self._polls.pop(0)
        if rc is not None:
            self._returncode = rc
        return rc

    def terminate(self) -> None:
        self.terminate_calls += 1
        if not self._timeout_on_wait:
            self._returncode = -15

    def kill(self) -> None:
        self.kill_calls += 1
        self._returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        if timeout is not None and self._timeout_on_wait and self.kill_calls == 0:
            raise subprocess.TimeoutExpired(cmd=["fake"], timeout=timeout)
        if self._returncode is None:
            self._returncode = 0
        return self._returncode


@pytest.fixture
def kv_conn():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
    yield conn
    conn.close()


def _stored_lease(conn: sqlite3.Connection) -> tuple[str, datetime]:
    row = conn.execute("SELECT value FROM kv WHERE key=?", (LEASE_KEY,)).fetchone()
    assert row is not None
    holder, until_s = row[0].split("|", 1)
    return holder, parse_iso(until_s)


def _stored_until(conn: sqlite3.Connection) -> datetime:
    return _stored_lease(conn)[1]


def test_waits_while_another_holder_has_lease(kv_conn: sqlite3.Connection) -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    other_until = start + timedelta(minutes=10)
    kv_conn.execute(
        "INSERT INTO kv (key, value) VALUES (?, ?)",
        (LEASE_KEY, f"clipline|{iso(other_until)}"),
    )
    kv_conn.commit()

    started_at: list[datetime] = []
    slept: list[float] = []

    def fake_sleep(seconds: float) -> None:
        if clock() < other_until:
            assert not started_at
        slept.append(seconds)
        clock.advance(seconds)

    def fake_popen(_cmd: list[str]) -> _FakeProc:
        started_at.append(clock())
        return _FakeProc(0)

    rc = run_with_lease(
        kv_conn, "flagship", ["python", "job.py"], clock=clock, sleep=fake_sleep, popen=fake_popen
    )

    assert rc == 0
    assert len(started_at) == 1
    assert started_at[0] >= other_until
    assert slept[:20] == [30] * 20
    assert lease_holder(kv_conn, clock()) is None


@pytest.mark.parametrize(("dead", "waits"), [(True, 0), (False, 20)])
def test_takes_over_only_from_a_holder_whose_process_is_gone(
    kv_conn: sqlite3.Connection, dead: bool, waits: int
) -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    kv_conn.execute("INSERT INTO kv (key, value) VALUES (?, ?)",
                    (LEASE_KEY, f"look-quarry:10504|{iso(start + timedelta(minutes=10))}"))
    kv_conn.commit()
    asked: list[int] = []
    waited: list[int] = []
    slept: list[float] = []

    def gone(pid: int) -> bool:
        asked.append(pid)
        return dead

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        clock.advance(seconds)

    def fake_popen(_cmd: list[str]) -> _FakeProc:
        waited.append(len(slept))
        return _FakeProc(0)

    rc = run_with_lease(kv_conn, "film:1", ["job"], clock=clock, sleep=fake_sleep, popen=fake_popen, gone=gone)

    assert rc == 0
    assert set(asked) == {10504}
    assert waited == [waits]


def test_says_once_per_holder_whom_it_waits_for(
    kv_conn: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    first, second = "film-orbit-ep06-render:111", "film-orbit-ep07-voice:222"
    kv_conn.execute("INSERT INTO kv (key, value) VALUES (?, ?)",
                    (LEASE_KEY, f"{first}|{iso(start + timedelta(minutes=2))}"))
    kv_conn.commit()

    def fake_sleep(seconds: float) -> None:
        clock.advance(seconds)
        if clock() == start + timedelta(minutes=2):     # the first holder is done; another takes the card
            kv_conn.execute("UPDATE kv SET value=? WHERE key=?",
                            (f"{second}|{iso(start + timedelta(minutes=4))}", LEASE_KEY))
            kv_conn.commit()

    rc = run_with_lease(kv_conn, "film-orbit-ep05-render:333", ["x"], clock=clock, sleep=fake_sleep, gone=lambda _pid: False,
                        popen=lambda _cmd: _FakeProc(0))

    assert rc == 0
    assert capsys.readouterr().out.splitlines() == [
        f"waiting for the lease held by {first}", f"waiting for the lease held by {second}", "got the graphics card"]


def test_renews_lease_while_child_runs(kv_conn: sqlite3.Connection) -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    observed_untils: list[datetime] = []

    def fake_popen(_cmd: list[str]) -> _FakeProc:
        return _FakeProc(0, on_poll=lambda: observed_untils.append(_stored_until(kv_conn)))

    rc = run_with_lease(
        kv_conn,
        "flagship",
        ["python", "job.py"],
        poll_s=60,
        renew_s=60,
        clock=clock,
        sleep=clock.advance,
        popen=fake_popen,
    )

    assert rc == 0
    assert len(observed_untils) == 3
    forward_moves = sum(b > a for a, b in zip(observed_untils, observed_untils[1:]))
    assert forward_moves >= 2
    assert lease_holder(kv_conn, clock()) is None


def test_releases_lease_on_child_failure(kv_conn: sqlite3.Connection) -> None:
    clock = _FakeClock(datetime(2026, 12, 7, 12, 0, tzinfo=UTC))

    rc = run_with_lease(
        kv_conn,
        "flagship",
        ["python", "fail.py"],
        clock=clock,
        sleep=clock.advance,
        popen=lambda _cmd: _FakeProc(3),
    )

    assert rc == 3
    assert lease_holder(kv_conn, clock()) is None


def test_releases_lease_on_exception(kv_conn: sqlite3.Connection) -> None:
    clock = _FakeClock(datetime(2026, 12, 7, 12, 0, tzinfo=UTC))

    def broken_popen(_cmd: list[str]) -> _FakeProc:
        assert lease_holder(kv_conn, clock()) == "flagship"
        raise OSError("quarry failed")

    with pytest.raises(OSError, match="quarry failed"):
        run_with_lease(
            kv_conn,
            "flagship",
            ["missing.exe"],
            clock=clock,
            sleep=clock.advance,
            popen=broken_popen,
        )

    assert kv_conn.execute("SELECT value FROM kv WHERE key=?", (LEASE_KEY,)).fetchone() is None
    assert lease_holder(kv_conn, clock()) is None


def test_a_job_whose_lease_was_taken_while_the_pc_slept_goes_on(kv_conn: sqlite3.Connection, capsys: pytest.CaptureFixture[str]) -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    proc = _FakeProc(polls=[None, None, None, 0])

    def hijack_on_sleep(seconds: float) -> None:
        clock.advance(seconds)
        kv_conn.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (LEASE_KEY, f"clipline|{iso(clock() + timedelta(minutes=20))}"),
        )
        kv_conn.commit()

    rc = run_with_lease(
        kv_conn,
        "flagship",
        ["python", "job.py"],
        poll_s=60,
        renew_s=60,
        clock=clock,
        sleep=hijack_on_sleep,
        popen=lambda _cmd: proc,
    )

    assert rc == 0
    assert proc.terminate_calls == 0
    assert capsys.readouterr().out.count("going on beside it") == 1
    assert lease_holder(kv_conn, clock()) == "clipline"


def test_an_interrupted_run_kills_a_job_that_does_not_end(kv_conn: sqlite3.Connection) -> None:
    proc = _FakeProc(polls=[None, None, 0], timeout_on_wait=True)

    def interrupt(_seconds: float) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_with_lease(kv_conn, "flagship", ["x"], clock=_FakeClock(datetime(2026, 12, 7, 12, 0, tzinfo=UTC)), sleep=interrupt, popen=lambda _cmd: proc)

    assert proc.terminate_calls == 1 and proc.kill_calls == 1
    assert lease_holder(kv_conn, datetime(2026, 12, 7, 12, 0, tzinfo=UTC)) is None


def test_keyboard_interrupt_in_sleep_terminates_child_and_releases_lease(
    kv_conn: sqlite3.Connection,
) -> None:
    clock = _FakeClock(datetime(2026, 12, 7, 12, 0, tzinfo=UTC))
    proc = _FakeProc(polls=[None, None, 0])

    def interrupt_sleep(_seconds: float) -> None:
        raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        run_with_lease(
            kv_conn,
            "flagship",
            ["python", "job.py"],
            clock=clock,
            sleep=interrupt_sleep,
            popen=lambda _cmd: proc,
        )

    assert proc.terminate_calls == 1
    assert proc.kill_calls == 0
    assert proc.wait_calls == [10]
    assert kv_conn.execute("SELECT value FROM kv WHERE key=?", (LEASE_KEY,)).fetchone() is None
    assert lease_holder(kv_conn, clock()) is None


def test_short_lease_stays_alive_past_initial_expiry_with_default_renew(
    kv_conn: sqlite3.Connection,
) -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    observed: list[tuple[str, datetime]] = []

    def advance_and_check(seconds: float) -> None:
        clock.advance(seconds)
        assert lease_holder(kv_conn, clock()) == "flagship"

    proc = _FakeProc(
        polls=[None] * 6 + [0],
        on_poll=lambda: observed.append(_stored_lease(kv_conn)),
    )

    rc = run_with_lease(
        kv_conn,
        "flagship",
        ["python", "job.py"],
        minutes=2,
        clock=clock,
        sleep=advance_and_check,
        popen=lambda _cmd: proc,
    )

    assert rc == 0
    assert clock() == start + timedelta(minutes=3)
    assert all(h == "flagship" for h, _ in observed)
    assert observed[-1][1] == start + timedelta(minutes=5)
    assert lease_holder(kv_conn, clock()) is None


def test_poll_and_renew_cadence_and_stored_holder(kv_conn: sqlite3.Connection) -> None:
    start = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    observed: list[tuple[str, datetime]] = []

    proc = _FakeProc(
        polls=[None] * 21 + [0],
        on_poll=lambda: observed.append(_stored_lease(kv_conn)),
    )

    rc = run_with_lease(
        kv_conn,
        "flagship",
        ["python", "job.py"],
        poll_s=30,
        renew_s=300,
        clock=clock,
        sleep=clock.advance,
        popen=lambda _cmd: proc,
    )

    assert rc == 0
    assert clock() == start + timedelta(seconds=630)
    assert len(observed) == 22
    assert all(h == "flagship" for h, _ in observed)
    forward_moves = sum(b > a for (_, a), (_, b) in zip(observed, observed[1:]))
    assert forward_moves == 2
    assert observed[-1][1] == start + timedelta(seconds=600) + timedelta(minutes=30)
    assert lease_holder(kv_conn, clock()) is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"minutes": 0},
        {"minutes": -5},
        {"poll_s": 0},
        {"poll_s": -1},
        {"renew_s": 0},
        {"renew_s": -10},
    ],
)
def test_rejects_non_positive_timing_params(
    kv_conn: sqlite3.Connection, kwargs: dict[str, int]
) -> None:
    clock = _FakeClock(datetime(2026, 12, 7, 12, 0, tzinfo=UTC))
    with pytest.raises(ValueError):
        run_with_lease(
            kv_conn,
            "flagship",
            ["python", "job.py"],
            clock=clock,
            sleep=clock.advance,
            popen=lambda _cmd: _FakeProc(0),
            **kwargs,
        )
    assert kv_conn.execute("SELECT value FROM kv WHERE key=?", (LEASE_KEY,)).fetchone() is None


def test_main_passes_pid_qualified_holder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    def fake_run_with_lease(conn, holder, cmd, minutes=30, **kwargs):
        captured["holder"] = holder
        captured["cmd"] = cmd
        captured["minutes"] = minutes
        return 0

    monkeypatch.setattr(gpu_lease, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(gpu_lease, "connect", lambda _path: sqlite3.connect(":memory:"))
    monkeypatch.setattr(gpu_lease, "run_with_lease", fake_run_with_lease)
    monkeypatch.setattr(os, "getpid", lambda: 4242)

    rc = gpu_lease.main(["--holder", "flagship", "--minutes", "15", "--", "python", "job.py"])

    assert rc == 0
    assert captured["holder"] == "flagship:4242"
    assert captured["cmd"] == ["python", "job.py"]
    assert captured["minutes"] == 15


def _memory_run(conn: sqlite3.Connection, clock: _FakeClock, headroom, started: list, **kwargs) -> int:
    def fake_popen(_cmd: list[str]) -> _FakeProc:
        started.append(clock())
        return _FakeProc(0)

    return run_with_lease(
        conn, "render:1", ["x"], clock=clock, sleep=clock.advance, popen=fake_popen,
        headroom=headroom, **kwargs,
    )


def test_lease_waits_then_gives_up_without_starting(kv_conn: sqlite3.Connection) -> None:
    clock = _FakeClock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    started: list[datetime] = []
    checks: list[datetime] = []

    def short_on_memory() -> float:
        checks.append(clock())
        assert lease_holder(kv_conn, clock()) == "render:1"  # checked after the lease is taken
        return 5.0

    rc = _memory_run(kv_conn, clock, short_on_memory, started, need_gb=14, wait_minutes=1, poll_s=30)

    assert rc == 75
    assert started == []
    assert len(checks) == 3  # at 0 s, 30 s and 60 s
    assert lease_holder(kv_conn, clock()) is None  # the lease is not held while waiting


def test_lease_is_free_for_others_while_memory_wait_sleeps(kv_conn: sqlite3.Connection) -> None:
    clock = _FakeClock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    seen_during_sleep: list[str | None] = []

    def sleep(seconds: float) -> None:
        seen_during_sleep.append(lease_holder(kv_conn, clock()))
        clock.advance(seconds)

    rc = run_with_lease(
        kv_conn, "render:1", ["x"], need_gb=14, wait_minutes=1, poll_s=30, headroom=lambda: 5.0,
        clock=clock, sleep=sleep, popen=lambda _cmd: _FakeProc(0),
    )

    assert rc == 75
    assert seen_during_sleep == [None, None]


def test_lease_starts_once_memory_frees(kv_conn: sqlite3.Connection) -> None:
    clock = _FakeClock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    free = iter([5.0, 5.0, 16.0])
    started: list[datetime] = []

    rc = _memory_run(kv_conn, clock, lambda: next(free), started, need_gb=14)

    assert rc == 0
    assert len(started) == 1
    assert started[0] == datetime(2026, 12, 9, 12, 1, tzinfo=UTC)  # two 30 s polls, then it ran
    assert lease_holder(kv_conn, clock()) is None


def test_zero_need_never_asks_for_memory(kv_conn: sqlite3.Connection) -> None:
    clock = _FakeClock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    started: list[datetime] = []

    def must_not_be_called() -> float:
        raise AssertionError("headroom must not be called when need_gb is 0")

    rc = _memory_run(kv_conn, clock, must_not_be_called, started)

    assert rc == 0
    assert len(started) == 1


@pytest.mark.parametrize("kwargs", [{"need_gb": -1}, {"wait_minutes": -1}])
def test_rejects_negative_memory_params(kv_conn: sqlite3.Connection, kwargs: dict[str, int]) -> None:
    clock = _FakeClock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    with pytest.raises(ValueError):
        run_with_lease(
            kv_conn, "render:1", ["x"], clock=clock, sleep=clock.advance,
            popen=lambda _cmd: _FakeProc(0), **kwargs,
        )
    assert kv_conn.execute("SELECT value FROM kv WHERE key=?", (LEASE_KEY,)).fetchone() is None


def test_cli_gives_short_memory_a_few_minutes_and_never_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # no hard limit: it waits, then starts
    captured: dict[str, object] = {}

    def fake_run_with_lease(conn, holder, cmd, minutes=30, **kwargs):
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(gpu_lease, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(gpu_lease, "connect", lambda _path: sqlite3.connect(":memory:"))
    monkeypatch.setattr(gpu_lease, "run_with_lease", fake_run_with_lease)

    monkeypatch.setattr(gpu_lease, "headroom_gb", lambda: 3.0)
    argv = ["--holder", "voice", "--need-gb", "14", "--wait-minutes", "10", "--", "python", "j.py"]
    rc = gpu_lease.main(argv)

    assert rc == 0
    assert captured["need_gb"] == 14 and captured["wait_minutes"] == 10
    assert captured["soft"] is True         # it gives memory a few minutes and then starts: soft locks


@pytest.mark.parametrize(("holder", "free", "beside"), [("stills-kept:1", 4000, True), ("stills-kept:1", 500, False), ("voice-kept:1", 9000, False)])
def test_only_test_pictures_run_beside_another_job_and_only_when_they_fit(
    monkeypatch: pytest.MonkeyPatch, kv_conn: sqlite3.Connection, holder: str, free: int, beside: bool
) -> None:
    done = subprocess.CompletedProcess([], 0, stdout=f"{free}\n")
    monkeypatch.setattr(gpu_lease.subprocess, "run", lambda *a, **k: done)

    assert gpu_lease.take_seat(kv_conn, holder, datetime(2026, 12, 25, 18, 0, tzinfo=UTC), gone=lambda _pid: False) is beside


def test_waiting_pictures_do_not_all_take_the_same_gap(kv_conn: sqlite3.Connection) -> None:
    now = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
    seat = lambda who, at, free, gone=lambda _pid: False: gpu_lease.take_seat(kv_conn, who, at, lambda: free, gone)

    assert seat("stills-a:1", now, 1800)
    assert not seat("stills-b:2", now, 1800)                                  # a's share does not show on the card yet
    assert seat("stills-b:2", now, 3100)                                      # room for both
    assert seat("stills-c:3", now + timedelta(minutes=5), 1800)               # both have settled: the reading is true again
    assert seat("stills-d:4", now + timedelta(minutes=5), 1800, lambda pid: pid == 3)     # c died and gives its share back


def test_pictures_start_as_soon_as_room_opens_and_leave_the_lease_alone(kv_conn: sqlite3.Connection) -> None:
    start = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    voice = f"voice-kept:9|{iso(start + timedelta(minutes=60))}"
    kv_conn.execute("INSERT INTO kv VALUES (?, ?)", (LEASE_KEY, voice))
    kv_conn.commit()
    started: list[datetime] = []

    rc = run_with_lease(
        kv_conn, "stills-kept:1", ["node"], poll_s=5, clock=clock, sleep=clock.advance, gone=lambda _pid: False,
        popen=lambda _cmd: started.append(clock()) or _FakeProc(0), beside=lambda: clock() >= start + timedelta(minutes=2),
    )

    assert rc == 0
    assert started == [start + timedelta(minutes=2)]
    assert kv_conn.execute("SELECT value FROM kv WHERE key=?", (LEASE_KEY,)).fetchone()[0] == voice


def test_cli_memory_flags_default_to_no_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_run_with_lease(conn, holder, cmd, minutes=30, **kwargs):
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(gpu_lease, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(gpu_lease, "connect", lambda _path: sqlite3.connect(":memory:"))
    monkeypatch.setattr(gpu_lease, "run_with_lease", fake_run_with_lease)

    gpu_lease.main(["--holder", "voice", "--", "python", "j.py"])

    assert not captured.get("need_gb")


@pytest.mark.parametrize("error", [OSError("GlobalMemoryStatusEx failed"), KeyboardInterrupt()])
def test_failing_memory_probe_releases_the_lease(kv_conn: sqlite3.Connection, error: BaseException) -> None:
    clock = _FakeClock(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    started: list[datetime] = []

    def broken_probe() -> float:
        assert lease_holder(kv_conn, clock()) == "render:1"
        raise error

    with pytest.raises(type(error)):
        _memory_run(kv_conn, clock, broken_probe, started, need_gb=14)

    assert started == []
    assert lease_holder(kv_conn, clock()) is None
    assert kv_conn.execute("SELECT value FROM kv WHERE key=?", (LEASE_KEY,)).fetchone() is None


def test_cli_relative_program_path_becomes_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows searches PATH for a relative program path, so another project's `.venv` could run instead of ours."""
    captured: list[list[str]] = []
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "tool.exe").write_bytes(b"")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(gpu_lease, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(gpu_lease, "connect", lambda _path: sqlite3.connect(":memory:"))
    monkeypatch.setattr(gpu_lease, "run_with_lease", lambda _conn, _holder, cmd, **_kw: captured.append(cmd) or 0)

    gpu_lease.main(["--holder", "x", "--", "bin/tool.exe", "bin/tool.exe"])
    gpu_lease.main(["--holder", "x", "--", "node", "a.mjs"])

    assert captured == [[str(tmp_path / "bin" / "tool.exe"), "bin/tool.exe"], ["node", "a.mjs"]]


def _main_with(monkeypatch, tmp_path, outer: str | None, held_by: str | None) -> tuple[list[list[str]], list[str]]:
    """Run main() with a stubbed lease and process: (commands run directly, commands run under the lease)."""
    db = tmp_path / "lease.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
    if held_by is not None:
        until = datetime.now(UTC) + timedelta(minutes=30)
        conn.execute("INSERT INTO kv VALUES (?, ?)", (LEASE_KEY, f"{held_by}|{iso(until)}"))
    conn.commit()
    conn.close()
    direct: list[list[str]] = []
    leased: list[str] = []
    monkeypatch.setattr(gpu_lease, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(gpu_lease, "connect", lambda _path: sqlite3.connect(db))
    monkeypatch.setattr(gpu_lease.subprocess, "call", lambda cmd, env: direct.append(cmd) or 7)
    monkeypatch.setattr(gpu_lease, "run_with_lease", lambda _c, holder, _cmd, **_k: leased.append(holder) or 0)
    monkeypatch.delenv(gpu_lease.HELD_ENV, raising=False)
    if outer is not None:
        monkeypatch.setenv(gpu_lease.HELD_ENV, outer)
    rc = gpu_lease.main(["--holder", "inner", "--", "node", "x"])
    assert rc == (7 if direct else 0)
    return direct, leased


def test_a_command_inside_the_lease_runs_at_once_instead_of_waiting_for_itself(monkeypatch, tmp_path):
    direct, leased = _main_with(monkeypatch, tmp_path, outer="outer:11", held_by="outer:11")
    assert direct == [["node", "x"]]
    assert leased == []


@pytest.mark.parametrize("held_by", [None, "someone-else:12"])
def test_a_stale_outer_name_does_not_skip_the_lease(monkeypatch, tmp_path, held_by):
    direct, leased = _main_with(monkeypatch, tmp_path, outer="outer:11", held_by=held_by)
    assert direct == []
    assert leased == [f"inner:{os.getpid()}"]


def test_the_child_is_told_who_holds_the_lease(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(gpu_lease, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(gpu_lease, "connect", lambda _path: sqlite3.connect(":memory:"))
    monkeypatch.setattr(gpu_lease, "run_with_lease", lambda _c, _h, _cmd, **k: seen.update(k["popen"].keywords["env"]) or 0)
    monkeypatch.delenv(gpu_lease.HELD_ENV, raising=False)
    gpu_lease.main(["--holder", "outer", "--", "node", "x"])
    assert seen[gpu_lease.HELD_ENV] == f"outer:{os.getpid()}"


@pytest.mark.parametrize(("other", "free", "memory", "starts"), [
    ("stills-a:1", 9000, 20.0, True), ("stills-a:1", 4000, 20.0, False), ("stills-a:1", 9000, 2.0, False),
    ("film-willow-ep07-render:1", 9000, 20.0, False), ("voice-willow-ep07:1", 9000, 20.0, False),
])
def test_a_voice_starts_beside_test_pictures_only_and_only_when_it_fits(kv_conn, other, free, memory, starts) -> None:
    now = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)
    kv_conn.execute("INSERT INTO kv VALUES (?, ?)", (LEASE_KEY, f"{other}|{iso(now + timedelta(minutes=30))}"))
    ask = gpu_lease.BesidePictures(kv_conn, 6.0, lambda: now, lambda: free, lambda: memory)
    assert ask() is starts


def test_a_voice_that_started_beside_pictures_takes_the_lease_when_it_is_free(kv_conn) -> None:
    start = datetime(2026, 12, 26, 18, 0, tzinfo=UTC)
    clock = _FakeClock(start)
    kv_conn.execute("INSERT INTO kv VALUES (?, ?)", (LEASE_KEY, f"stills-a:1|{iso(start + timedelta(seconds=12))}"))
    kv_conn.commit()
    seen: list[str | None] = []
    proc = _FakeProc(on_poll=lambda: seen.append(lease_holder(kv_conn, clock())), polls=[None, None, None, None, 0])

    rc = run_with_lease(kv_conn, "voice-willow-ep07:2", ["x"], poll_s=5, clock=clock, sleep=clock.advance, popen=lambda _c: proc,
                        gone=lambda _pid: False, beside=lambda: True, claim=True)

    assert rc == 0 and seen[0] == "stills-a:1" and seen[-1] == "voice-willow-ep07:2"
    assert lease_holder(kv_conn, clock()) is None
