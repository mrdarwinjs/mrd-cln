"""Shows what has been added to this PC compared with a clean (stock) Windows 11 install.

Four categories:
  folders   - top-level folders in Program Files, Program Files (x86), ProgramData, %APPDATA%, %LOCALAPPDATA%
  path      - system and user PATH entries that are not stock, plus the executables they add
  shell     - right-click (context menu) entries in HKCR that are not stock
  programs  - installed programs from the Uninstall keys that are not stock Microsoft components

STRICTLY READ-ONLY: only winreg.OpenKey / EnumKey / QueryValueEx and os.scandir are used.
Nothing is written, deleted or started. Missing keys, folders or non-Windows systems
simply give empty lists.

The baseline sets are a best-effort list of what a clean Windows 11 install contains.
Matching is case-insensitive. Every reader is injectable so the logic can be tested
with fake roots and fake registry data.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

FOLDERS = "folders"
PATH = "path"
SHELL = "shell"
PROGRAMS = "programs"

CATEGORIES = (FOLDERS, PATH, SHELL, PROGRAMS)
CATEGORY_TITLES = {
    FOLDERS: "Extra folders",
    PATH: "Extra PATH entries",
    SHELL: "Extra context menu entries",
    PROGRAMS: "Extra programs",
}

EXE_EXTENSIONS = (".exe", ".com", ".bat", ".cmd", ".ps1")

# Any object with list_subkeys(hive, path) and read_value(hive, path, name).
# Raises OSError (or KeyError) when the key or value is missing.
Reader = Any


@dataclass(frozen=True)
class Entry:
    category: str
    name: str
    detail: str
    path: str
    icon: str = ""      # registry DisplayIcon value (programs only), shown left of the name


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _norm(text: str) -> str:
    return text.strip().rstrip("\\/").casefold()


def expand_env(text: str, env: Optional[dict] = None) -> str:
    """Expands %VAR% references (case-insensitive). Unknown variables are left as they are."""
    env = os.environ if env is None else env
    lowered = {k.casefold(): v for k, v in env.items()}

    def repl(m: re.Match) -> str:
        val = lowered.get(m.group(1).casefold())
        return val if val is not None else m.group(0)

    return re.sub(r"%([^%]+)%", repl, text)


def format_size_kb(kb) -> str:
    """Formats an EstimatedSize value (in KB). Returns '' when the value is missing or 0."""
    try:
        kb = int(kb)
    except (TypeError, ValueError):
        return ""
    if kb <= 0:
        return ""
    if kb < 1024:
        return f"{kb} KB"
    if kb < 1024 * 1024:
        return f"{kb / 1024:.1f} MB"
    return f"{kb / (1024 * 1024):.2f} GB"


# --------------------------------------------------------------------------- #
# Registry reader (read-only)
# --------------------------------------------------------------------------- #
class WinRegReader:
    """Reads the real registry with winreg. Read access only."""

    @staticmethod
    def _hive(name: str):
        import winreg

        return {"HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
                "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
                "HKEY_CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT}[name]


    def list_subkeys(self, hive: str, path: str) -> list[str]:
        import winreg

        out: list[str] = []
        with winreg.OpenKey(self._hive(hive), path, 0, winreg.KEY_READ) as key:
            i = 0
            while True:
                try:
                    out.append(winreg.EnumKey(key, i))
                except OSError:
                    break
                i += 1
        return out

    def read_value(self, hive: str, path: str, name: str):
        import winreg

        with winreg.OpenKey(self._hive(hive), path, 0, winreg.KEY_READ) as key:
            return winreg.QueryValueEx(key, name)[0]


def _default_reader():
    if os.name != "nt":
        return None
    return WinRegReader()


# --------------------------------------------------------------------------- #
# Folders
# --------------------------------------------------------------------------- #
FOLDER_LABELS = {
    "ProgramFiles": "Program Files",
    "ProgramFilesX86": "Program Files (x86)",
    "ProgramData": "ProgramData",
    "AppData": "AppData\\Roaming",
    "LocalAppData": "AppData\\Local",
}

FOLDER_ENV = {
    "ProgramFiles": "ProgramFiles",
    "ProgramFilesX86": "ProgramFiles(x86)",
    "ProgramData": "ProgramData",
    "AppData": "APPDATA",
    "LocalAppData": "LOCALAPPDATA",
}

# Top-level folder names that come with a clean Windows 11 install (lower case).
STOCK_FOLDERS: dict[str, frozenset] = {
    "ProgramFiles": frozenset({
        "common files", "internet explorer", "microsoft edge", "microsoft update health tools",
        "modifiablewindowsapps", "windows defender", "windows defender advanced threat protection",
        "windows mail", "windows media player", "windows multimedia platform", "windows nt",
        "windows photo viewer", "windows portable devices", "windows sidebar", "windowsapps",
        "windowspowershell", "microsoft onedrive", "msbuild", "reference assemblies",
    }),
    "ProgramFilesX86": frozenset({
        "common files", "internet explorer", "microsoft edge", "microsoft update health tools",
        "windows defender", "windows mail", "windows media player", "windows multimedia platform",
        "windows nt", "windows photo viewer", "windows portable devices", "windows sidebar",
        "windowspowershell", "msbuild", "reference assemblies", "microsoft onedrive", "onedrive",
    }),
    "ProgramData": frozenset({
        "microsoft", "package cache", "packages", "regid.1991-06.com.microsoft", "regid.1991-12.com.microsoft",
        "ssh", "softwaredistribution", "whesvc", "usoprivate", "usoshared", "windows", "desktop", "documents",
        "start menu", "templates", "application data", "$recycle.bin", "system volume information",
        "windowsholographicdevices",
    }),
    "AppData": frozenset({
        "microsoft", "windows",
    }),
    "LocalAppData": frozenset({
        "microsoft", "packages", "temp", "temporary internet files", "connecteddevicesplatform", "comms",
        "d3dscache", "diagnostics", "crashdumps", "elevateddiagnostics", "history", "publishers",
        "virtualstore", "low", "peerdistrepub", "application data", "local settings", "placeholdertilelogofolder",
    }),
}


def default_folder_roots(env: Optional[dict] = None) -> dict[str, str]:
    env = os.environ if env is None else env
    roots: dict[str, str] = {}
    for key, var in FOLDER_ENV.items():
        val = env.get(var)
        if val:
            roots[key] = val
    return roots


def scan_folders(roots: Optional[dict[str, str]] = None, stock: Optional[dict] = None) -> list[Entry]:
    """Top-level folders under each root that are not in the stock set.

    roots: {baseline key: folder path}. Defaults to the real environment folders.
    Only directory names are read (no recursion, no size calculation).
    """
    if roots is None:
        roots = default_folder_roots()
    stock = STOCK_FOLDERS if stock is None else stock
    out: list[Entry] = []
    seen_paths: set[str] = set()
    for key, root in roots.items():
        if not root:
            continue
        real = os.path.normcase(os.path.abspath(root))
        if real in seen_paths:
            continue  # the same folder reached through two variables
        seen_paths.add(real)
        names = stock.get(key, frozenset())
        try:
            it = os.scandir(root)
        except OSError:
            continue
        with it:
            for de in it:
                try:
                    if not de.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                if _norm(de.name) in names:
                    continue
                label = FOLDER_LABELS.get(key, key)
                out.append(Entry(FOLDERS, de.name, label, de.path))
    out.sort(key=lambda e: (e.detail.casefold(), e.name.casefold()))
    return out


# --------------------------------------------------------------------------- #
# PATH
# --------------------------------------------------------------------------- #
PATH_SOURCES = (
    ("system", "HKEY_LOCAL_MACHINE", r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ("user", "HKEY_CURRENT_USER", r"Environment"),
)

# Entries a clean Windows 11 install puts on PATH (raw form; compared after expansion).
STOCK_PATH_ENTRIES = (
    r"%SystemRoot%\system32",
    r"%SystemRoot%",
    r"%SystemRoot%\System32\Wbem",
    r"%SystemRoot%\System32\WindowsPowerShell\v1.0",
    r"%SystemRoot%\System32\OpenSSH",
    r"%USERPROFILE%\AppData\Local\Microsoft\WindowsApps",
)


def _stock_path_set(env: dict) -> set[str]:
    return {_norm(expand_env(p, env)) for p in STOCK_PATH_ENTRIES}


def list_executables(folder: str, limit: int = 4) -> tuple[int, list[str]]:
    """Counts the executables directly inside folder and returns the first few names."""
    count = 0
    names: list[str] = []
    try:
        it = os.scandir(folder)
    except OSError:
        return 0, []
    with it:
        for de in it:
            try:
                if not de.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            if de.name.lower().endswith(EXE_EXTENSIONS):
                count += 1
                if len(names) < limit:
                    names.append(de.name)
    return count, sorted(names, key=str.casefold)


_SKIP_PREFIX = ("setup", "install", "elevate", "repair", "vc_redist", "vcredist", "dxsetup")
_SKIP_ANYWHERE = ("unins", "update", "crash", "helper", "report")


def _is_app_exe(name: str) -> bool:
    """False for uninstallers, updaters, installers and helpers: they don't represent the app."""
    low = name.lower()
    return not (low.startswith(_SKIP_PREFIX) or any(w in low for w in _SKIP_ANYWHERE))


def folder_exe(folder: str) -> Optional[str]:
    """The executable whose icon represents a folder: the one named like the folder, else the first
    app-looking one (no uninstallers/updaters), looking in the folder and one level below. Read-only."""
    want = re.sub(r"[^a-z0-9]", "", os.path.basename(folder.rstrip("\\/")).casefold())

    def exes(path: str) -> list[str]:
        try:
            with os.scandir(path) as it:
                return sorted((de.path for de in it if de.is_file(follow_symlinks=False)
                               and de.name.lower().endswith(".exe")), key=str.casefold)
        except OSError:
            return []

    def pick(paths: list[str]) -> Optional[str]:
        good = [x for x in paths if _is_app_exe(os.path.basename(x))]
        for x in good:
            stem = re.sub(r"[^a-z0-9]", "", os.path.splitext(os.path.basename(x))[0].casefold())
            if want and (stem == want or stem in want or want in stem):
                return x
        return good[0] if good else None

    found = pick(exes(folder))
    if found:
        return found
    try:
        with os.scandir(folder) as it:
            subs = sorted((de.path for de in it if de.is_dir(follow_symlinks=False)), key=str.casefold)[:12]
    except OSError:
        return None
    for sub in subs:
        found = pick(exes(sub))
        if found:
            return found
    return None


def scan_path(reader: Optional[Reader] = None, env: Optional[dict] = None) -> list[Entry]:
    """Non-stock PATH entries (system and user) and the executables they add."""
    if reader is None:
        reader = _default_reader()
    if reader is None:
        return []
    env = dict(os.environ) if env is None else env
    stock = _stock_path_set(env)
    out: list[Entry] = []
    seen: set[str] = set()
    for scope, hive, subkey in PATH_SOURCES:
        try:
            raw = reader.read_value(hive, subkey, "Path")
        except (OSError, KeyError, TypeError, ValueError):
            continue
        if not isinstance(raw, str):
            continue
        for item in raw.split(";"):
            item = item.strip().strip('"')
            if not item:
                continue
            expanded = expand_env(item, env)
            key = _norm(expanded)
            if key in stock or key in seen:
                continue
            seen.add(key)
            if os.path.isdir(expanded):
                count, names = list_executables(expanded)
                shown = ", ".join(names)
                if count > len(names):
                    shown += ", ..."
                detail = f"{scope} PATH · {count} executable{'s' if count != 1 else ''}"
                if shown:
                    detail += f": {shown}"
            else:
                detail = f"{scope} PATH · folder not found"
            out.append(Entry(PATH, item, detail, expanded))
    return out


# --------------------------------------------------------------------------- #
# Context menu (HKCR)
# --------------------------------------------------------------------------- #
SHELL_LOCATIONS = (
    ("All files", r"*\shell"),
    ("All files (handlers)", r"*\shellex\ContextMenuHandlers"),
    ("Folders", r"Directory\shell"),
    ("Folder background", r"Directory\Background\shell"),
    ("Folders (handlers)", r"Directory\shellex\ContextMenuHandlers"),
    ("Drives", r"Drive\shell"),
)

# Context menu keys that come with a clean Windows 11 install (lower case).
STOCK_SHELL: dict[str, frozenset] = {
    r"*\shell": frozenset({"pintohome", "pintohomefile", "opennew", "openas", "runas", "pintostartscreen",
                           "sendto", "removeproperties", "updateencryptionsettingswork"}),
    r"*\shellex\ContextMenuHandlers": frozenset({
        "modernsharing", "sharing", "epp", "open with", "open with encryptionmenu", "workfolders",
        "offline files", "previous versions", "taskband pin", "start menu pin",
        "{09799afb-ad67-11d1-abcd-00c04fc30936}", "{a470f8cf-a1e8-4f65-8335-227475aa5c46}",
        "{e61bf828-5e63-4287-bef1-60a1a4fde0e3}",
        "{09a47860-11b0-4da5-afa5-26d86198a780}", "{c2fbb630-2971-11d1-a18c-00c04fd75d13}",
        "{c2fbb631-2971-11d1-a18c-00c04fd75d13}", "{e2bf9676-5f8f-435c-97eb-11607a5bedf7}",
        "{7ba4c740-9e81-11cf-99d3-00aa004ae837}", "{f81e9010-6ea4-11ce-a7ff-00aa003ca9f6}",
        "{b41d4d85-65f4-4a57-87ad-e4c3d7c2a9d6}", "{90aa3a4e-1cba-4233-b8bb-535773d48449}",
        "{a2a9545d-a0c2-42b4-9708-a0b2badd77c8}", "{474c98ee-cf3d-41f5-80e3-4aab0ab04301}",
        "{596ab062-b4d2-4215-9f74-e9109b0a8153}",
    }),
    r"Directory\shell": frozenset({"find", "windows.directory.share", "windows.modernshare", "windows.sharewithdevice",
                                   "cmd", "powershell", "updateencryptionsettings"}),
    r"Directory\Background\shell": frozenset({"cmd", "powershell", "windows.showcurrentdirectory"}),
    r"Directory\shellex\ContextMenuHandlers": frozenset({
        "ms-pintohome", "modernsharing", "sharing", "epp", "library location", "offline files", "workfolders",
        "previous versions", "previous versions property page", "{09a47860-11b0-4da5-afa5-26d86198a780}",
        "{7ba4c740-9e81-11cf-99d3-00aa004ae837}", "{c2fbb630-2971-11d1-a18c-00c04fd75d13}",
        "{c2fbb631-2971-11d1-a18c-00c04fd75d13}", "{e2bf9676-5f8f-435c-97eb-11607a5bedf7}",
        "{474c98ee-cf3d-41f5-80e3-4aab0ab04301}", "{596ab062-b4d2-4215-9f74-e9109b0a8153}",
        "{e61bf828-5e63-4287-bef1-60a1a4fde0e3}", "{a470f8cf-a1e8-4f65-8335-227475aa5c46}",
    }),
    r"Drive\shell": frozenset({"manage-bde", "encrypt", "format", "pintohome", "windows.ejectmedia",
                               "change-passphrase", "change-pin", "encrypt-bde", "encrypt-bde-elev",
                               "resume-bde", "resume-bde-elev", "unlock-bde", "cmd", "find", "powershell"}),
}

_GUID_RE = re.compile(r"^\{[0-9a-fA-F-]{36}\}$")


def scan_shell(reader: Optional[Reader] = None, stock: Optional[dict] = None) -> list[Entry]:
    """Non-stock subkeys under the HKCR context menu locations."""
    if reader is None:
        reader = _default_reader()
    if reader is None:
        return []
    stock = STOCK_SHELL if stock is None else stock
    out: list[Entry] = []
    for label, loc in SHELL_LOCATIONS:
        names = stock.get(loc, frozenset())
        try:
            subs = reader.list_subkeys("HKEY_CLASSES_ROOT", loc)
        except (OSError, KeyError, TypeError, ValueError):
            continue
        for sub in subs:
            if _norm(sub) in names:
                continue
            display = ""
            try:
                display = reader.read_value("HKEY_CLASSES_ROOT", f"{loc}\\{sub}", "MUIVerb")
            except (OSError, KeyError, TypeError, ValueError):
                display = ""
            if not isinstance(display, str) or not display or display.startswith("@"):
                display = ""
            if not display:
                try:
                    display = reader.read_value("HKEY_CLASSES_ROOT", f"{loc}\\{sub}", "")
                except (OSError, KeyError, TypeError, ValueError):
                    display = ""
            if _GUID_RE.match(sub) and not display:
                try:
                    display = reader.read_value("HKEY_CLASSES_ROOT", f"CLSID\\{sub}", "")
                except (OSError, KeyError, TypeError, ValueError):
                    display = ""
            if not isinstance(display, str) or display.startswith("@"):
                display = ""
            display = display.replace("&&", "\0").replace("&", "").replace("\0", "&")  # menu accelerators
            out.append(Entry(SHELL, display or sub, f"{label} · {sub}", f"HKCR\\{loc}\\{sub}"))
    out.sort(key=lambda e: (e.detail.casefold(), e.name.casefold()))
    return out


# --------------------------------------------------------------------------- #
# Installed programs
# --------------------------------------------------------------------------- #
UNINSTALL_KEYS = (
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKEY_CURRENT_USER", r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
)

# Name prefixes (casefold) of stock Microsoft components that are not counted as extra.
STOCK_PROGRAM_PREFIXES = (
    "microsoft edge",                    # Edge, Edge Dev/Beta, Edge WebView2 Runtime
    "microsoft update health tools",
    "microsoft onedrive",
    "microsoft teams",
    "windows driver package",
)


# Exact (casefold) names of stock Windows apps that some installs list in the Uninstall keys.
STOCK_PROGRAM_NAMES = frozenset({"photos", "microsoft photos"})


def _is_stock_program(name: str) -> bool:
    low = name.casefold()
    return low in STOCK_PROGRAM_NAMES or any(low.startswith(p) for p in STOCK_PROGRAM_PREFIXES)


def scan_programs(reader: Optional[Reader] = None) -> list[Entry]:
    """Installed programs from the Uninstall keys, without stock Microsoft components."""
    if reader is None:
        reader = _default_reader()
    if reader is None:
        return []
    out: list[Entry] = []
    seen: set[str] = set()
    for hive, path in UNINSTALL_KEYS:
        try:
            subs = reader.list_subkeys(hive, path)
        except (OSError, KeyError, TypeError, ValueError):
            continue
        for sub in subs:
            key = f"{path}\\{sub}"

            def get(name, _key=key, _hive=hive):
                try:
                    return reader.read_value(_hive, _key, name)
                except (OSError, KeyError, TypeError, ValueError):
                    return None

            if get("SystemComponent") == 1:
                continue
            name = get("DisplayName")
            if not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            if _is_stock_program(name) or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            publisher = get("Publisher")
            publisher = publisher.strip() if isinstance(publisher, str) else ""
            size = format_size_kb(get("EstimatedSize"))
            parts = [p for p in (publisher, size) if p]
            icon = get("DisplayIcon")
            out.append(Entry(PROGRAMS, name, " · ".join(parts) if parts else "no publisher info",
                             f"{hive}\\{key}", icon.strip() if isinstance(icon, str) else ""))
    out.sort(key=lambda e: e.name.casefold())
    return out


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def scan(reader: Optional[Reader] = None, folder_roots: Optional[dict[str, str]] = None,
         env: Optional[dict] = None) -> dict[str, list[Entry]]:
    """Runs all four categories. Never raises: a failing category gives an empty list."""
    jobs: dict[str, Callable[[], list[Entry]]] = {
        FOLDERS: lambda: scan_folders(folder_roots),
        PATH: lambda: scan_path(reader, env),
        SHELL: lambda: scan_shell(reader),
        PROGRAMS: lambda: scan_programs(reader),
    }
    result: dict[str, list[Entry]] = {}
    for cat in CATEGORIES:
        try:
            result[cat] = jobs[cat]()
        except Exception:  # read-only scan: one broken category must not break the page
            result[cat] = []
    return result
