"""Gercek (sahte degil) ve guvenli gecici dosya temizligi.

Tum silmeler `safety` modulunden gecer. Windows Update onbellegi,
Prefetch, kayit defteri gibi sistem bilesenlerine bilerek dokunulmaz.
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
    env: str               # kok klasorun dayandigi ortam degiskeni
    subpath: str = ""      # env'e eklenecek alt yol
    pattern: Optional[str] = None   # sadece bu desene uyan ust ogeler
    default: bool = True
    needs_admin: bool = False

    def path(self) -> Optional[str]:
        base = os.environ.get(self.env)
        if not base:
            return None
        return os.path.join(base, self.subpath) if self.subpath else base


TARGETS: tuple[CleanTarget, ...] = (
    CleanTarget("user_temp", "Kullanıcı geçici dosyaları", "%TEMP% klasörü", "TEMP"),
    CleanTarget("windows_temp", "Windows geçici dosyaları", "C:\\Windows\\Temp",
                "SystemRoot", "Temp", needs_admin=True),
    CleanTarget("crash_dumps", "Çökme dökümleri", "Uygulama çökme dökümleri", "LOCALAPPDATA", "CrashDumps"),
    CleanTarget("wer_archive", "Hata raporu arşivi", "Windows Hata Bildirimi arşivi",
                "ProgramData", os.path.join("Microsoft", "Windows", "WER", "ReportArchive"), needs_admin=True),
    CleanTarget("wer_queue", "Hata raporu kuyruğu", "Gönderilmemiş hata raporları",
                "ProgramData", os.path.join("Microsoft", "Windows", "WER", "ReportQueue"), needs_admin=True),
    CleanTarget("d3d_cache", "DirectX gölgelendirici önbelleği", "Gerekirse yeniden oluşturulur",
                "LOCALAPPDATA", "D3DSCache"),
    CleanTarget("thumb_cache", "Küçük resim önbelleği", "Explorer küçük resimleri (kullanımdakiler atlanır)",
                "LOCALAPPDATA", os.path.join("Microsoft", "Windows", "Explorer"), pattern="thumbcache_*.db"),
    CleanTarget("recycle_bin", "Geri Dönüşüm Kutusu", "Kutudaki dosyalar kalıcı silinir", "SystemDrive",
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
    blocked: list[str] = None  # guvenlik nedeniyle reddedilen kokler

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
            results.append(ScanResult(t, 0, 0, False, "Klasör yok"))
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
    prefix = "[SİMÜLASYON] " if dry_run else ""
    for t in targets:
        if t.id == "recycle_bin":
            n, size = _recycle_bin_size()
            if n == 0:
                log(f"{prefix}{t.name}: zaten boş")
                continue
            if dry_run or _empty_recycle_bin():
                report.files += n
                report.bytes += size
                log(f"{prefix}{t.name}: {n} öğe, {human_size(size)}")
            else:
                log(f"[UYARI] {t.name} boşaltılamadı")
            continue

        root = t.path()
        if not root or not os.path.isdir(root):
            log(f"[ATLANDI] {t.name}: klasör yok")
            continue
        try:
            safety.validate_clean_root(root)
        except safety.SafetyError as exc:
            report.blocked.append(root)
            log(f"[GÜVENLİK] {t.name} REDDEDİLDİ: {exc}")
            continue
        stats = safety.safe_clean_root(root, dry_run=dry_run, min_age_seconds=min_age_hours * 3600,
                                       pattern=t.pattern)
        report.files += stats.files
        report.bytes += stats.bytes
        report.skipped += stats.skipped
        log(f"{prefix}{t.name}: {stats.files} dosya, {human_size(stats.bytes)} "
            f"(atlanan: {stats.skipped})")
    log(f"{prefix}TOPLAM: {report.files} dosya, {human_size(report.bytes)} "
        f"{'temizlenebilir' if dry_run else 'temizlendi'}.")
    return report


def default_targets(selected_ids: Optional[Iterable[str]] = None) -> list[CleanTarget]:
    if selected_ids is None:
        return [t for t in TARGETS if t.default]
    ids = set(selected_ids)
    return [t for t in TARGETS if t.id in ids]
