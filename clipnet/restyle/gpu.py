"""One graphics card, many jobs: a lease in the `kv` table so two heavy jobs do not load models at the same time.

The lease row is `gpu.lease` = "<holder>|<until ISO UTC>". A lease past its `until` is free, so a crashed holder
can't block the card for longer than its lease.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from clipnet.db import iso, parse_iso

LEASE_KEY = "gpu.lease"
SEAT_KEY = "gpu.beside."     # a batch of test pictures running beside the holder: gpu.beside.<holder> = when it started
SEAT_MB = 1500              # what one such batch may take on the card
SETTLE_S = 90               # a job started less than this ago may not show on the card yet


def _read(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("select value from kv where key=?", (LEASE_KEY,)).fetchone()
    return None if row is None else row[0]


def _parts(value: str | None) -> tuple[str, datetime] | None:
    if value is None or "|" not in value:
        return None
    holder, until = value.split("|", 1)
    return holder, parse_iso(until)


def lease_holder(conn: sqlite3.Connection, now: datetime) -> str | None:
    current = _parts(_read(conn))
    return current[0] if current and current[1] > now else None


def fresh_seats(conn: sqlite3.Connection, now: datetime) -> int:
    """Batches of test pictures that started too recently to show in the card's free memory."""
    rows = conn.execute("select value from kv where substr(key, 1, ?) = ?", (len(SEAT_KEY), SEAT_KEY)).fetchall()
    return sum((now - parse_iso(row[0])).total_seconds() < SETTLE_S for row in rows)


def acquire_lease(conn: sqlite3.Connection, holder: str, now: datetime, minutes: int) -> bool:
    """Take or renew the lease. The write only lands on the row that was just read: of two jobs that both saw the card free,
    one gets it, and the other is told so now instead of being ended at its first renewal."""
    seen = _read(conn)
    other = _parts(seen)
    if other is not None and other[1] > now and other[0] != holder:
        return False
    value = f"{holder}|{iso(now + timedelta(minutes=minutes))}"
    if seen is None:
        cur = conn.execute("insert into kv (key, value) values (?, ?) on conflict(key) do nothing", (LEASE_KEY, value))
    else:
        cur = conn.execute("update kv set value=? where key=? and value=?", (value, LEASE_KEY, seen))
    conn.commit()
    return cur.rowcount == 1


def release_lease(conn: sqlite3.Connection, holder: str) -> None:
    seen = _read(conn)
    current = _parts(seen)
    if current and current[0] == holder:
        conn.execute("delete from kv where key=? and value=?", (LEASE_KEY, seen))
        conn.commit()
