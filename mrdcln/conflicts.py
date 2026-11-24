"""Cakisan optimizasyon programlarini tespit eder.

Ayni anda iki "hizlandirici" calismasi; guc planini, servisleri ve kayit
defterini birbirinin uzerine yazarak sistemi kararsiz hale getirebilir.
Bu yuzden boyle bir program KURULU veya CALISIYOR ise otomatik
hizlandirma acilamaz ve calistirilmaz.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from typing import Iterable, Optional

from . import system


@dataclass(frozen=True)
class KnownOptimizer:
    name: str
    display_patterns: tuple[str, ...]   # Programlar ve Ozellikler'deki ad (regex, buyuk/kucuk harf duyarsiz)
    processes: tuple[str, ...] = ()     # calisan surec adlari (kucuk harf)


KNOWN_OPTIMIZERS: tuple[KnownOptimizer, ...] = (
    KnownOptimizer("CCleaner", (r"\bccleaner\b",), ("ccleaner.exe", "ccleaner64.exe")),
    KnownOptimizer("IObit Advanced SystemCare", (r"advanced\s*systemcare",), ("asc.exe", "ascservice.exe")),
    KnownOptimizer("Wise Care 365", (r"wise\s*care\s*365",), ("wisecare365.exe",)),
    KnownOptimizer("Wise Game Booster", (r"wise\s*game\s*booster",), ("wisegamebooster.exe",)),
    KnownOptimizer("Razer Cortex", (r"razer\s*cortex",), ("razercortex.exe",)),
    KnownOptimizer("Glary Utilities", (r"glary\s*utilities",), ("integrator.exe",)),
    KnownOptimizer("AVG TuneUp", (r"\bavg\s*tune\s*up\b", r"\bavg\s*pc\s*tuneup\b"), ("tuneupui.exe",)),
    KnownOptimizer("Avast Cleanup", (r"avast\s*cleanup",), ("avastcleanup.exe",)),
    KnownOptimizer("Ashampoo WinOptimizer", (r"ashampoo\s*winoptimizer",), ("winoptimizer.exe",)),
    KnownOptimizer("Auslogics BoostSpeed", (r"auslogics\s*boostspeed",), ("boostspeed.exe",)),
    KnownOptimizer("Iolo System Mechanic", (r"system\s*mechanic",), ("systemmechanic.exe",)),
    KnownOptimizer("Advanced System Optimizer", (r"advanced\s*system\s*optimizer",), ("aso.exe",)),
    KnownOptimizer("Norton Utilities", (r"norton\s*utilities",), ("nortonutilities.exe",)),
    KnownOptimizer("Smart Game Booster", (r"smart\s*game\s*booster",), ("smartgamebooster.exe",)),
    KnownOptimizer("Microsoft PC Manager", (r"microsoft\s*pc\s*manager",), ("mspcmanager.exe",)),
    KnownOptimizer("Process Lasso", (r"process\s*lasso",), ("processlasso.exe", "processgovernor.exe")),
    KnownOptimizer("BleachBit", (r"\bbleachbit\b",), ("bleachbit.exe",)),
    KnownOptimizer("O&O ShutUp10", (r"o&o\s*shutup",), ("oosu10.exe",)),
    KnownOptimizer("Optimizer (hellzerg)", (r"^optimizer$",), ("optimizer.exe",)),
)


@dataclass(frozen=True)
class Conflict:
    program: str
    how: str      # "kurulu" | "çalışıyor"
    detail: str

    def __str__(self) -> str:
        return f"{self.program} ({self.how}: {self.detail})"


# --------------------------------------------------------------------------- #
# Sistem bilgisi toplama
# --------------------------------------------------------------------------- #
def installed_programs() -> list[str]:
    """Programlar ve Ozellikler listesi (HKLM, WOW6432Node, HKCU)."""
    if not system.IS_WINDOWS:
        return []
    import winreg

    names: set[str] = set()
    keys = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, path in keys:
        try:
            with winreg.OpenKey(hive, path) as root:  # salt okunur
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as sub:
                            name, _ = winreg.QueryValueEx(sub, "DisplayName")
                            if name:
                                names.add(str(name))
                    except OSError:
                        continue
        except OSError:
            continue
    return sorted(names)


def running_processes() -> list[str]:
    """Calisan surec adlari (kucuk harf)."""
    if not system.IS_WINDOWS:
        return []
    res = system.run(["tasklist", "/fo", "csv", "/nh"], timeout=30)
    if not res.ok:
        return []
    procs = set()
    for row in csv.reader(io.StringIO(res.stdout)):
        if row:
            procs.add(row[0].strip().lower())
    return sorted(procs)


# --------------------------------------------------------------------------- #
# Tespit
# --------------------------------------------------------------------------- #
def detect(installed: Optional[Iterable[str]] = None, running: Optional[Iterable[str]] = None,
           known: Iterable[KnownOptimizer] = KNOWN_OPTIMIZERS) -> list[Conflict]:
    installed = installed_programs() if installed is None else list(installed)
    running = running_processes() if running is None else [p.lower() for p in running]
    running_set = set(running)
    found: list[Conflict] = []
    for opt in known:
        pats = [re.compile(p, re.IGNORECASE) for p in opt.display_patterns]
        for name in installed:
            if any(p.search(name.strip()) for p in pats):
                found.append(Conflict(opt.name, "kurulu", name))
                break
        for proc in opt.processes:
            if proc in running_set:
                found.append(Conflict(opt.name, "çalışıyor", proc))
                break
    return found


def blocking_message(conflicts: list[Conflict]) -> str:
    lines = "\n".join(f"  • {c}" for c in conflicts)
    return ("Sisteminizde başka bir optimizasyon programı bulundu:\n\n"
            f"{lines}\n\n"
            "İki optimizasyon aracı aynı ayarları (güç planı, servisler, kayıt defteri) "
            "birbirinin üzerine yazarak sistemi kararsız hale getirebilir.\n\n"
            "Otomatik PC hızlandırma bu nedenle ENGELLENDİ. Kullanmak için önce "
            "bu programları kapatın veya kaldırın.")
