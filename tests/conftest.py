"""Test guvenlik agi.

1. Testler basladiginda sistemin SALT OKUNUR bir anlik goruntusu alinir
   (kritik System32 dosyalari + SHA-256, Win11Debloat'un degistirebilecegi
   tum kayit defteri degerleri, Run anahtarlari, guc plani, gorev).
   Gercek %TEMP% icine eski tarihli "kanarya" dosyasi birakilir.
2. Her testte:
   - Gercek surec baslatma (mrdcln.system._popen, os.startfile) ENGELLENIR,
   - pytest gecici klasoru DISINDA dosya silme ENGELLENIR,
   - Kayit defterine yazma ENGELLENIR,
   - %LOCALAPPDATA% gecici klasore yonlendirilir.
   Engellenen her girisim kaydedilir ve testi basarisiz yapar.
3. En son `final` isaretli test anlik goruntuyu yeniden alir ve
   karsilastirir: sistemde TEK BIR sey degismis olmamali.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

IS_WINDOWS = os.name == "nt"
SYSTEM_ROOT = os.environ.get("SystemRoot", r"C:\Windows")
CANARY_NAME = "mrdcln_test_canary_DO_NOT_DELETE.tmp"

CRITICAL_FILES = [
    r"System32\ntdll.dll", r"System32\kernel32.dll", r"System32\KernelBase.dll", r"System32\user32.dll",
    r"System32\ntoskrnl.exe", r"System32\hal.dll", r"System32\cmd.exe", r"System32\drivers\etc\hosts",
    r"System32\winload.exe", r"System32\config\SYSTEM", r"System32\config\SOFTWARE", r"explorer.exe",
    r"System32\WindowsPowerShell\v1.0\powershell.exe",
]
HASHED = {r"System32\ntdll.dll", r"System32\kernel32.dll", r"System32\drivers\etc\hosts", r"System32\cmd.exe"}
COUNTED_DIRS = [r"System32\drivers", r"System32\WindowsPowerShell\v1.0", r"Fonts"]


# --------------------------------------------------------------------------- #
# Anlik goruntu (salt okunur)
# --------------------------------------------------------------------------- #
def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _registry_snapshot() -> dict:
    from mrdcln import regcheck

    snap = {}
    regdir = ROOT / "vendor" / "Win11Debloat" / "Regfiles"
    for reg in sorted(regdir.rglob("*.reg")):
        for v in regcheck.parse_reg(regcheck.read_reg_file(reg)):
            if not v.name or v.hive == "HKEY_USERS":
                continue
            key = f"{v.hive}\\{v.path}\\{v.name}"
            if key in snap:
                continue
            try:
                snap[key] = repr(regcheck._read_value(v.hive, v.path, v.name))
            except (OSError, KeyError):
                snap[key] = "<yok>"
    import winreg
    for hive, hname, path in ((winreg.HKEY_CURRENT_USER, "HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run"),
                              (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run")):
        try:
            with winreg.OpenKey(hive, path) as k:
                for i in range(winreg.QueryInfoKey(k)[1]):
                    n, val, _ = winreg.EnumValue(k, i)
                    snap[f"{hname}\\{path}\\{n}"] = repr(val)
        except OSError:
            pass
    return snap


def _readonly_cmd(cmd: list[str]) -> str:
    # conftest'in kendi SALT OKUNUR sorgulari (uygulama kodu degil)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return f"{r.returncode}:{r.stdout.strip()}"
    except Exception as exc:
        return f"err:{exc}"


def take_snapshot() -> dict:
    snap: dict = {"files": {}, "dirs": {}, "registry": {}, "power": None, "task": None}
    if not IS_WINDOWS:
        return snap
    for rel in CRITICAL_FILES:
        p = os.path.join(SYSTEM_ROOT, rel)
        try:
            st = os.stat(p)
            entry = {"size": st.st_size, "mtime": st.st_mtime_ns}
            if rel in HASHED:
                entry["sha256"] = _sha(p)
            snap["files"][rel] = entry
        except OSError as exc:
            snap["files"][rel] = f"erişilemez:{exc.__class__.__name__}"
    for rel in COUNTED_DIRS:
        try:
            snap["dirs"][rel] = len(os.listdir(os.path.join(SYSTEM_ROOT, rel)))
        except OSError:
            snap["dirs"][rel] = None
    snap["registry"] = _registry_snapshot()
    snap["power"] = _readonly_cmd(["powercfg", "/getactivescheme"])
    snap["task"] = _readonly_cmd(["schtasks", "/Query", "/TN", r"mrd-cln\AutoOptimize"]).split(":")[0]
    return snap


def _canary_dirs() -> list[str]:
    dirs = []
    for d in (os.environ.get("TEMP"), os.path.join(SYSTEM_ROOT, "Temp")):
        if d and os.path.isdir(d):
            dirs.append(d)
    return dirs


def pytest_configure(config):
    config.addinivalue_line("markers", "final: sistem butunluk testi - en son calisir")
    config.addinivalue_line("markers", "gui: arayuz testi")
    config._mrd_snapshot = take_snapshot()
    config._mrd_snapshot_time = time.time()
    canaries = []
    old = time.time() - 90 * 24 * 3600  # 90 gun once: gercek bir temizlik bunu SILERDI
    for d in _canary_dirs():
        p = os.path.join(d, CANARY_NAME)
        try:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("mrd-cln test kanaryasi\n")
            os.utime(p, (old, old))
            canaries.append(p)
        except OSError:
            pass
    config._mrd_canaries = canaries


def pytest_unconfigure(config):
    for p in getattr(config, "_mrd_canaries", []):
        try:
            os.remove(p)  # test guard'i bu noktada aktif degil
        except OSError:
            pass


def pytest_collection_modifyitems(session, config, items):
    """`final` isaretli testleri her zaman EN SONA tasi."""
    items.sort(key=lambda it: 1 if it.get_closest_marker("final") else 0)


# --------------------------------------------------------------------------- #
# Her test icin koruma
# --------------------------------------------------------------------------- #
class Blocked(OSError):
    """Testte engellenen gercek sistem islemi."""


class Guard:
    def __init__(self, base: Path):
        self.base = os.path.normcase(os.path.abspath(str(base)))
        self.violations: list[str] = []
        self.commands: list[list[str]] = []
        self.fake_runner = None   # fake_commands fixture'i doldurur

    def allowed_path(self, p) -> bool:
        p = os.path.normcase(os.path.abspath(os.fspath(p)))
        return p == self.base or p.startswith(self.base.rstrip("\\/") + os.sep)

    def block(self, what: str):
        self.violations.append(what)
        raise Blocked(f"[TEST GÜVENLİĞİ] Engellendi: {what}")


@pytest.fixture(autouse=True)
def system_guard(monkeypatch, tmp_path_factory, tmp_path):
    from mrdcln import cleaner, system

    guard = Guard(tmp_path_factory.getbasetemp())

    def fake_popen(cmd, **kw):
        guard.commands.append(list(cmd))
        if guard.fake_runner is not None:
            return guard.fake_runner(list(cmd), **kw)
        guard.block("süreç: " + " ".join(map(str, cmd)))

    monkeypatch.setattr(system, "_popen", fake_popen)
    monkeypatch.setattr(os, "startfile", lambda *a, **k: guard.block(f"os.startfile{a}"), raising=False)
    monkeypatch.setattr(cleaner, "_empty_recycle_bin", lambda: guard.block("Geri Dönüşüm Kutusu boşaltma"))

    real_remove, real_unlink, real_rmdir, real_rmtree = os.remove, os.unlink, os.rmdir, shutil.rmtree

    def wrap(fn, name):
        def inner(path, *a, **k):
            # dir_fd'li cagrilar shutil.rmtree'nin ic adimlaridir; dis rmtree cagrisi zaten denetlendi.
            if k.get("dir_fd") is None and not guard.allowed_path(path):
                guard.block(f"{name}({path})")
            return fn(path, *a, **k)
        return inner

    monkeypatch.setattr(os, "remove", wrap(real_remove, "os.remove"))
    monkeypatch.setattr(os, "unlink", wrap(real_unlink, "os.unlink"))
    monkeypatch.setattr(os, "rmdir", wrap(real_rmdir, "os.rmdir"))
    monkeypatch.setattr(shutil, "rmtree", wrap(real_rmtree, "shutil.rmtree"))

    if IS_WINDOWS:
        import winreg
        for fn in ("SetValue", "SetValueEx", "CreateKey", "CreateKeyEx", "DeleteKey", "DeleteKeyEx", "DeleteValue"):
            if hasattr(winreg, fn):
                monkeypatch.setattr(winreg, fn, lambda *a, _n=fn, **k: guard.block(f"winreg.{_n}{a[1:2]}"))

    local = tmp_path / "LocalAppData"
    local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))

    yield guard

    assert not guard.violations, "Test gerçek sisteme dokunmaya çalıştı: " + "; ".join(guard.violations)


class FakeProc:
    def __init__(self, out: str = "", rc: int = 0):
        self._out, self.returncode = out, rc
        import io
        self.stdout = io.StringIO(out)

    def communicate(self, timeout=None):
        return self._out, None

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        pass


@pytest.fixture
def fake_commands(system_guard):
    """Sahte komut calistirici: {ilk_kelime: (cikti, kod)} eslemesi."""
    table: dict = {}

    def runner(cmd, **kw):
        key = os.path.basename(str(cmd[0])).lower()
        for k, (out, rc) in table.items():
            if key.startswith(k.lower()):
                return FakeProc(out, rc)
        return FakeProc("", 0)

    system_guard.fake_runner = runner
    return table
