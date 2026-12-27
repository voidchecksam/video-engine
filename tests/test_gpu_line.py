"""Whoever has waited longest for the graphics card goes next. Without a line, a film's render can be passed again and
again, because every job only looks now and then and the first to look takes the card."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from clipnet.restyle.gpu import acquire_lease, lease_holder
from tools.gpu_lease import LINE_STALE_S, Line, run_with_lease

T0 = datetime(2026, 12, 27, 1, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class Done:
    def poll(self) -> int:
        return 0


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
    yield c
    c.close()


def _waiting(conn: sqlite3.Connection) -> int:
    return conn.execute("select count(*) from kv where key like 'gpu.wait.%'").fetchone()[0]


def test_the_one_who_came_first_is_ahead(conn):
    film, pictures = Line(conn, "film:1", T0), Line(conn, "stills-a:2", T0 + timedelta(seconds=9))
    now = T0 + timedelta(seconds=10)
    assert film.ahead(now) is None
    assert pictures.ahead(now) == "film:1"
    assert film.ahead(now) is None


def test_two_that_came_together_agree_on_who_is_first(conn):
    a, b = Line(conn, "film:1", T0), Line(conn, "film:2", T0)
    a.ahead(T0), b.ahead(T0)
    assert (a.ahead(T0), b.ahead(T0)) == (None, "film:1")


def test_one_that_stopped_looking_holds_nobody_up(conn):
    Line(conn, "film:1", T0).ahead(T0)
    late = Line(conn, "stills-a:2", T0 + timedelta(seconds=1))
    assert late.ahead(T0 + timedelta(seconds=2)) == "film:1"
    assert late.ahead(T0 + timedelta(seconds=LINE_STALE_S + 1)) is None


def test_one_that_goes_on_looking_keeps_its_place(conn):
    film, late = Line(conn, "film:1", T0), Line(conn, "stills-a:2", T0 + timedelta(seconds=1))
    for s in range(0, LINE_STALE_S * 3, 5):
        now = T0 + timedelta(seconds=s)
        assert film.ahead(now) is None
    assert late.ahead(now) == "film:1"


def test_a_free_card_is_left_to_the_one_who_waited_longer(conn, capsys):
    clock = Clock()
    film = Line(conn, "film:1", T0 - timedelta(minutes=5))
    film.ahead(T0)
    started: list[datetime] = []

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        if clock() < T0 + timedelta(seconds=30):
            film.ahead(clock())
            assert lease_holder(conn, clock()) is None
        elif not started and film is not None:
            film.leave()

    rc = run_with_lease(conn, "stills-a:2", ["x"], poll_s=5, clock=clock, sleep=sleep,
                        popen=lambda _c: started.append(clock()) or Done())
    assert rc == 0
    assert started[0] >= T0 + timedelta(seconds=30)
    assert "film:1 is next in line" in capsys.readouterr().out


def test_a_job_leaves_the_line_when_it_starts(conn):
    clock = Clock()
    seen: list[int] = []
    run_with_lease(conn, "film:1", ["x"], clock=clock, sleep=clock.sleep, popen=lambda _c: seen.append(_waiting(conn)) or Done())
    assert seen == [0]


def test_a_job_started_beside_another_leaves_the_line(conn):
    clock = Clock()
    acquire_lease(conn, "voice-x:9", T0, 30)
    seen: list[int] = []
    run_with_lease(conn, "stills-a:2", ["x"], clock=clock, sleep=clock.sleep, beside=lambda: True,
                   popen=lambda _c: seen.append(_waiting(conn)) or Done())
    assert seen == [0]


def test_a_job_short_of_memory_lets_the_others_pass_and_keeps_its_place(conn):
    clock = Clock()
    other = Line(conn, "stills-a:2", T0 + timedelta(seconds=1))
    asleep: list[str | None] = []

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        asleep.append(other.ahead(clock()))

    free = iter([5.0, 5.0, 5.0, 20.0])
    run_with_lease(conn, "film:1", ["x"], poll_s=5, need_gb=14, wait_minutes=30, headroom=lambda: next(free), clock=clock,
                   sleep=sleep, popen=lambda _c: Done())
    assert asleep == [None, None, None]


def test_an_interrupted_wait_leaves_the_line(conn):
    clock = Clock()
    acquire_lease(conn, "voice-x:9", T0, 30)

    def stop(_s: float) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_with_lease(conn, "film:1", ["x"], clock=clock, sleep=stop, popen=lambda _c: Done(), gone=lambda _p: False)
    assert _waiting(conn) == 0
