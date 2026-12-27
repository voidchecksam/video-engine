"""Free memory check for heavy steps.

Windows can run out of committed memory while RAM still looks free, so the check takes the smaller of free RAM
and free commit.
"""
from __future__ import annotations

import ctypes
from collections.abc import Callable

GIB = 2**30


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def windows_memory() -> tuple[int, int]:
    """Return (free physical bytes, free commit bytes) from GlobalMemoryStatusEx."""
    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(_MemoryStatusEx)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
        raise OSError("GlobalMemoryStatusEx failed")
    return int(status.ullAvailPhys), int(status.ullAvailPageFile)


def headroom_gb(probe: Callable[[], tuple[int, int]] = windows_memory) -> float:
    """Free memory in GB: the smaller of free physical memory and free commit."""
    avail_phys, avail_commit = probe()
    return min(avail_phys, avail_commit) / GIB
