"""Persistent settings: %LOCALAPPDATA%\\mrd-cln\\settings.json"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Optional

from . import paths

DEFAULTS: dict[str, Any] = {
    "theme": "Dark",
    "language": "en",                 # interface language code (see i18n.LANGS)
    "glass": True,                    # Windows 11 glass (acrylic) effect
    "glass_user_set": False,          # True once the user picked glass on/off in the Theme page
    "glass_auto_checked": False,      # True once the first-run performance check has run
    "auto_optimize": False,           # Automatic PC speed-up
    "auto_interval_hours": 24,        # Minimum hours between runs
    "auto_include_debloat": True,     # Win11Debloat performance tweaks in auto mode
    "last_auto_run": 0.0,
    "dry_run": False,                 # Dry run mode: nothing is changed
    "create_restore_point": True,     # Restore point before system changes
    "min_file_age_hours": 24,         # Temp files newer than this are kept
    "clean_targets": None,            # None = default targets
    "previous_power_scheme": None,    # For reverting the power plan
    "last_clean": None,               # Dashboard: {"time", "bytes", "files"} of the last real cleanup
    "last_speed": None,               # Dashboard: {"time", "score"} of the last Speed up analysis
    "last_update_check": None,        # Dashboard: {"time", "count"} of the last successful update check
}


_SAVE_LOCK = threading.Lock()     # the Tauri backend saves from several threads; they share the temp file

LEGACY_THEMES = {"Karanlık": "Dark", "Aydınlık": "Light", "Mor": "Purple", "Okyanus": "Ocean"}


class Settings:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else paths.data_dir() / "settings.json"
        self.data: dict[str, Any] = dict(DEFAULTS)
        self.session: dict[str, Any] = {}      # overrides for this run (--dry-run), never saved
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in DEFAULTS:
                        self.data[k] = v
                # Files from before the auto check: save() always wrote every default, so only
                # "glass": false is a real user choice (the probe must not override it); an old
                # "glass": true is just the default and still gets the first-run check.
                if raw.get("glass") is False and "glass_user_set" not in raw:
                    self.data["glass_user_set"] = True
                    self.data["glass_auto_checked"] = True
        except (OSError, ValueError):
            pass  # corrupt/missing file: defaults
        # Theme names were Turkish before 0.9.2; keep the user's pick.
        old = self.data.get("theme")
        if old in LEGACY_THEMES:
            self.data["theme"] = LEGACY_THEMES[old]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with _SAVE_LOCK:
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)

    def __getitem__(self, key: str) -> Any:
        return self.session[key] if key in self.session else self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        self.session.pop(key, None)            # an explicit choice replaces the override
        self.data[key] = value
        self.save()

    def get(self, key: str, default: Any = None) -> Any:
        return self.session[key] if key in self.session else self.data.get(key, default)
