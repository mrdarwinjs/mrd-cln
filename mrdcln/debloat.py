"""Win11Debloat (https://github.com/Raphire/Win11Debloat, MIT) koprusu.

Win11Debloat `vendor/Win11Debloat` altinda upstream ile BIREBIR tutulur
(bkz. vendor/Win11Debloat.manifest.json). Bu modul o dosyalara dokunmaz;
sadece yapilandirma JSON'larini okur ve PowerShell betigini dogrulanmis
parametrelerle calistirir.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import paths, system

# Win11Debloat kontrol parametreleri: GUI'de ozellik olarak gosterilmez.
CONTROL_PARAMS = {
    "CLI", "Silent", "Sysprep", "LogPath", "Language", "User", "SkipExplorerRestart",
    "SkipRegistryBackup", "RunDefaults", "RunDefaultsLite", "RunSavedSettings", "Config",
    "AppRemovalTarget", "CreateRestorePoint", "Apps", "RemoveApps",
}
# Bizim arayuzden ASLA gonderilmeyen parametreler.
#  - ForceRemoveEdge: upstream'in de "NOT RECOMMENDED" dedigi, etkilesimli soru soran islem.
#  - ReplaceStart*: dosya yolu alan string parametreler.
#  - Sysprep/User/SkipRegistryBackup: varsayilan kullanici/yedeksiz calisma.
BLOCKED_PARAMS = {"ForceRemoveEdge", "ReplaceStart", "ReplaceStartAllUsers", "Sysprep", "User",
                  "SkipRegistryBackup", "Config", "AppRemovalTarget"}
# Guvenlik/kurtarma ozelligini zayiflatan ayarlar: arayuzde uyari ile gosterilir,
# otomatik hizlandirmada asla kullanilmaz.
RISKY_FEATURES = {
    "DisableBitlockerAutoEncryption": "Disk şifrelemenin otomatik açılmasını engeller.",
    "DisableDriverUpdates": "Windows Update sürücü güncellemelerini durdurur.",
    "DisableFindMyDevice": "Kayıp cihaz bulma özelliğini kapatır.",
    "DisableStorageSense": "Otomatik disk temizliğini kapatır.",
    "ClearStartAllUsers": "TÜM kullanıcıların Başlat menüsünü temizler.",
    "DisableModernStandbyNetworking": "Uyku modunda ağ bağlantısını keser.",
    "EnableWindowsSandbox": "İsteğe bağlı Windows özelliği kurar (yeniden başlatma).",
    "EnableWindowsSubsystemForLinux": "İsteğe bağlı Windows özelliği kurar (yeniden başlatma).",
}
# Hizlandirma icin guvenli kabul edilen, geri alinabilir (Undo .reg'i olan) ayarlar.
PERFORMANCE_PRESET = (
    "DisableTelemetry", "DisableSuggestions", "DisableBing",
    "DisableLockscreenTips", "DisableEdgeAds", "DisableCopilot", "DisableRecall",
    "DisableClickToDo", "DisableAISvcAutoStart", "DisableStartupDelay", "DisableDVR",
    "DisableDeliveryOptimization",
)

_APP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]*$")
_PARAM_RE = re.compile(r"\[(switch|string)\]\$(\w+)")


@dataclass
class Feature:
    id: str
    category_id: str
    label: str
    tooltip: str = ""
    requires_reboot: bool = False
    has_undo: bool = False
    group_id: Optional[str] = None
    min_version: Optional[int] = None
    max_version: Optional[int] = None

    @property
    def risky(self) -> bool:
        return self.id in RISKY_FEATURES

    def supported_on(self, build: int) -> bool:
        if not build:
            return True
        if self.min_version and build < self.min_version:
            return False
        if self.max_version and build > self.max_version:
            return False
        return True


@dataclass
class FeatureGroup:
    id: str
    category_id: str
    label: str
    tooltip: str
    options: list[tuple[str, str]] = field(default_factory=list)  # (feature_id, etiket)


@dataclass
class App:
    id: str
    name: str
    description: str
    recommendation: str   # safe | optional | unsafe
    selected_by_default: bool
    method: str
    aliases: tuple[str, ...] = ()   # ayni uygulamanin tum kimlikleri (ilki = id)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Win11Debloat:
    def __init__(self, vendor_dir: Path = paths.VENDOR_DIR, language: str = "tr-TR"):
        self.dir = Path(vendor_dir)
        self.script = self.dir / "Win11Debloat.ps1"
        self.language = language
        self._load()

    # ------------------------------------------------------------------ load
    def _lang(self, name: str) -> dict:
        p = self.dir / "Config" / "Languages" / self.language / name
        if not p.exists():
            p = self.dir / "Config" / "Languages" / "en-US" / name
        return _load_json(p)

    def _load(self) -> None:
        cfg = self.dir / "Config"
        features_json = _load_json(cfg / "Features.json")
        lang_feat = self._lang("Features.json")
        lang_cat = self._lang("Categories.json")
        lang_apps = self._lang("Apps.json")
        en_feat = _load_json(cfg / "Languages" / "en-US" / "Features.json")

        text = self.script.read_text(encoding="utf-8-sig")
        block = text[text.index("param ("):text.index("\n)\n")]
        self.switch_params = {name for kind, name in _PARAM_RE.findall(block) if kind == "switch"}
        self.string_params = {name for kind, name in _PARAM_RE.findall(block) if kind == "string"}
        m = re.search(r'\$script:Version\s*=\s*"([^"]+)"', text)
        self.version = m.group(1) if m else "?"

        name_to_cat = {c["Name"]: c["CategoryId"] for c in features_json["Categories"]}
        self.categories = [(c["CategoryId"], lang_cat.get(c["CategoryId"], {}).get("Label", c["Name"]))
                           for c in features_json["Categories"]]

        group_of = {}
        self.groups: dict[str, FeatureGroup] = {}
        for g in features_json.get("UiGroups", []):
            lg = lang_feat.get("UiGroups", {}).get(g["GroupId"], {})
            eg = en_feat.get("UiGroups", {}).get(g["GroupId"], {})
            grp = FeatureGroup(g["GroupId"], g["Category"], lg.get("Label", eg.get("Label", g["GroupId"])),
                               lg.get("ToolTip", ""))
            for v in g["Values"]:
                for fid in v["FeatureIds"]:
                    group_of[fid] = g["GroupId"]
                    label = lg.get("Values", {}).get(fid) or eg.get("Values", {}).get(fid) or fid
                    grp.options.append((fid, label))
            self.groups[g["GroupId"]] = grp

        self.features: dict[str, Feature] = {}
        for f in features_json["Features"]:
            fid = f["FeatureId"]
            if not f.get("Category") or fid in CONTROL_PARAMS or fid in BLOCKED_PARAMS:
                continue
            if fid not in self.switch_params:
                continue
            lf = lang_feat["Features"].get(fid, {})
            ef = en_feat["Features"].get(fid, {})
            self.features[fid] = Feature(
                id=fid,
                category_id=name_to_cat.get(f["Category"], f["Category"]),
                label=lf.get("Label") or ef.get("Label") or fid,
                tooltip=lf.get("ToolTip") or ef.get("ToolTip") or "",
                requires_reboot=bool(f.get("RequiresReboot")),
                has_undo=bool(f.get("RegistryUndoKey")),
                group_id=group_of.get(fid),
                min_version=f.get("MinVersion"),
                max_version=f.get("MaxVersion"),
            )
        self.defaults = [s["Name"] for s in _load_json(cfg / "DefaultSettings.json")["Settings"]
                         if s.get("Value") and s["Name"] in self.features]

        self.apps: dict[str, App] = {}
        for a in _load_json(cfg / "Apps.json")["Apps"]:
            ids = tuple(x.strip() for x in ([a["AppId"]] if isinstance(a["AppId"], str) else a["AppId"])
                        if isinstance(x, str) and x.strip())
            if not ids:
                continue
            la = lang_apps.get(ids[0], {})
            self.apps[ids[0]] = App(ids[0], la.get("FriendlyName", ids[0]), la.get("Description", ""),
                                    a.get("Recommendation", "optional"), bool(a.get("SelectedByDefault")),
                                    a.get("RemovalMethod", "Appx"), ids)

    # --------------------------------------------------------------- queries
    def features_in(self, category_id: str, build: Optional[int] = None) -> list[Feature]:
        build = system.windows_build() if build is None else build
        return [f for f in self.features.values() if f.category_id == category_id and f.supported_on(build)]

    def performance_preset(self) -> list[str]:
        return [f for f in PERFORMANCE_PRESET if f in self.features and not self.features[f].risky]

    # ------------------------------------------------------------- validate
    def validate(self, features: Iterable[str], apps: Iterable[str] = ()) -> tuple[list[str], list[str]]:
        feats = list(dict.fromkeys(features))
        app_list = list(dict.fromkeys(apps))
        for f in feats:
            if f in BLOCKED_PARAMS or f in CONTROL_PARAMS:
                raise ValueError(f"Bu parametre mrd-cln üzerinden gönderilemez: {f}")
            if f not in self.features and f not in ("RemoveGamingApps", "RemoveHPApps"):
                raise ValueError(f"Bilinmeyen Win11Debloat özelliği: {f!r}")
            if f not in self.switch_params:
                raise ValueError(f"Win11Debloat bu parametreyi tanımıyor: {f!r}")
        seen_groups = {}
        for f in feats:
            g = self.features[f].group_id if f in self.features else None
            if g:
                if g in seen_groups:
                    raise ValueError(f"Aynı gruptan iki seçenek seçilemez: {seen_groups[g]} / {f}")
                seen_groups[g] = f
        for a in app_list:
            if not _APP_ID_RE.match(a) or a not in self.apps:
                raise ValueError(f"Bilinmeyen uygulama kimliği: {a!r}")
        return feats, app_list

    # -------------------------------------------------------------- command
    def build_command(self, features: Iterable[str], apps: Iterable[str] = (), *,
                      script_path: Optional[Path] = None, log_dir: Optional[Path] = None) -> list[str]:
        """Win11Debloat'u sessiz modda calistiracak komut listesi.

        Geri yukleme noktasi mrd-cln tarafindan ONCEDEN olusturulur (bkz.
        `run`), cunku Win11Debloat sessiz modda nokta olusturamazsa devam eder.
        Kayit defteri yedegi Win11Debloat tarafindan her zaman alinir
        (-SkipRegistryBackup asla gonderilmez).
        """
        feats, app_list = self.validate(features, apps)
        if not feats and not app_list:
            raise ValueError("Hiçbir değişiklik seçilmedi.")
        cmd = [system.windows_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass",
               "-File", str(script_path or self.script), "-Silent"]
        if log_dir:
            cmd += ["-LogPath", str(log_dir)]
        cmd += [f"-{f}" for f in feats]
        if app_list:
            all_ids = [i for a in app_list for i in (self.apps[a].aliases or (a,))]
            for i in all_ids:
                if not _APP_ID_RE.match(i):
                    raise ValueError(f"Geçersiz uygulama kimliği: {i!r}")
            cmd += ["-RemoveApps", "-Apps", ",".join(dict.fromkeys(all_ids))]
        return cmd

    def gui_command(self, script_path: Optional[Path] = None) -> list[str]:
        """Win11Debloat'un kendi (orijinal) WPF arayuzu."""
        return [system.windows_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(script_path or self.script)]

    # -------------------------------------------------------------- runtime
    def runtime_copy(self) -> Path:
        """Betigi %LOCALAPPDATA%\\mrd-cln\\Win11Debloat altina kopyalar.

        Derlenmis (onefile) surumde gecici klasor program kapaninca silinir;
        kalici kopya bunu onler. Kopya manifest ile dogrulanir.
        """
        target = paths.data_dir() / "Win11Debloat"
        stamp = target / ".mrdcln-stamp"
        want = hashlib.sha256(paths.VENDOR_MANIFEST.read_bytes()).hexdigest() if paths.VENDOR_MANIFEST.exists() else self.version
        if stamp.exists() and stamp.read_text(encoding="utf-8").strip() == want:
            return target / "Win11Debloat.ps1"
        if target.exists():
            # safety-reviewed: yalnizca kendi veri klasorumuz (%LOCALAPPDATA%\mrd-cln\Win11Debloat)
            from .safety import is_within, is_hard_protected
            if not is_within(target, paths.data_dir(), strict=True) or is_hard_protected(target):
                raise RuntimeError(f"Beklenmeyen hedef klasör: {target}")
            shutil.rmtree(target)
        shutil.copytree(self.dir, target)
        stamp.write_text(want, encoding="utf-8")
        return target / "Win11Debloat.ps1"


def verify_vendor(vendor_dir: Path = paths.VENDOR_DIR, manifest: Path = paths.VENDOR_MANIFEST) -> list[str]:
    """Upstream ile birebirlik kontrolu. Farkli dosyalarin listesini dondurur."""
    data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    current = {}
    base = Path(vendor_dir)
    for p in base.rglob("*"):
        if p.is_file() and p.name != ".mrdcln-stamp":
            current[p.relative_to(base).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return sorted(k for k in set(data["files"]) | set(current) if data["files"].get(k) != current.get(k))


# --------------------------------------------------------------------------- #
# Geri yukleme noktasi
# --------------------------------------------------------------------------- #
RESTORE_POINT_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
  $last = Get-ComputerRestorePoint -ErrorAction SilentlyContinue | Sort-Object SequenceNumber | Select-Object -Last 1
  if ($last) {
    $age = (Get-Date) - $last.ConvertToDateTime($last.CreationTime)
    if ($age.TotalMinutes -lt 1440) { Write-Output "RECENT $([int]$age.TotalMinutes)"; exit 0 }
  }
  Enable-ComputerRestore -Drive "$env:SystemDrive\"
  Checkpoint-Computer -Description '__DESC__' -RestorePointType 'MODIFY_SETTINGS'
  Write-Output 'CREATED'; exit 0
} catch { Write-Output "FAILED $($_.Exception.Message)"; exit 1 }
"""


def create_restore_point(description: str = "mrd-cln", log: Callable[[str], None] = print) -> bool:
    """Geri yukleme noktasi olusturur. Son 24 saatte varsa onu kabul eder."""
    safe_desc = re.sub(r"[^A-Za-z0-9 _\-]", "", description)[:60] or "mrd-cln"
    res = system.run(system.powershell_cmd(RESTORE_POINT_SCRIPT.replace("__DESC__", safe_desc)), timeout=600)
    out = res.stdout.strip()
    if res.ok and "CREATED" in out:
        log("[OK] Sistem geri yükleme noktası oluşturuldu.")
        return True
    if res.ok and "RECENT" in out:
        log("[OK] Son 24 saat içinde oluşturulmuş bir geri yükleme noktası zaten var.")
        return True
    log(f"[HATA] Geri yükleme noktası oluşturulamadı: {out or res.returncode}")
    return False


def run(bridge: Win11Debloat, features: Iterable[str], apps: Iterable[str] = (), *,
        restore_point: bool = True, dry_run: bool = False, log: Callable[[str], None] = print) -> int:
    """Secilen Win11Debloat ayarlarini uygular. Cikis kodu dondurur."""
    feats, app_list = bridge.validate(features, apps)
    if dry_run:
        log("[SİMÜLASYON] Win11Debloat şu parametrelerle çalışacaktı:")
        log("  " + " ".join(f"-{f}" for f in feats) + (f" -RemoveApps -Apps {','.join(app_list)}" if app_list else ""))
        return 0
    if not system.is_admin():
        log("[HATA] Win11Debloat yönetici yetkisi gerektirir. Uygulamayı yönetici olarak başlatın.")
        return 5
    if restore_point and not create_restore_point("mrd-cln Win11Debloat", log):
        log("[DURDURULDU] Geri yükleme noktası olmadan değişiklik yapılmadı.")
        return 6
    script = bridge.runtime_copy()
    cmd = bridge.build_command(feats, app_list, script_path=script, log_dir=paths.logs_dir())
    log("[BİLGİ] Win11Debloat çalışıyor (kayıt defteri yedeği otomatik alınır)...")
    return system.stream(cmd, log, timeout=3600)
