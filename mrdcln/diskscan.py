"""Disk usage scan for the Disk page. STRICTLY READ-ONLY: it only lists folders and reads file sizes.

`scan_folder(path)` walks one folder and returns the size of every sub-folder, the files directly inside it
and the largest files beneath it. It never follows symlinks or junctions (so a link can't send it around the
disk or count a folder twice), skips what it can't read, can be cancelled, and keeps memory small: sizes are
added up per top-level child while walking, only the directory stack and ten file names are ever kept.
"""
from __future__ import annotations

import heapq
import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import system

REPARSE_POINT = 0x400        # FILE_ATTRIBUTE_REPARSE_POINT: junctions, symlinks, OneDrive placeholders...
TOP_FILES = 10


@dataclass
class Child:
    name: str
    path: str
    size: int = 0
    files: int = 0


@dataclass
class ScanResult:
    path: str
    total: int = 0                    # bytes in the whole folder
    files: int = 0                    # files seen (all levels)
    dirs: list = field(default_factory=list)          # [Child], biggest first
    loose_size: int = 0               # files directly inside `path`
    loose_files: int = 0
    top_files: list = field(default_factory=list)     # [(size, path)], biggest first
    errors: int = 0                   # entries that could not be read
    cancelled: bool = False
    seconds: float = 0.0


def is_link(entry) -> bool:
    """True for symlinks, junctions and other reparse points: never followed."""
    try:
        if entry.is_symlink():
            return True
        attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
        return bool(attrs & REPARSE_POINT)
    except OSError:
        return True


def scan_folder(path: str, cancel: Optional[threading.Event] = None,
                progress: Optional[Callable[[int, int], None]] = None, scandir=os.scandir,
                top_n: int = TOP_FILES, clock=time.monotonic, tick: float = 0.15) -> ScanResult:
    """Sizes of everything under `path`. progress(files_seen, bytes_seen) is called at most every `tick` s."""
    start = clock()
    res = ScanResult(path=path)
    heap: list = []                   # min-heap of (size, path): the biggest `top_n` files
    last = [start]

    def note_file(size: int, fpath: str) -> None:
        if len(heap) < top_n:
            heapq.heappush(heap, (size, fpath))
        elif size > heap[0][0]:
            heapq.heapreplace(heap, (size, fpath))

    def tick_progress() -> None:
        now = clock()
        if progress and now - last[0] >= tick:
            last[0] = now
            progress(res.files, res.total)

    def stopped() -> bool:
        return bool(cancel is not None and cancel.is_set())

    try:
        top = scandir(path)
    except OSError:
        res.errors += 1
        res.seconds = clock() - start
        return res
    children: list[tuple[Child, str]] = []
    with top:
        for entry in top:
            try:
                if is_link(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    children.append((Child(entry.name, entry.path), entry.path))
                elif entry.is_file(follow_symlinks=False):
                    size = entry.stat(follow_symlinks=False).st_size
                    res.loose_size += size
                    res.loose_files += 1
                    res.files += 1
                    res.total += size
                    note_file(size, entry.path)
            except OSError:
                res.errors += 1

    for child, root in children:
        stack = [root]
        while stack:
            if stopped():
                res.cancelled = True
                break
            current = stack.pop()
            try:
                it = scandir(current)
            except OSError:
                res.errors += 1
                continue
            with it:
                for entry in it:
                    try:
                        if is_link(entry):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            size = entry.stat(follow_symlinks=False).st_size
                            child.size += size
                            child.files += 1
                            res.files += 1
                            res.total += size
                            note_file(size, entry.path)
                    except OSError:
                        res.errors += 1
            tick_progress()
        if res.cancelled:
            break
        res.dirs.append(child)

    res.dirs.sort(key=lambda c: (-c.size, c.name.casefold()))
    res.top_files = sorted(heap, key=lambda x: (-x[0], x[1]))
    res.seconds = clock() - start
    if progress:
        progress(res.files, res.total)
    return res


# --------------------------------------------------------------------------- #
# Drives and navigation helpers
# --------------------------------------------------------------------------- #
def fixed_drives() -> list[str]:
    """Roots of the fixed (local hard) drives, e.g. ['C:\\\\', 'D:\\\\']; [] away from Windows."""
    if not system.IS_WINDOWS:
        return []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        out = []
        for i in range(26):
            if mask & (1 << i):
                root = f"{chr(65 + i)}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(root) == 3:      # DRIVE_FIXED
                    out.append(root)
        return out
    except Exception:
        return []


def system_drive(drives: list[str]) -> str:
    """The Windows drive if it is in the list, else the first one ('' when there is none)."""
    sd = os.environ.get("SystemDrive", "C:").rstrip("\\/") + "\\"
    return next((d for d in drives if d.lower() == sd.lower()), drives[0] if drives else "")


def drive_usage(root: str) -> Optional[tuple[int, int, int]]:
    """(total, used, free) bytes of the drive holding `root`, or None."""
    try:
        u = shutil.disk_usage(root)
        return u.total, u.used, u.free
    except OSError:
        return None


def parent_within(path: str, root: str) -> Optional[str]:
    """The folder above `path`, or None when `path` is already the root of the scan."""
    norm = lambda p: os.path.normcase(os.path.normpath(p))
    if norm(path) == norm(root):
        return None
    parent = os.path.dirname(os.path.normpath(path))
    if not parent or norm(parent) == norm(path):
        return None
    if not norm(parent).startswith(norm(root)):
        return None
    return parent


def bar(fraction: float, width: int = 14) -> str:
    """A small text bar: bar(0.5, 4) -> '██░░'."""
    fraction = 0.0 if fraction != fraction else max(0.0, min(1.0, fraction))
    n = round(fraction * width)
    if fraction > 0 and n == 0:
        n = 1                     # anything that exists shows at least one block
    return "█" * n + "░" * (width - n)


def open_in_explorer(path: str, opener: Optional[Callable[[str], None]] = None) -> bool:
    """Opens an existing folder in Explorer (user interaction only; nothing is changed)."""
    if not os.path.isdir(path):
        return False
    (opener or system.open_target)(path)
    return True
