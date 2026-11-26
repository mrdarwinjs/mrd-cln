"""Derlenmis (Nuitka onefile) EXE'de kalici yol kullanilir, %TEMP% kopyasi degil."""
import os
import sys

from mrdcln import maintenance, system

TEMP_COPY = r"C:\Users\x\AppData\Local\Temp\onefile_1234_5678\main.exe"
REAL_EXE = r"C:\Programlar\mrd-cln\main.exe"


def _fake_onefile(monkeypatch):
    monkeypatch.setattr(system, "is_compiled", lambda: True)
    monkeypatch.setattr(sys, "executable", TEMP_COPY)
    monkeypatch.setattr(sys, "argv", [REAL_EXE])


def test_self_exe_uses_argv0_when_compiled(monkeypatch):
    _fake_onefile(monkeypatch)
    assert system.self_exe() == os.path.abspath(REAL_EXE)


def test_autorun_task_points_to_real_exe(monkeypatch):
    _fake_onefile(monkeypatch)
    assert maintenance.launch_command() == [os.path.abspath(REAL_EXE), "--auto"]
    tr = maintenance.task_create_cmd()[maintenance.task_create_cmd().index("/TR") + 1]
    assert "onefile_" not in tr and REAL_EXE in tr


def test_script_mode_uses_python_and_main(monkeypatch):
    monkeypatch.setattr(system, "is_compiled", lambda: False)
    cmd = maintenance.launch_command()
    assert cmd[-1] == "--auto" and cmd[-2].endswith("main.py")


def test_relaunch_as_admin_uses_real_exe(monkeypatch):
    if not system.IS_WINDOWS:
        return
    _fake_onefile(monkeypatch)
    calls = []

    class Shell:
        def ShellExecuteW(self, hwnd, verb, exe, params, cwd, show):
            calls.append(exe)
            return 42

    class Windll:
        shell32 = Shell()

    monkeypatch.setattr(system.ctypes, "windll", Windll())
    assert system.relaunch_as_admin() is True
    assert calls == [os.path.abspath(REAL_EXE)]
