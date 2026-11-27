"""Detects conflicting optimizer programs.

Two "speed-up" tools running side by side can overwrite each other's power
plan, service and registry changes and leave the system unstable.
So if such a program is INSTALLED or RUNNING, automatic speed-up
cannot be turned on and does not run.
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
    display_patterns: tuple[str, ...]   # name in Programs and Features (regex, case-insensitive)
    processes: tuple[str, ...] = ()     # running process names (lowercase)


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
    how: str      # "installed" | "running"
    detail: str

    def __str__(self) -> str:
        return f"{self.program} ({self.how}: {self.detail})"


# --------------------------------------------------------------------------- #
# Collecting system information
# --------------------------------------------------------------------------- #
def installed_programs() -> list[str]:
    """Programs and Features list (HKLM, WOW6432Node, HKCU)."""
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
            with winreg.OpenKey(hive, path) as root:  # read-only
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
    """Running process names (lowercase)."""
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
# Detection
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
                found.append(Conflict(opt.name, "installed", name))
                break
        for proc in opt.processes:
            if proc in running_set:
                found.append(Conflict(opt.name, "running", proc))
                break
    return found


def blocking_message(conflicts: list[Conflict]) -> str:
    lines = "\n".join(f"  • {c}" for c in conflicts)
    return ("Another optimizer program was found on your system:\n\n"
            f"{lines}\n\n"
            "Two optimizers can overwrite each other's settings (power plan, services, registry) "
            "and leave the system unstable.\n\n"
            "Automatic PC speed-up is therefore BLOCKED. To use it, first close "
            "or uninstall these programs.")
