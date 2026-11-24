"""Kalici ayarlar: %LOCALAPPDATA%\\mrd-cln\\settings.json"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Optional

from . import paths

DEFAULTS: dict[str, Any] = {
    "theme": "Karanlık",
    "glass": True,                    # Windows 11 cam (acrylic) efekti
    "auto_optimize": False,           # Otomatik PC hizlandirma
    "auto_interval_hours": 24,        # En sik kac saatte bir calissin
    "auto_include_debloat": True,     # Otomatik modda Win11Debloat performans ayarlari
    "last_auto_run": 0.0,
    "dry_run": False,                 # Simulasyon modu: hicbir sey degistirilmez
    "create_restore_point": True,     # Sistem degisikliginden once geri yukleme noktasi
    "min_file_age_hours": 24,         # Bundan yeni gecici dosyalar silinmez
    "clean_targets": None,            # None = varsayilan hedefler
    "previous_power_scheme": None,    # Guc plani geri alma icin
}


class Settings:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else paths.data_dir() / "settings.json"
        self.data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in DEFAULTS:
                        self.data[k] = v
        except (OSError, ValueError):
            pass  # bozuk/eksik dosya: varsayilanlar

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        self.data[key] = value
        self.save()

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)
