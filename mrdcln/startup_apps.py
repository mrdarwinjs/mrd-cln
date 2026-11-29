"""Apps that start with Windows: a READ-ONLY list.

Where the list comes from:
  * the Run keys (HKCU, HKLM, HKLM WOW6432Node),
  * the two Startup folders (current user, all users).

On/off is not stored in those places. Windows keeps it in
Explorer\\StartupApproved\\{Run, Run32, StartupFolder} (the flag Task Manager's Startup tab uses):
a binary value per entry, first byte even = enabled (02, 06), odd = disabled (03, 07); no value = enabled.

This module only READS (winreg read access, folder listing, file version info). It changes nothing:
to turn an app on or off the user opens Task Manager. The registry reader is injectable for tests.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional

APPROVED_BASE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"

# (location id, scope, hive, Run key path, StartupApproved subkey)
RUN_SOURCES = (
    ("hkcu_run", "user", "HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run", "Run"),
    ("hklm_run", "machine", "HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "Run"),
    ("hklm_run32", "machine", "HKLM", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run32"),
)
FOLDER_LOCATIONS = (("folder_user", "user", "HKCU"), ("folder_common", "machine", "HKLM"))

REG_SZ, REG_EXPAND_SZ = 1, 2


@dataclass
class StartupItem:
    key: str                    # unique id
    name: str                   # shown name (value name, or shortcut name without extension)
    command: str                # the command line, or the shortcut's target
    location: str               # hkcu_run | hklm_run | hklm_run32 | folder_user | folder_common
    scope: str                  # user | machine
    approved_hive: str          # HKCU | HKLM
    approved_path: str          # key that holds the on/off flag
    approved_name: str          # value name inside that key
    enabled: bool = True
    exe: str = ""               # the program file (for the icon / publisher), if it could be found
    publisher: str = ""


# --------------------------------------------------------------------------- #
# Registry access (read-only)
# --------------------------------------------------------------------------- #
class WinStartupReader:
    """Reads the real registry (read access only)."""

    @staticmethod
    def _hive(name: str):
        import winreg
        return {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[name]

    def values(self, hive: str, path: str) -> list[tuple[str, object, int]]:
        """[(name, data, registry type)] of a key; [] when the key does not exist."""
        import winreg
        out: list[tuple[str, object, int]] = []
        try:
            with winreg.OpenKey(self._hive(hive), path, 0, winreg.KEY_READ) as key:
                i = 0
                while True:
                    try:
                        out.append(winreg.EnumValue(key, i))
                    except OSError:
                        break
                    i += 1
        except OSError:
            return []
        return out


def default_reader():
    return WinStartupReader() if os.name == "nt" else None


def parse_state(data) -> bool:
    """True = enabled. First byte odd = disabled (03, 07); even (02, 06) or no usable data = enabled."""
    if isinstance(data, (bytes, bytearray)) and len(data) >= 1:
        return not (data[0] & 1)
    return True


# --------------------------------------------------------------------------- #
# Helpers: command line -> program file, shortcut -> target, publisher
# --------------------------------------------------------------------------- #
def expand_env(text: str, env: Optional[dict] = None) -> str:
    environ = os.environ if env is None else env
    return re.sub(r"%([^%]+)%", lambda m: environ.get(m.group(1), m.group(0)), text)


def command_exe(command: str, env: Optional[dict] = None) -> str:
    """The program file named by a Run command line ("C:\\x\\a.exe" -s  /  C:\\x\\a.exe -s). '' if none."""
    cmd = expand_env((command or "").strip(), env)
    if not cmd:
        return ""
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 1 else ""
    m = re.match(r"^(.*?\.(?:exe|com|bat|cmd|lnk))(?:\s|$)", cmd, flags=re.IGNORECASE)
    return m.group(1) if m else cmd.split(" ")[0]


def lnk_target(path: str) -> str:
    """The local target of a .lnk shortcut (minimal parser of the Shell Link format). '' when unknown."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(1 << 16)
        if len(data) < 0x4C or data[:4] != b"L\x00\x00\x00":
            return ""
        flags = int.from_bytes(data[0x14:0x18], "little")
        off = 0x4C
        if flags & 1:                                   # has a target ID list: skip it
            off += 2 + int.from_bytes(data[off:off + 2], "little")
        if not flags & 2:                               # no LinkInfo: no plain path stored
            return ""
        info = data[off:]
        if not int.from_bytes(info[8:12], "little") & 1:   # local base path present?
            return ""
        base_off = int.from_bytes(info[16:20], "little")
        suffix_off = int.from_bytes(info[24:28], "little")

        def cstr(at: int) -> str:
            end = info.index(b"\x00", at)
            raw = info[at:end]
            try:
                return raw.decode("mbcs")
            except (LookupError, UnicodeDecodeError):
                return raw.decode("latin-1")
        return cstr(base_off) + (cstr(suffix_off) if suffix_off else "")
    except (OSError, ValueError, IndexError):
        return ""


def publisher_of(path: str) -> str:
    """CompanyName from the file's version resource ('' if none). Read-only."""
    if os.name != "nt" or not path or not os.path.isfile(path):
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        ver = ctypes.windll.version
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        ver.GetFileVersionInfoW.restype = wintypes.BOOL
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wintypes.UINT)]
        ver.VerQueryValueW.restype = wintypes.BOOL
        size = ver.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, buf):
            return ""
        ptr, n = ctypes.c_void_p(), wintypes.UINT()
        langs = []
        if ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(n)) and n.value >= 4:
            raw = ctypes.string_at(ptr, 4)
            langs.append(f"{raw[1]:02x}{raw[0]:02x}{raw[3]:02x}{raw[2]:02x}")
        langs += ["040904b0", "040904e4", "000004b0"]
        for lang in langs:
            if ver.VerQueryValueW(buf, f"\\StringFileInfo\\{lang}\\CompanyName", ctypes.byref(ptr), ctypes.byref(n)) and n.value:
                return ctypes.wstring_at(ptr, n.value).strip("\x00 ").strip()
    except Exception:
        return ""
    return ""


# --------------------------------------------------------------------------- #
# Scan
# --------------------------------------------------------------------------- #
def startup_folders(env: Optional[dict] = None) -> dict[str, str]:
    environ = os.environ if env is None else env
    tail = os.path.join("Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    out = {}
    if environ.get("APPDATA"):
        out["folder_user"] = os.path.join(environ["APPDATA"], tail)
    if environ.get("ProgramData"):
        out["folder_common"] = os.path.join(environ["ProgramData"], tail)
    return out


def scan(reader=None, folders: Optional[dict[str, str]] = None, env: Optional[dict] = None) -> list[StartupItem]:
    """Every startup entry with its on/off state, sorted by name. Never raises, changes nothing."""
    reader = reader if reader is not None else default_reader()
    if reader is None:
        return []
    folders = startup_folders(env) if folders is None else folders
    flags: dict[tuple[str, str], dict] = {}

    def flag_table(hive: str, sub: str) -> dict:
        k = (hive, sub)
        if k not in flags:
            try:
                flags[k] = {n.casefold(): v for n, v, _t in reader.values(hive, f"{APPROVED_BASE}\\{sub}")}
            except (OSError, KeyError, TypeError, ValueError):
                flags[k] = {}
        return flags[k]

    items: list[StartupItem] = []
    for loc, scope, hive, path, sub in RUN_SOURCES:
        try:
            values = reader.values(hive, path)
        except (OSError, KeyError, TypeError, ValueError):
            continue
        table = flag_table(hive, sub)
        for name, data, rtype in values:
            if not name or rtype not in (REG_SZ, REG_EXPAND_SZ) or not isinstance(data, str) or not data.strip():
                continue
            exe = command_exe(data, env)
            items.append(StartupItem(f"{loc}|{name}", name, data.strip(), loc, scope, hive,
                                     f"{APPROVED_BASE}\\{sub}", name, parse_state(table.get(name.casefold())), exe))
    for loc, scope, hive in FOLDER_LOCATIONS:
        folder = folders.get(loc)
        if not folder:
            continue
        table = flag_table(hive, "StartupFolder")
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name.casefold())
        except OSError:
            continue
        for de in entries:
            try:
                if not de.is_file() or de.name.lower() in ("desktop.ini", "thumbs.db"):
                    continue
            except OSError:
                continue
            target = lnk_target(de.path) if de.name.lower().endswith(".lnk") else de.path
            stem = os.path.splitext(de.name)[0]
            items.append(StartupItem(f"{loc}|{de.name}", stem, target or de.path, loc, scope, hive,
                                     f"{APPROVED_BASE}\\StartupFolder", de.name,
                                     parse_state(table.get(de.name.casefold())), target or de.path))
    items.sort(key=lambda i: (i.name.casefold(), i.location))
    return items


def fill_publishers(items: list[StartupItem]) -> None:
    """Looks up the publisher of each item's program file (slow-ish: run it in a worker thread)."""
    cache: dict[str, str] = {}
    for it in items:
        if it.exe and not it.publisher:
            if it.exe not in cache:
                cache[it.exe] = publisher_of(it.exe)
            it.publisher = cache[it.exe]
