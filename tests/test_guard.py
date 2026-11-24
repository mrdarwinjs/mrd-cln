"""Test guvenlik aginin kendisini dogrular (engelleme gercekten calisiyor mu?)."""
import os
import shutil
import subprocess

import pytest

from conftest import Blocked
from mrdcln import system


def _expect_block(guard, fn):
    with pytest.raises(Blocked):
        fn()
    assert guard.violations
    guard.violations.clear()   # beklenen ihlal: testi basarisiz saymasin


def test_blocks_deletion_outside_tmp(system_guard):
    sr = os.environ.get("SystemRoot", r"C:\Windows")
    target = os.path.join(sr, "System32", "drivers", "etc", "hosts")
    _expect_block(system_guard, lambda: os.remove(target))
    _expect_block(system_guard, lambda: os.unlink(target))
    _expect_block(system_guard, lambda: shutil.rmtree(os.path.join(sr, "Temp")))
    assert os.path.exists(target)


def test_allows_deletion_inside_tmp(tmp_path):
    f = tmp_path / "x"
    f.write_text("x")
    os.remove(f)
    assert not f.exists()


def test_blocks_real_processes(system_guard):
    with pytest.raises(OSError):
        system._popen(["cmd", "/c", "echo"], stdin=subprocess.DEVNULL)
    system_guard.violations.clear()
    res = system.run(["powercfg", "/setactive", "x"])
    assert res.returncode == -1 and "Engellendi" in res.stdout
    system_guard.violations.clear()


def test_string_commands_rejected():
    with pytest.raises(TypeError):
        system.run("del /f /s C:\\Windows")


@pytest.mark.skipif(os.name != "nt", reason="Windows")
def test_blocks_registry_writes(system_guard):
    import winreg
    _expect_block(system_guard, lambda: winreg.SetValueEx(None, "x", 0, winreg.REG_DWORD, 1))
    _expect_block(system_guard, lambda: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "Software\\x"))


def test_localappdata_redirected(tmp_path_factory):
    base = str(tmp_path_factory.getbasetemp())
    assert os.environ["LOCALAPPDATA"].startswith(base)
