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
    size: Optional[int] = None      # installer download size in bytes, once looked up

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


@dataclass
class Progress:
    """One winget progress line: download bytes (done/total) and/or a percentage."""
    done: Optional[int] = None      # bytes downloaded so far
    total: Optional[int] = None     # installer size in bytes
    percent: Optional[float] = None  # 0..100

    @property
    def fraction(self) -> Optional[float]:
        if self.total:
            return max(0.0, min(1.0, (self.done or 0) / self.total))
        if self.percent is not None:
            return max(0.0, min(1.0, self.percent / 100))
        return None


_UNITS = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3, "TB": 1024 ** 4}
_NUM_UNIT = r"(\d+(?:[.,]\d+)?)\s*(TB|GB|MB|KB|B)\b"
_SIZE_PAIR = re.compile(_NUM_UNIT + r"\s*/\s*" + _NUM_UNIT, re.IGNORECASE)
_PERCENT = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*%")


def _bytes(num: str, unit: str) -> int:
    return round(float(num.replace(",", ".")) * _UNITS[unit.upper()])


def parse_progress(line: str) -> Optional[Progress]:
    """Reads a winget progress line ("████▒▒  12.0 MB / 45.3 MB" or "████▒▒  40%"); None if it isn't one."""
    line = _last_segment(line)
    if not _PROGRESS.search(line):      # winget always draws a bar: plain text with sizes/% is not progress
        return None
    m = _SIZE_PAIR.search(line)
    if m:
        return Progress(done=_bytes(m.group(1), m.group(2)), total=_bytes(m.group(3), m.group(4)))
    m = _PERCENT.search(line)
    if m:
        return Progress(percent=float(m.group(1).replace(",", ".")))
    return None


def fmt_size(n: Optional[float]) -> str:
    """Bytes as a short human-readable size: 512 B, 12.3 KB, 45.6 MB, 1.20 GB, 2.00 TB."""
    if n is None:
        return "?"
    for unit, decimals in (("B", 0), ("KB", 1), ("MB", 1), ("GB", 2)):
        if round(abs(n), decimals) < 1024:   # 1023.96 KB must become 1.0 MB, not "1024.0 KB"
            return f"{n:.{decimals}f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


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


_INSTALLER_URL = re.compile(r"^\s*Installer Url:\s*(https://\S+)\s*$", re.IGNORECASE | re.MULTILINE)


def installer_urls(show_output: str) -> list[str]:
    """The https installer URLs in `winget show` output (x64 ones first)."""
    urls = _INSTALLER_URL.findall(show_output)
    return sorted(urls, key=lambda u: 0 if re.search(r"x64|amd64|win64", u, re.IGNORECASE) else 1)


def _head_size(url: str, timeout: float = 10) -> Optional[int]:
    """Content-Length of the URL via a HEAD request (nothing is downloaded)."""
    import urllib.request
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "winget-size-check"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            n = int(r.headers.get("Content-Length", ""))
            return n if n > 0 else None
    except Exception:
        return None


def installer_size(package_id: str, version: str = "") -> Optional[int]:
    """Download size of a package's installer in bytes, or None if it can't be found.

    Read-only: `winget show` for the installer URL, then a HEAD request for its size."""
    if not winget_available():
        return None
    cmd = ["winget", "show", "--id", package_id, "--exact", "--accept-source-agreements", "--disable-interactivity"]
    if version:
        cmd += ["--version", version]
    res = system.run(cmd, timeout=60)
    for url in installer_urls(res.stdout)[:1]:
        return _head_size(url)
    return None


def upgrade_cmd(package_id: str) -> list[str]:
    return ["winget", "upgrade", "--id", package_id, "--exact", "--silent", "--accept-source-agreements",
            "--accept-package-agreements", "--disable-interactivity"]


def winget_temp_dir(package_id: str, version: str) -> str:
    """Where winget puts the installer while it downloads it: %TEMP%/WinGet/<id>.<version>."""
    return os.path.join(os.environ.get("TEMP") or os.environ.get("TMP") or "", "WinGet", f"{package_id}.{version}")


def dir_bytes(path: str) -> int:
    """Total size of the files under path (0 if it doesn't exist yet). Read-only."""
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    except OSError:
        pass
    return total


def upgrade_one(package_id: str, log: Callable[[str], None],
                progress: Optional[Callable[[Progress], None]] = None,
                size: Optional[int] = None, version: str = "", poll: float = 0.4) -> int:
    """Upgrades a single package.

    winget prints NO progress bar when its output is a pipe, so progress is read from the installer
    file growing in winget's temp folder (needs `size` and `version`). Progress bar lines winget
    does print are parsed too. Everything goes to `progress`; only text lines go to `log`."""
    import threading
    if not winget_available():
        log("[ERROR] winget not found.")
        return 1
    seen = {"total": None}

    def report(p: Progress) -> None:
        if p.total and seen["total"] != p.total:
            seen["total"] = p.total
            log(f"   Download size: {fmt_size(p.total)}")
        if progress:
            progress(p)

    def on_line(line: str) -> None:
        p = parse_progress(line)
        if p is not None:
            report(p)
            return
        c = clean_progress(line)
        if c:
            log("   " + c.strip())

    stop = threading.Event()

    def watch() -> None:
        folder, last = winget_temp_dir(package_id, version), -1
        while not stop.wait(poll):
            n = dir_bytes(folder)
            if n != last and n > 0:
                last = n
                report(Progress(done=min(n, size), total=size))

    if size and version:
        threading.Thread(target=watch, daemon=True).start()
    try:
        return system.stream(upgrade_cmd(package_id), on_line, timeout=1800)
    finally:
        stop.set()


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
