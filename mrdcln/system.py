"""Sistem komutlari icin tek giris noktasi.

Kurallar:
- Komutlar her zaman liste olarak verilir, kabuk (shell) hic kullanilmaz.
- stdin her zaman bos (DEVNULL) baglanir; boylece beklenmedik bir soru
  (Read-Host vb.) islemi kilitlemez ve varsayilan cevap "hayir" olur.
- Testler bu moduldeki `_popen` fonksiyonunu engeller; gercek sistem
  komutu testlerde calistirilamaz.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class CommandResult:
    returncode: int
    stdout: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def _popen(cmd: Sequence[str], **kwargs) -> subprocess.Popen:
    """Gercek surec baslatan tek fonksiyon (testlerde engellenir)."""
    return subprocess.Popen(list(cmd), **kwargs)


def _check_cmd(cmd: Sequence[str]) -> list[str]:
    if isinstance(cmd, (str, bytes)):
        raise TypeError("Komut liste olarak verilmeli (shell kullanilmaz).")
    return [str(c) for c in cmd]


def run(cmd: Sequence[str], timeout: Optional[float] = 120) -> CommandResult:
    """Komutu calistirir ve tum ciktiyi dondurur."""
    cmd = _check_cmd(cmd)
    try:
        proc = _popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return CommandResult(-1, f"Komut baslatilamadi: {exc}")
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        return CommandResult(-2, (out or "") + "\n[ZAMAN ASIMI] Komut durduruldu.")
    return CommandResult(proc.returncode, out or "")


def stream(cmd: Sequence[str], on_line: Callable[[str], None], timeout: Optional[float] = None) -> int:
    """Komutu calistirir, her satiri on_line'a iletir. Cikis kodunu dondurur."""
    cmd = _check_cmd(cmd)
    try:
        proc = _popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        on_line(f"[HATA] Komut baslatilamadi: {exc}")
        return -1
    assert proc.stdout is not None
    for line in proc.stdout:
        on_line(line.rstrip("\r\n"))
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        on_line("[ZAMAN ASIMI] Komut durduruldu.")
        return -2


def is_compiled() -> bool:
    """Nuitka/PyInstaller ile derlenmis EXE icinde mi calisiyoruz?"""
    return "__compiled__" in globals() or bool(getattr(sys, "frozen", False))


def self_exe() -> str:
    """Programin KALICI exe yolu.

    Nuitka --onefile'da sys.executable, %TEMP% altinda acilan ve program
    kapaninca silinen gecici kopyayi gosterir; asil exe sys.argv[0]'dir.
    """
    if is_compiled():
        return os.path.abspath(sys.argv[0])
    return sys.executable


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra_args: Sequence[str] = ()) -> bool:
    """Uygulamayi UAC ile yonetici olarak yeniden baslatir."""
    if not IS_WINDOWS:
        return False
    if is_compiled():
        exe, args = self_exe(), list(sys.argv[1:])
    else:
        exe, args = sys.executable, [os.path.abspath(sys.argv[0])] + list(sys.argv[1:])
    args += list(extra_args)
    params = subprocess.list2cmdline(args)
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return rc > 32


def windows_powershell() -> str:
    """Windows PowerShell 5.1 yolu (Win11Debloat pwsh 7 ile calismaz)."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    path = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return path if os.path.exists(path) else "powershell.exe"


def powershell_cmd(script: str) -> list[str]:
    return [windows_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script]


def windows_build() -> int:
    if not IS_WINDOWS:
        return 0
    try:
        return sys.getwindowsversion().build
    except Exception:
        return 0


def open_target(target: str) -> None:
    """ms-settings:..., klasor veya program acar (kullanici etkilesimi)."""
    if IS_WINDOWS:
        os.startfile(target)  # noqa: S606 - bilinen sabit hedefler
