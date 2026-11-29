"""PC speed-up: system analysis, suggestions and automatic speed-up.

- `collect_snapshot()` inspects the system READ-ONLY.
- `suggest(snapshot)` is a pure function (testable) that returns a list of suggestions.
- `apply_suggestion()` applies a single suggestion.
- `auto_optimize()` applies only `auto_safe` suggestions and NEVER runs if a
  conflicting optimizer program is present.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import cleaner, conflicts, debloat, paths, regcheck, safety, system
from .settings import Settings

POWER_SAVER = "a1841308-3541-4fab-bc81-f71556f20b4a"
BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
HIGH_PERFORMANCE = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"
POWER_NAMES = {POWER_SAVER: "Power saver", BALANCED: "Balanced", HIGH_PERFORMANCE: "High performance",
               ULTIMATE: "Ultimate performance"}

GB = 1024 ** 3
MB = 1024 ** 2


@dataclass
class Snapshot:
    ram_total: int = 0
    ram_used_pct: float = 0.0
    disk_total: int = 0
    disk_free: int = 0
    junk_bytes: int = 0
    startup_count: int = 0
    uptime_hours: float = 0.0
    power_scheme: Optional[str] = None
    has_battery: bool = True
    # Win11Debloat feature id -> applied? (True/False/None)
    tweaks: dict[str, Optional[bool]] = field(default_factory=dict)

    @property
    def disk_free_pct(self) -> float:
        return 100.0 * self.disk_free / self.disk_total if self.disk_total else 100.0


@dataclass
class Suggestion:
    id: str
    title: str
    detail: str
    impact: str                  # High | Medium | Low
    action: Optional[str]        # None = info only
    auto_safe: bool = False      # may be applied by automatic speed-up
    features: tuple[str, ...] = ()   # for the debloat action


# --------------------------------------------------------------------------- #
# Analysis (read-only)
# --------------------------------------------------------------------------- #
def _memory() -> tuple[int, float]:
    if not system.IS_WINDOWS:
        return 0, 0.0

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return int(m.ullTotalPhys), float(m.dwMemoryLoad)
    return 0, 0.0


def _uptime_hours() -> float:
    if not system.IS_WINDOWS:
        return 0.0
    ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return ctypes.windll.kernel32.GetTickCount64() / 3_600_000


def _has_battery() -> bool:
    if not system.IS_WINDOWS:
        return True

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    s = SYSTEM_POWER_STATUS()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
        return (s.BatteryFlag & 0xFF) != 128  # 128 = no battery
    return True


def _startup_count() -> int:
    if not system.IS_WINDOWS:
        return 0
    import winreg

    count = 0
    for hive, path in ((winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
                       (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"),
                       (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run")):
        try:
            with winreg.OpenKey(hive, path) as k:
                count += winreg.QueryInfoKey(k)[1]
        except OSError:
            pass
    for base in (os.environ.get("APPDATA"), os.environ.get("ProgramData")):
        if base:
            folder = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            try:
                count += sum(1 for p in folder.iterdir() if p.suffix.lower() != ".ini")
            except OSError:
                pass
    return count


def active_power_scheme() -> Optional[str]:
    res = system.run(["powercfg", "/getactivescheme"], timeout=15)
    m = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", res.stdout or "")
    return m.group(1).lower() if res.ok and m else None


TWEAKS_TO_CHECK = ("DisableTelemetry", "DisableStartupDelay", "DisableDVR", "DisableBing",
                   "DisableSuggestions", "DisableWidgets", "DisableTransparency", "DisableAnimations",
                   "DisableDeliveryOptimization", "DisableCopilot")


def tweak_states(bridge: Optional[debloat.Win11Debloat] = None) -> dict[str, Optional[bool]]:
    if not system.IS_WINDOWS:
        return {}
    import json

    feats = json.loads((paths.VENDOR_DIR / "Config" / "Features.json").read_text(encoding="utf-8-sig"))["Features"]
    regkey = {f["FeatureId"]: f.get("RegistryKey") for f in feats}
    out = {}
    for fid in TWEAKS_TO_CHECK:
        rk = regkey.get(fid)
        out[fid] = regcheck.is_applied(paths.VENDOR_DIR / "Regfiles" / rk) if rk else None
    return out


def collect_snapshot(settings: Optional[Settings] = None) -> Snapshot:
    snap = Snapshot()
    snap.ram_total, snap.ram_used_pct = _memory()
    try:
        du = shutil.disk_usage(safety.system_drive())
        snap.disk_total, snap.disk_free = du.total, du.free
    except OSError:
        pass
    ids = settings["clean_targets"] if settings else None
    snap.junk_bytes = sum(r.bytes for r in cleaner.scan(cleaner.default_targets(ids)) if r.available)
    snap.startup_count = _startup_count()
    snap.uptime_hours = _uptime_hours()
    snap.power_scheme = active_power_scheme()
    snap.has_battery = _has_battery()
    snap.tweaks = tweak_states()
    return snap


# --------------------------------------------------------------------------- #
# Suggestions (pure function)
# --------------------------------------------------------------------------- #
def suggest(s: Snapshot) -> list[Suggestion]:
    out: list[Suggestion] = []

    if s.junk_bytes >= 200 * MB:
        out.append(Suggestion("clean_junk", "Clean up junk files",
                              f"Found {cleaner.human_size(s.junk_bytes)} of temporary files.",
                              "High" if s.junk_bytes >= 2 * GB else "Medium", "clean", auto_safe=True))

    if s.disk_total and s.disk_free_pct < 15:
        out.append(Suggestion("low_disk", "System drive is almost full",
                              f"{s.disk_free_pct:.0f}% free. Windows slows down below 15%. "
                              "Review large files with Storage Sense.",
                              "High", "open_storage"))

    if s.power_scheme == POWER_SAVER:
        out.append(Suggestion("power_balanced", "Power saver mode is on",
                              "CPU speed is being throttled. Switching to the 'Balanced' plan improves performance.",
                              "High", "power_balanced", auto_safe=True))
    elif s.power_scheme == BALANCED and not s.has_battery:
        out.append(Suggestion("power_high", "High performance power plan",
                              "On desktop PCs, 'High performance' reduces latency "
                              "(uses a bit more power). You can switch back at any time.",
                              "Medium", "power_high"))

    if s.startup_count > 8:
        out.append(Suggestion("startup", "Too many startup apps",
                              f"{s.startup_count} apps start with Windows. Turn off the ones you don't need.",
                              "High" if s.startup_count > 15 else "Medium", "open_startup"))

    if s.uptime_hours > 72:
        out.append(Suggestion("restart", "Restart your PC",
                              f"The system has been up for {s.uptime_hours / 24:.0f} days. Restarting frees memory "
                              "and finishes pending updates.", "Medium", None))

    if s.ram_used_pct >= 85:
        out.append(Suggestion("ram", "High memory usage",
                              f"RAM is {s.ram_used_pct:.0f}% full. Close apps you aren't using.",
                              "Medium", "open_taskmgr"))

    perf = [f for f in debloat.PERFORMANCE_PRESET if s.tweaks.get(f) is False]
    if perf:
        out.append(Suggestion("debloat_perf", "Reduce background load (Win11Debloat)",
                              "Turns off background services such as telemetry, Bing search, suggestions, "
                              f"widgets and game recording. Settings not yet applied: {len(perf)}. Reversible.",
                              "Medium", "debloat", auto_safe=True, features=tuple(perf)))

    visual = [f for f in ("DisableTransparency", "DisableAnimations") if s.tweaks.get(f) is False]
    if visual and s.ram_total and s.ram_total <= 8 * GB:
        out.append(Suggestion("debloat_visual", "Reduce visual effects",
                              "Turning off transparency and animations speeds up the UI on "
                              "low-end hardware (changes the look).", "Low", "debloat",
                              features=tuple(visual)))

    order = {"High": 0, "Medium": 1, "Low": 2}
    return sorted(out, key=lambda x: order.get(x.impact, 3))


def score(suggestions: list) -> int:
    """Simple system score: drops from 100 by impact (High 25, Medium 10, Low 4)."""
    cost = {"High": 25, "Medium": 10, "Low": 4}
    return max(0, 100 - sum(cost.get(s.impact, 0) for s in suggestions if s.action))


# --------------------------------------------------------------------------- #
# Applying
# --------------------------------------------------------------------------- #
def set_power_scheme(guid: str, settings: Optional[Settings], log: Callable[[str], None], dry_run: bool) -> bool:
    if guid not in POWER_NAMES:
        raise ValueError(guid)
    if dry_run:
        log(f"[DRY RUN] Power plan would be set to '{POWER_NAMES[guid]}'.")
        return True
    prev = active_power_scheme()
    res = system.run(["powercfg", "/setactive", guid], timeout=15)
    if res.ok:
        if settings is not None and prev and prev != guid:
            settings["previous_power_scheme"] = prev
        log(f"[OK] Power plan: {POWER_NAMES[guid]}")
        return True
    log(f"[ERROR] Could not change the power plan: {res.stdout.strip()}")
    return False


def apply_suggestion(sug: Suggestion, *, settings: Settings, log: Callable[[str], None] = print,
                     bridge: Optional[debloat.Win11Debloat] = None) -> bool:
    dry = bool(settings["dry_run"])
    a = sug.action
    if a == "clean":
        cleaner.clean(cleaner.default_targets(settings["clean_targets"]), dry_run=dry,
                      min_age_hours=settings["min_file_age_hours"], log=log)
        return True
    if a == "power_balanced":
        return set_power_scheme(BALANCED, settings, log, dry)
    if a == "power_high":
        return set_power_scheme(HIGH_PERFORMANCE, settings, log, dry)
    if a == "debloat":
        bridge = bridge or debloat.Win11Debloat()
        rc = debloat.run(bridge, sug.features, restore_point=settings["create_restore_point"], dry_run=dry, log=log)
        return rc == 0
    if a == "open_storage":
        system.open_target("ms-settings:storagesense")
        return True
    if a == "open_startup":
        system.open_target("ms-settings:startupapps")
        return True
    if a == "open_taskmgr":
        system.open_target("taskmgr.exe")
        return True
    log(f"[INFO] {sug.title}: {sug.detail}")
    return True


@dataclass
class AutoResult:
    ran: bool
    reason: str
    conflicts: list = field(default_factory=list)
    applied: list = field(default_factory=list)


def auto_optimize(settings: Settings, *, log: Callable[[str], None] = print, force: bool = False,
                  snapshot: Optional[Snapshot] = None, detected: Optional[list] = None,
                  now: Optional[float] = None) -> AutoResult:
    """Automatic PC speed-up. NEVER runs if a conflicting program is present."""
    now = time.time() if now is None else now
    if not settings["auto_optimize"] and not force:
        return AutoResult(False, "Automatic speed-up is off.")
    found = conflicts.detect() if detected is None else detected
    if found:
        msg = conflicts.blocking_message(found)
        log("[BLOCKED] " + msg.replace("\n\n", "\n"))
        return AutoResult(False, "A conflicting optimizer program was found.", conflicts=found)
    interval = float(settings["auto_interval_hours"]) * 3600
    if not force and now - float(settings["last_auto_run"] or 0) < interval:
        return AutoResult(False, "The next automatic run is not due yet.")

    snap = snapshot or collect_snapshot(settings)
    todo = [s for s in suggest(snap) if s.auto_safe]
    if not settings["auto_include_debloat"]:
        todo = [s for s in todo if s.action != "debloat"]
    if not system.is_admin():
        # without administrator rights only user-level cleanup is possible
        todo = [s for s in todo if s.action == "clean"]
    applied = []
    log(f"[AUTO] Applying {len(todo)} safe improvements.")
    for s in todo:
        log(f"[AUTO] {s.title}")
        if apply_suggestion(s, settings=settings, log=log):
            applied.append(s.id)
    if not settings["dry_run"]:
        settings["last_auto_run"] = now
    return AutoResult(True, "Done.", applied=applied)
