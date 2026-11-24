"""Onarim (SFC/DISM), winget guncellemeleri ve otomatik calisma gorevi.

SFC ve DISM, Windows'un KENDI onarim araclaridir; bozuk sistem dosyalarini
orijinalleriyle degistirir, hicbir dosyayi silmez.
"""
from __future__ import annotations

import os
import sys
from typing import Callable

from . import system

TASK_NAME = r"mrd-cln\AutoOptimize"

SFC_CMD = ["sfc", "/scannow"]
DISM_CHECK_CMD = ["DISM", "/Online", "/Cleanup-Image", "/ScanHealth"]
DISM_RESTORE_CMD = ["DISM", "/Online", "/Cleanup-Image", "/RestoreHealth"]
WINGET_LIST_CMD = ["winget", "upgrade", "--accept-source-agreements", "--disable-interactivity"]
WINGET_UPGRADE_ALL_CMD = ["winget", "upgrade", "--all", "--silent", "--accept-source-agreements",
                          "--accept-package-agreements", "--disable-interactivity"]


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


def list_updates(log: Callable[[str], None]) -> int:
    if not winget_available():
        log("[HATA] winget bulunamadı (Microsoft Store'dan 'Uygulama Yükleyicisi' kurun).")
        return 1
    return system.stream(WINGET_LIST_CMD, log, timeout=300)


def upgrade_all(log: Callable[[str], None]) -> int:
    if not winget_available():
        log("[HATA] winget bulunamadı.")
        return 1
    return system.stream(WINGET_UPGRADE_ALL_CMD, log, timeout=3600)


# --------------------------------------------------------------------------- #
# Otomatik calisma gorevi (Gorev Zamanlayici)
# --------------------------------------------------------------------------- #
def launch_command() -> list[str]:
    """Programi '--auto' ile baslatacak komut (derlenmis veya Python)."""
    if "__compiled__" in globals() or getattr(sys, "frozen", False):
        return [sys.executable, "--auto"]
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
