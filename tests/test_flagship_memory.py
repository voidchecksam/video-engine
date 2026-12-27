"""Tests for clipnet/flagship/memory.py (free memory check before a heavy step)."""
from __future__ import annotations

from clipnet.flagship.memory import headroom_gb, windows_memory

GIB = 2**30


def test_headroom_is_the_smaller_of_physical_and_commit() -> None:
    assert headroom_gb(lambda: (20 * GIB, 6 * GIB)) == 6.0


def test_headroom_uses_physical_when_it_is_smaller() -> None:
    assert headroom_gb(lambda: (3 * GIB, 9 * GIB)) == 3.0


def test_headroom_converts_bytes_to_gigabytes() -> None:
    assert headroom_gb(lambda: (GIB + GIB // 2, 8 * GIB)) == 1.5


def test_windows_memory_reports_positive_byte_counts() -> None:
    avail_phys, avail_commit = windows_memory()
    assert avail_phys > 0
    assert avail_commit > 0
