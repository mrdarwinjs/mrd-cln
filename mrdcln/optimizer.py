"""PC hizlandirma: sistem analizi, oneriler ve otomatik hizlandirma.

- `collect_snapshot()` sistemi SALT OKUNUR inceler.
- `suggest(snapshot)` saf bir fonksiyondur (test edilebilir), oneri listesi dondurur.
- `apply_suggestion()` tek bir oneriyi uygular.
- `auto_optimize()` yalnizca `auto_safe` oneriler uygular ve cakisan bir
  optimizasyon programi varsa HIC calismaz.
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
POWER_NAMES = {POWER_SAVER: "Güç tasarrufu", BALANCED: "Dengeli", HIGH_PERFORMANCE: "Yüksek performans",
               ULTIMATE: "Nihai performans"}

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
    # Win11Debloat ozellik id -> uygulanmis mi (True/False/None)
    tweaks: dict[str, Optional[bool]] = field(default_factory=dict)

    @property
    def disk_free_pct(self) -> float:
        return 100.0 * self.disk_free / self.disk_total if self.disk_total else 100.0


@dataclass
class Suggestion:
    id: str
    title: str
    detail: str
    impact: str                  # Yüksek | Orta | Düşük
    action: Optional[str]        # None = sadece bilgi
    auto_safe: bool = False      # otomatik hizlandirmada uygulanabilir mi
    features: tuple[str, ...] = ()   # debloat aksiyonu icin


# --------------------------------------------------------------------------- #
# Analiz (salt okunur)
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
        return (s.BatteryFlag & 0xFF) != 128  # 128 = pil yok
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
# Oneriler (saf fonksiyon)
# --------------------------------------------------------------------------- #
def suggest(s: Snapshot) -> list[Suggestion]:
    out: list[Suggestion] = []

    if s.junk_bytes >= 200 * MB:
        out.append(Suggestion("clean_junk", "Gereksiz dosyaları temizle",
                              f"{cleaner.human_size(s.junk_bytes)} geçici dosya bulundu.",
                              "Yüksek" if s.junk_bytes >= 2 * GB else "Orta", "clean", auto_safe=True))

    if s.disk_total and s.disk_free_pct < 15:
        out.append(Suggestion("low_disk", "Sistem diski dolmak üzere",
                              f"Boş alan %{s.disk_free_pct:.0f}. Windows %15'in altında yavaşlar. "
                              "Depolama Algısı ile büyük dosyaları gözden geçirin.",
                              "Yüksek", "open_storage"))

    if s.power_scheme == POWER_SAVER:
        out.append(Suggestion("power_balanced", "Güç tasarrufu modu açık",
                              "İşlemci hızı kısıtlanıyor. 'Dengeli' plana geçmek performansı artırır.",
                              "Yüksek", "power_balanced", auto_safe=True))
    elif s.power_scheme == BALANCED and not s.has_battery:
        out.append(Suggestion("power_high", "Yüksek performans güç planı",
                              "Masaüstü bilgisayarlarda 'Yüksek performans' gecikmeleri azaltır "
                              "(biraz daha fazla enerji tüketir). İstediğiniz zaman geri alabilirsiniz.",
                              "Orta", "power_high"))

    if s.startup_count > 8:
        out.append(Suggestion("startup", "Çok fazla başlangıç uygulaması",
                              f"{s.startup_count} uygulama Windows ile başlıyor. Gereksiz olanları kapatın.",
                              "Yüksek" if s.startup_count > 15 else "Orta", "open_startup"))

    if s.uptime_hours > 72:
        out.append(Suggestion("restart", "Bilgisayarı yeniden başlatın",
                              f"Sistem {s.uptime_hours / 24:.0f} gündür açık. Yeniden başlatmak belleği "
                              "ve bekleyen güncellemeleri temizler.", "Orta", None))

    if s.ram_used_pct >= 85:
        out.append(Suggestion("ram", "Bellek kullanımı yüksek",
                              f"RAM %{s.ram_used_pct:.0f} dolu. Kullanmadığınız uygulamaları kapatın.",
                              "Orta", "open_taskmgr"))

    perf = [f for f in debloat.PERFORMANCE_PRESET if s.tweaks.get(f) is False]
    if perf:
        out.append(Suggestion("debloat_perf", "Arka plan yükünü azalt (Win11Debloat)",
                              "Telemetri, Bing araması, öneriler, widget'lar, oyun kaydı gibi arka plan "
                              f"servislerini kapatır. Uygulanmamış ayar: {len(perf)}. Geri alınabilir.",
                              "Orta", "debloat", auto_safe=True, features=tuple(perf)))

    visual = [f for f in ("DisableTransparency", "DisableAnimations") if s.tweaks.get(f) is False]
    if visual and s.ram_total and s.ram_total <= 8 * GB:
        out.append(Suggestion("debloat_visual", "Görsel efektleri azalt",
                              "Saydamlık ve animasyonları kapatmak düşük donanımlı sistemlerde "
                              "arayüzü hızlandırır (görünümü değiştirir).", "Düşük", "debloat",
                              features=tuple(visual)))

    order = {"Yüksek": 0, "Orta": 1, "Düşük": 2}
    return sorted(out, key=lambda x: order.get(x.impact, 3))


# --------------------------------------------------------------------------- #
# Uygulama
# --------------------------------------------------------------------------- #
def set_power_scheme(guid: str, settings: Optional[Settings], log: Callable[[str], None], dry_run: bool) -> bool:
    if guid not in POWER_NAMES:
        raise ValueError(guid)
    if dry_run:
        log(f"[SİMÜLASYON] Güç planı '{POWER_NAMES[guid]}' yapılacaktı.")
        return True
    prev = active_power_scheme()
    res = system.run(["powercfg", "/setactive", guid], timeout=15)
    if res.ok:
        if settings is not None and prev and prev != guid:
            settings["previous_power_scheme"] = prev
        log(f"[OK] Güç planı: {POWER_NAMES[guid]}")
        return True
    log(f"[HATA] Güç planı değiştirilemedi: {res.stdout.strip()}")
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
    log(f"[BİLGİ] {sug.title}: {sug.detail}")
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
    """Otomatik PC hizlandirma. Cakisan program varsa ASLA calismaz."""
    now = time.time() if now is None else now
    if not settings["auto_optimize"] and not force:
        return AutoResult(False, "Otomatik hızlandırma kapalı.")
    found = conflicts.detect() if detected is None else detected
    if found:
        msg = conflicts.blocking_message(found)
        log("[ENGELLENDİ] " + msg.replace("\n\n", "\n"))
        return AutoResult(False, "Çakışan optimizasyon programı bulundu.", conflicts=found)
    interval = float(settings["auto_interval_hours"]) * 3600
    if not force and now - float(settings["last_auto_run"] or 0) < interval:
        return AutoResult(False, "Bir sonraki otomatik çalışma zamanı gelmedi.")

    snap = snapshot or collect_snapshot(settings)
    todo = [s for s in suggest(snap) if s.auto_safe]
    if not settings["auto_include_debloat"]:
        todo = [s for s in todo if s.action != "debloat"]
    if not system.is_admin():
        # yonetici degilken sadece kullanici duzeyindeki temizlik yapilabilir
        todo = [s for s in todo if s.action == "clean"]
    applied = []
    log(f"[OTOMATİK] {len(todo)} güvenli iyileştirme uygulanacak.")
    for s in todo:
        log(f"[OTOMATİK] {s.title}")
        if apply_suggestion(s, settings=settings, log=log):
            applied.append(s.id)
    if not settings["dry_run"]:
        settings["last_auto_run"] = now
    return AutoResult(True, "Tamamlandı.", applied=applied)
