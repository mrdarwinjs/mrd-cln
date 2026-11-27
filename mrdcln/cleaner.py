"""Real (not fake) and safe temporary file cleanup.

All deletions go through the `safety` module. System components such as
the Windows Update cache, Prefetch and the registry are deliberately left alone.
"""
from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from . import safety
from .system import IS_WINDOWS


@dataclass(frozen=True)
class CleanTarget:
    id: str
    name: str
    description: str
    env: str               # environment variable the root folder is based on
    subpath: str = ""      # subpath appended to env
    pattern: Optional[str] = None   # only top-level items matching this pattern
    default: bool = True
    needs_admin: bool = False

    def path(self) -> Optional[str]:
        base = os.environ.get(self.env)
        if not base:
            return None
        return os.path.join(base, self.subpath) if self.subpath else base


TARGETS: tuple[CleanTarget, ...] = (
    CleanTarget("user_temp", "User temporary files", "%TEMP% folder", "TEMP"),
    CleanTarget("windows_temp", "Windows temporary files", "C:\\Windows\\Temp",
                "SystemRoot", "Temp", needs_admin=True),
    CleanTarget("crash_dumps", "Crash dumps", "Application crash dumps", "LOCALAPPDATA", "CrashDumps"),
    CleanTarget("wer_archive", "Error report archive", "Windows Error Reporting archive",
                "ProgramData", os.path.join("Microsoft", "Windows", "WER", "ReportArchive"), needs_admin=True),
    CleanTarget("wer_queue", "Error report queue", "Unsent error reports",
                "ProgramData", os.path.join("Microsoft", "Windows", "WER", "ReportQueue"), needs_admin=True),
    CleanTarget("d3d_cache", "DirectX shader cache", "Rebuilt when needed",
                "LOCALAPPDATA", "D3DSCache"),
    CleanTarget("thumb_cache", "Thumbnail cache", "Explorer thumbnails (files in use are skipped)",
                "LOCALAPPDATA", os.path.join("Microsoft", "Windows", "Explorer"), pattern="thumbcache_*.db"),
    CleanTarget("recycle_bin", "Recycle Bin", "Files in the bin are permanently deleted", "SystemDrive",
                default=False),
)

TARGETS_BY_ID = {t.id: t for t in TARGETS}


@dataclass
class ScanResult:
    target: CleanTarget
    files: int
    bytes: int
    available: bool
    reason: str = ""


@dataclass
class CleanReport:
    files: int = 0
    bytes: int = 0
    skipped: int = 0
    dry_run: bool = False
    blocked: list[str] = None  # roots rejected for safety reasons

    def __post_init__(self):
        if self.blocked is None:
            self.blocked = []


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _recycle_bin_size() -> tuple[int, int]:
    if not IS_WINDOWS:
        return 0, 0

    class SHQUERYRBINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]

    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    try:
        if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0:
            return int(info.i64NumItems), int(info.i64Size)
    except Exception:
        pass
    return 0, 0


def _empty_recycle_bin() -> bool:
    if not IS_WINDOWS:
        return False
    flags = 0x1 | 0x2 | 0x4  # NOCONFIRMATION | NOPROGRESSUI | NOSOUND
    try:
        return ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags) in (0, -2147418113)
    except Exception:
        return False


def scan(targets: Iterable[CleanTarget]) -> list[ScanResult]:
    results = []
    for t in targets:
        if t.id == "recycle_bin":
            n, size = _recycle_bin_size()
            results.append(ScanResult(t, n, size, IS_WINDOWS))
            continue
        root = t.path()
        if not root or not os.path.isdir(root):
            results.append(ScanResult(t, 0, 0, False, "Folder not found"))
            continue
        try:
            safety.validate_clean_root(root)
        except safety.SafetyError as exc:
            results.append(ScanResult(t, 0, 0, False, str(exc)))
            continue
        n, size = safety.measure(root, t.pattern)
        results.append(ScanResult(t, n, size, True))
    return results


def clean(targets: Iterable[CleanTarget], *, dry_run: bool = False, min_age_hours: float = 24,
          log: Callable[[str], None] = print) -> CleanReport:
    report = CleanReport(dry_run=dry_run)
    prefix = "[DRY RUN] " if dry_run else ""
    for t in targets:
        if t.id == "recycle_bin":
            n, size = _recycle_bin_size()
            if n == 0:
                log(f"{prefix}{t.name}: already empty")
                continue
            if dry_run or _empty_recycle_bin():
                report.files += n
                report.bytes += size
                log(f"{prefix}{t.name}: {n} items, {human_size(size)}")
            else:
                log(f"[WARNING] Could not empty {t.name}")
            continue

        root = t.path()
        if not root or not os.path.isdir(root):
            log(f"[SKIPPED] {t.name}: folder not found")
            continue
        try:
            safety.validate_clean_root(root)
        except safety.SafetyError as exc:
            report.blocked.append(root)
            log(f"[SAFETY] {t.name} REJECTED: {exc}")
            continue
        stats = safety.safe_clean_root(root, dry_run=dry_run, min_age_seconds=min_age_hours * 3600,
                                       pattern=t.pattern)
        report.files += stats.files
        report.bytes += stats.bytes
        report.skipped += stats.skipped
        log(f"{prefix}{t.name}: {stats.files} files, {human_size(stats.bytes)} "
            f"(skipped: {stats.skipped})")
    log(f"{prefix}TOTAL: {report.files} files, {human_size(report.bytes)} "
        f"{'can be cleaned' if dry_run else 'cleaned'}.")
    return report


def default_targets(selected_ids: Optional[Iterable[str]] = None) -> list[CleanTarget]:
    if selected_ids is None:
        return [t for t in TARGETS if t.default]
    ids = set(selected_ids)
    return [t for t in TARGETS if t.id in ids]
