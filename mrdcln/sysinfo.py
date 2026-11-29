"""Read-only system facts for the Dashboard: memory, CPU load, system drive, uptime, Windows version,
number of startup entries.

Nothing here writes anything. Every reader is injectable so the logic can be tested without Windows,
and every function returns None / 0 / empty instead of raising (non-Windows, missing keys, API errors).
"""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from typing import Callable, Optional

from . import system

# ------------------------------------------------------------------------------- memory
@dataclass
class Memory:
    total: int
    available: int

    @property
    def used(self) -> int:
        return max(0, self.total - self.available)

    @property
    def percent(self) -> float:
        return 100.0 * self.used / self.total if self.total else 0.0


def memory_status() -> Optional[Memory]:
    """Physical memory (GlobalMemoryStatusEx), or None."""
    if not system.IS_WINDOWS:
        return None
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return None
        return Memory(int(st.ullTotalPhys), int(st.ullAvailPhys))
    except Exception:
        return None


# ------------------------------------------------------------------------------- CPU
def _system_times() -> Optional[tuple[int, int, int]]:
    """(idle, kernel, user) in 100 ns units from GetSystemTimes; kernel includes idle."""
    if not system.IS_WINDOWS:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None

        def val(ft):
            return (ft.dwHighDateTime << 32) | ft.dwLowDateTime
        return val(idle), val(kernel), val(user)
    except Exception:
        return None


class CpuMeter:
    """CPU load in percent between two consecutive `sample()` calls (the first call primes it and returns None)."""

    def __init__(self, reader: Callable[[], Optional[tuple[int, int, int]]] = _system_times):
        self.reader = reader
        self.prev: Optional[tuple[int, int, int]] = None

    def sample(self) -> Optional[float]:
        cur = self.reader()
        if cur is None:
            return None
        prev, self.prev = self.prev, cur
        if prev is None:
            return None
        idle = cur[0] - prev[0]
        total = (cur[1] - prev[1]) + (cur[2] - prev[2])      # kernel already contains idle time
        if total <= 0:
            return None
        return max(0.0, min(100.0, 100.0 * (total - idle) / total))


# ------------------------------------------------------------------------------- drive, uptime, version
def system_drive() -> str:
    root = os.environ.get("SystemDrive") or (os.environ.get("SystemRoot", "C:\\")[:2] or "C:")
    return root if root.endswith(("\\", "/")) else root + "\\"


def drive_usage(path: Optional[str] = None) -> Optional[tuple[int, int]]:
    """(used, total) bytes of the system drive, or None."""
    try:
        u = shutil.disk_usage(path or system_drive())
        return int(u.used), int(u.total)
    except Exception:
        return None


def uptime_seconds() -> Optional[float]:
    """Seconds since the PC booted (GetTickCount64), or None."""
    if not system.IS_WINDOWS:
        return None
    try:
        import ctypes

        fn = ctypes.windll.kernel32.GetTickCount64
        fn.restype = ctypes.c_ulonglong
        return fn() / 1000.0
    except Exception:
        return None


def split_uptime(seconds: float) -> tuple[int, int, int]:
    """Seconds -> (days, hours, minutes)."""
    s = max(0, int(seconds))
    return s // 86400, (s % 86400) // 3600, (s % 3600) // 60


def windows_name(build: Optional[int] = None) -> tuple[str, int]:
    """('11' or '10', build number): Windows 11 starts at build 22000. ('', 0) when unknown."""
    if build is None:
        build = system.windows_build()
    if not build:
        return "", 0
    return ("11" if build >= 22000 else "10"), build


# ------------------------------------------------------------------------------- startup entries
RUN_KEYS = (
    ("HKEY_CURRENT_USER", r"Software\Microsoft\Windows\CurrentVersion\Run"),
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"),
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"),
)


def _count_values(hive: str, path: str) -> int:
    import winreg

    root = {"HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER, "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE}[hive]
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ) as key:
            return winreg.QueryInfoKey(key)[1]
    except OSError:
        return 0


def startup_count(counter: Optional[Callable[[str, str], int]] = None) -> Optional[int]:
    """Number of entries in the HKCU/HKLM Run keys (read-only), or None when the registry is unavailable."""
    if counter is None:
        if not system.IS_WINDOWS:
            return None
        counter = _count_values
    total = 0
    for hive, path in RUN_KEYS:
        try:
            total += counter(hive, path)
        except Exception:
            continue
    return total


# ------------------------------------------------------------------------------- everything at once
def drive_label(path: Optional[str] = None) -> str:
    return (path or system_drive()).rstrip("\\/") or "C:"
