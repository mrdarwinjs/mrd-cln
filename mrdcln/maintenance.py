"""Onarim (SFC/DISM), winget guncellemeleri ve otomatik calisma gorevi.

SFC ve DISM, Windows'un KENDI onarim araclaridir; bozuk sistem dosyalarini
orijinalleriyle degistirir, hicbir dosyayi silmez.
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
        log("[HATA] Bu işlem yönetici yetkisi gerektirir.")
        return 5
    log("> " + " ".join(cmd))
    # sfc cikti UTF-16 uretebilir; bos karakterleri temizle
    return system.stream(cmd, lambda s: log(s.replace("\x00", "")) if s.strip("\x00 ") else None,
                         timeout=7200)


def winget_available() -> bool:
    from shutil import which
    return which("winget") is not None


# --------------------------------------------------------------------------- #
# winget ciktisi: tabloyu satirlara cevirme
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
        """Dar konsolda winget kimligi '…' ile kisaltir; kisaltilmis kimlikle tek tek guncellenemez."""
        return "…" in self.id or self.id.endswith("...")


@dataclass
class UpdateCheck:
    updates: list
    ok: bool
    message: str = ""


# "Guncelleme yok" anlamina gelen winget cikis kodlari
WINGET_NO_UPDATES = {0x8A150014, 0x8A15002B}   # NO_APPLICATIONS_FOUND, UPDATE_NOT_APPLICABLE
_SEPARATOR = re.compile(r"^-{10,}\s*$")
_PROGRESS = re.compile(r"[█▒░■□]|^\s*[-\\|/]\s*$")


def _last_segment(line: str) -> str:
    """Satirin \r ile ustune yazilmis son hali (winget donen cubuk cizer)."""
    return line.replace("\x00", "").split("\r")[-1].rstrip()


def clean_progress(line: str) -> Optional[str]:
    """winget'in ilerleme cubugu / donen cubuk satirlarini ayiklar; gosterilmeyecekse None."""
    line = _last_segment(line)
    if not line.strip() or _PROGRESS.search(line):
        return None
    return line


def parse_upgrades(text: str) -> list[Upgrade]:
    """`winget upgrade` tablosunu satirlara cevirir.

    Dil bagimsizdir: basliklar Turkce/Ingilizce olabilir; sutunlar baslik
    kelimelerinin konumundan bulunur ("-----" ayiricisinin hemen ustu).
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
                    if len(row) > cols[3]:          # ozet satiri ("3 upgrades available.") kisadir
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
    """Guncellemeleri denetler (salt okunur: hicbir sey kurmaz)."""
    if not winget_available():
        return UpdateCheck([], False, "winget bulunamadı. Microsoft Store'dan «Uygulama Yükleyicisi»ni kurun.")
    res = system.run(WINGET_LIST_CMD, timeout=300)
    ups = parse_upgrades(res.stdout)
    has_table = any(_SEPARATOR.match(_last_segment(ln)) for ln in res.stdout.splitlines())
    if ups or has_table or res.ok or (res.returncode & 0xFFFFFFFF) in WINGET_NO_UPDATES:
        return UpdateCheck(ups, True)
    last = next((c for c in map(clean_progress, reversed(res.stdout.splitlines())) if c), "")
    return UpdateCheck([], False, f"winget hata verdi ({rc_text(res.returncode)}). {last}".strip())


def upgrade_cmd(package_id: str) -> list[str]:
    return ["winget", "upgrade", "--id", package_id, "--exact", "--silent", "--accept-source-agreements",
            "--accept-package-agreements", "--disable-interactivity"]


def upgrade_one(package_id: str, log: Callable[[str], None]) -> int:
    """Tek paketi gunceller; ilerleme cubugu satirlari log'a yazilmaz."""
    if not winget_available():
        log("[HATA] winget bulunamadı.")
        return 1

    def on_line(line: str) -> None:
        c = clean_progress(line)
        if c:
            log("   " + c.strip())
    return system.stream(upgrade_cmd(package_id), on_line, timeout=1800)


# --------------------------------------------------------------------------- #
# Otomatik calisma gorevi (Gorev Zamanlayici)
# --------------------------------------------------------------------------- #
def launch_command() -> list[str]:
    """Programi '--auto' ile baslatacak komut (derlenmis veya Python)."""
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
        log("[HATA] Oturum açılışı görevi için yönetici yetkisi gerekir.")
        return False
    res = system.run(task_create_cmd() if enabled else task_delete_cmd(), timeout=30)
    log(("[OK] " if res.ok else "[HATA] ") + (res.stdout.strip() or "schtasks"))
    return res.ok
