"""Windows services: a READ-ONLY list.

Start type, display name, description and type come from HKLM\\SYSTEM\\CurrentControlSet\\Services
(read-only winreg); the running state comes from `sc query` (read-only, through `system.run`).

Nothing here changes a service. To change one, the user opens the Windows Services console.
KNOWN is only a list of well-known services the page has a plain explanation for (information only).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable, Optional

from . import system

SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"

START_BOOT, START_SYSTEM, START_AUTO, START_MANUAL, START_DISABLED = 0, 1, 2, 3, 4

# Well-known services the page explains in one sentence (the sentences live in the page, translated there).
KNOWN: tuple[str, ...] = (
    "DiagTrack", "dmwappushservice", "Fax", "RemoteRegistry", "XblAuthManager", "XblGameSave", "XboxNetApiSvc",
    "MapsBroker", "WMPNetworkSvc", "RetailDemo", "lfsvc", "WerSvc",
)


@dataclass
class Service:
    name: str
    display: str = ""
    description: str = ""
    start: int = START_MANUAL
    delayed: bool = False
    svc_type: int = 0x10
    image_path: str = ""
    state: str = ""               # RUNNING | STOPPED | ... | "" when unknown

    @property
    def start_id(self) -> str:
        """auto | auto_delayed | demand | disabled | boot | system"""
        return {START_BOOT: "boot", START_SYSTEM: "system", START_DISABLED: "disabled",
                START_MANUAL: "demand"}.get(self.start, ("auto_delayed" if self.delayed else "auto"))

    @property
    def third_party(self) -> bool:
        """The program is not inside the Windows folder (so it was added by some other software)."""
        path = os.path.expandvars(self.image_path or "").strip('" ').casefold().replace("/", "\\")
        root = (os.environ.get("SystemRoot") or r"C:\Windows").casefold().rstrip("\\")
        if path.startswith("\\systemroot\\") or path.startswith("system32\\"):
            return False
        return bool(path) and not path.startswith(root + "\\")


def resolve_indirect(text: str) -> str:
    """Resolves '@%SystemRoot%\\system32\\x.dll,-100' style resource strings; other text is returned as is."""
    if not text.startswith("@") or os.name != "nt":
        return text
    try:
        import ctypes
        from ctypes import wintypes
        fn = ctypes.windll.shlwapi.SHLoadIndirectString
        fn.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.UINT, ctypes.c_void_p]
        fn.restype = ctypes.c_long
        buf = ctypes.create_unicode_buffer(512)
        if fn(text, buf, 512, None) == 0 and buf.value:
            return buf.value
    except Exception:
        pass
    return ""


def parse_sc_query(text: str) -> dict[str, str]:
    """`sc query type= service state= all` output -> {service name: RUNNING | STOPPED | ...}."""
    out: dict[str, str] = {}
    name = None
    for line in text.splitlines():
        line = line.strip()
        if line.upper().startswith("SERVICE_NAME:"):
            name = line.split(":", 1)[1].strip()
        elif name and line.upper().startswith("STATE"):
            m = re.search(r"\d+\s+([A-Z_]+)", line)
            if m:
                out[name] = m.group(1)
                name = None
    return out


def _default_reader():
    from .difference import WinRegReader
    return WinRegReader() if os.name == "nt" else None


def list_services(reader=None, runner: Optional[Callable] = None) -> list[Service]:
    """All Win32 services (drivers and per-user service copies left out), sorted by display name. Read-only."""
    reader = reader if reader is not None else _default_reader()
    if reader is None:
        return []
    states: dict[str, str] = {}
    try:
        res = (runner or system.run)(["sc", "query", "type=", "service", "state=", "all"], timeout=60)
        states = parse_sc_query(res.stdout)
    except Exception:
        pass
    out: list[Service] = []
    try:
        names = reader.list_subkeys("HKEY_LOCAL_MACHINE", SERVICES_KEY)
    except (OSError, KeyError, TypeError, ValueError):
        return []
    for name in names:
        def get(value, _n=name):
            try:
                return reader.read_value("HKEY_LOCAL_MACHINE", f"{SERVICES_KEY}\\{_n}", value)
            except (OSError, KeyError, TypeError, ValueError):
                return None
        stype, start = get("Type"), get("Start")
        if not isinstance(stype, int) or not isinstance(start, int) or not stype & 0x30 or stype & 0xC0:
            continue            # a driver, or a per-user service instance
        display, desc = get("DisplayName"), get("Description")
        display, desc = display if isinstance(display, str) else "", desc if isinstance(desc, str) else ""
        image = get("ImagePath")
        out.append(Service(name, resolve_indirect(display) or name, resolve_indirect(desc), start,
                           get("DelayedAutostart") == 1, stype, image if isinstance(image, str) else "",
                           states.get(name, "")))
    out.sort(key=lambda s: s.display.casefold())
    return out
