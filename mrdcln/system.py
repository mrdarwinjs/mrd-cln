"""Single entry point for system commands.

Rules:
- Commands are always given as a list; a shell is never used.
- stdin is always connected to nothing (DEVNULL), so an unexpected prompt
  (Read-Host etc.) can't hang the process and the default answer is "no".
- Tests block `_popen` in this module; no real system command can run
  during tests.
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
    """The only function that starts a real process (blocked in tests)."""
    return subprocess.Popen(list(cmd), **kwargs)


def _check_cmd(cmd: Sequence[str]) -> list[str]:
    if isinstance(cmd, (str, bytes)):
        raise TypeError("Command must be given as a list (no shell).")
    return [str(c) for c in cmd]


def run(cmd: Sequence[str], timeout: Optional[float] = 120) -> CommandResult:
    """Runs the command and returns all of its output."""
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
        return CommandResult(-1, f"Could not start command: {exc}")
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        return CommandResult(-2, (out or "") + "\n[TIMEOUT] Command stopped.")
    return CommandResult(proc.returncode, out or "")


def stream(cmd: Sequence[str], on_line: Callable[[str], None], timeout: Optional[float] = None) -> int:
    """Runs the command, passing each line to on_line. Returns the exit code."""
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
        on_line(f"[ERROR] Could not start command: {exc}")
        return -1
    assert proc.stdout is not None
    for line in proc.stdout:
        on_line(line.rstrip("\r\n"))
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        on_line("[TIMEOUT] Command stopped.")
        return -2


def is_compiled() -> bool:
    """Are we running inside an EXE built with Nuitka/PyInstaller?"""
    return "__compiled__" in globals() or bool(getattr(sys, "frozen", False))


def self_exe() -> str:
    """The program's PERMANENT exe path.

    With Nuitka --onefile, sys.executable points to the temporary copy
    unpacked under %TEMP% and deleted on exit; the real exe is sys.argv[0].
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
    """Restarts the app as administrator via UAC."""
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
    """Path to Windows PowerShell 5.1 (Win11Debloat does not work with pwsh 7)."""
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
    """Opens ms-settings:..., a folder or a program (user interaction)."""
    if IS_WINDOWS:
        os.startfile(target)  # noqa: S606 - known fixed targets
