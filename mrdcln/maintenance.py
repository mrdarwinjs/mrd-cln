"""Repair (SFC/DISM), winget updates and the automatic run task.

SFC and DISM are Windows' OWN repair tools; they replace corrupt system
files with the originals and never delete anything.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from typing import Callable, Optional

from . import system

TASK_NAME = r"mrd-cln\AutoOptimize"

SFC_CMD = ["sfc", "/scannow"]
DISM_CHECK_CMD = ["DISM", "/Online", "/Cleanup-Image", "/ScanHealth"]
DISM_RESTORE_CMD = ["DISM", "/Online", "/Cleanup-Image", "/RestoreHealth"]
WINGET_LIST_CMD = ["winget", "upgrade", "--accept-source-agreements", "--disable-interactivity"]


def run_repair(cmd: list[str], log: Callable[[str], None]) -> int:
    if not system.is_admin():
        log("[ERROR] This operation requires administrator rights.")
        return 5
    log("> " + " ".join(cmd))
    # sfc may output UTF-16; strip null characters
    return system.stream(cmd, lambda s: log(s.replace("\x00", "")) if s.strip("\x00 ") else None,
                         timeout=7200)


def winget_available() -> bool:
    from shutil import which
    return which("winget") is not None


# --------------------------------------------------------------------------- #
# winget output: turning the table into rows
# --------------------------------------------------------------------------- #
@dataclass
class Upgrade:
    name: str
    id: str
    current: str
    available: str
    source: str = ""

    @property
    def truncated(self) -> bool:
        """In a narrow console winget truncates the id with '…'; a truncated id can't be upgraded individually."""
        return "…" in self.id or self.id.endswith("...")


@dataclass
class UpdateCheck:
    updates: list
    ok: bool
    message: str = ""


# winget exit codes that mean "no updates"
WINGET_NO_UPDATES = {0x8A150014, 0x8A15002B}   # NO_APPLICATIONS_FOUND, UPDATE_NOT_APPLICABLE
_SEPARATOR = re.compile(r"^-{10,}\s*$")
_PROGRESS = re.compile(r"[█▒░■□]|^\s*[-\\|/]\s*$")


def _last_segment(line: str) -> str:
    """The final state of a line overwritten with \r (winget draws a spinner)."""
    return line.replace("\x00", "").split("\r")[-1].rstrip()


def clean_progress(line: str) -> Optional[str]:
    """Filters out winget progress bar / spinner lines; returns None if the line should not be shown."""
    line = _last_segment(line)
    if not line.strip() or _PROGRESS.search(line):
        return None
    return line


def parse_upgrades(text: str) -> list[Upgrade]:
    """Turns the `winget upgrade` table into rows.

    Language-independent: headers may be Turkish/English; columns are found
    from the positions of the header words (the line right above "-----").
    """
    lines = [_last_segment(ln) for ln in text.splitlines()]
    found: list[Upgrade] = []
    seen: set[str] = set()
    i = 0
    while i < len(lines):
        if i > 0 and _SEPARATOR.match(lines[i]):
            cols = [m.start() for m in re.finditer(r"\S+", lines[i - 1])]
            if len(cols) >= 4:
                j = i + 1
                while j < len(lines) and lines[j].strip():
                    row = lines[j]
                    if len(row) > cols[3]:          # the summary line ("3 upgrades available.") is short
                        cells = [row[a:b].strip() for a, b in zip(cols, cols[1:] + [None])]
                        name, pid, cur, avail = cells[:4]
                        src = cells[4] if len(cells) > 4 else ""
                        if pid and " " not in pid and avail and pid not in seen:
                            found.append(Upgrade(name, pid, cur, avail, src))
                            seen.add(pid)
                    j += 1
                i = j
                continue
        i += 1
    return found


def rc_text(rc: int) -> str:
    return f"0x{rc & 0xFFFFFFFF:08X}" if rc < 0 or rc > 0xFFFF else str(rc)


def check_updates() -> UpdateCheck:
    """Checks for updates (read-only: installs nothing)."""
    if not winget_available():
        return UpdateCheck([], False, "winget not found. Install \"App Installer\" from the Microsoft Store.")
    res = system.run(WINGET_LIST_CMD, timeout=300)
    ups = parse_upgrades(res.stdout)
    has_table = any(_SEPARATOR.match(_last_segment(ln)) for ln in res.stdout.splitlines())
    if ups or has_table or res.ok or (res.returncode & 0xFFFFFFFF) in WINGET_NO_UPDATES:
        return UpdateCheck(ups, True)
    last = next((c for c in map(clean_progress, reversed(res.stdout.splitlines())) if c), "")
    return UpdateCheck([], False, f"winget failed ({rc_text(res.returncode)}). {last}".strip())


def upgrade_cmd(package_id: str) -> list[str]:
    return ["winget", "upgrade", "--id", package_id, "--exact", "--silent", "--accept-source-agreements",
            "--accept-package-agreements", "--disable-interactivity"]


def upgrade_one(package_id: str, log: Callable[[str], None]) -> int:
    """Upgrades a single package; progress bar lines are not logged."""
    if not winget_available():
        log("[ERROR] winget not found.")
        return 1

    def on_line(line: str) -> None:
        c = clean_progress(line)
        if c:
            log("   " + c.strip())
    return system.stream(upgrade_cmd(package_id), on_line, timeout=1800)


# --------------------------------------------------------------------------- #
# Automatic run task (Task Scheduler)
# --------------------------------------------------------------------------- #
def launch_command() -> list[str]:
    """Command that starts the program with '--auto' (compiled or Python)."""
    if system.is_compiled():
        return [system.self_exe(), "--auto"]
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return [exe, main, "--auto"]


def task_create_cmd() -> list[str]:
    tr = " ".join(f'"{p}"' for p in launch_command())
    return ["schtasks", "/Create", "/TN", TASK_NAME, "/TR", tr, "/SC", "ONLOGON", "/DELAY", "0005:00",
            "/RL", "HIGHEST", "/F"]


def task_delete_cmd() -> list[str]:
    return ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"]


def task_exists() -> bool:
    return system.run(["schtasks", "/Query", "/TN", TASK_NAME], timeout=15).ok


def set_autorun(enabled: bool, log: Callable[[str], None]) -> bool:
    if not system.is_admin():
        log("[ERROR] The sign-in task requires administrator rights.")
        return False
    res = system.run(task_create_cmd() if enabled else task_delete_cmd(), timeout=30)
    log(("[OK] " if res.ok else "[ERROR] ") + (res.stdout.strip() or "schtasks"))
    return res.ok
