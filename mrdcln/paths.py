"""Uygulama ve veri klasoru yollari."""
import os
from pathlib import Path

# Kaynak kok dizini (main.py'nin bulundugu yer). Nuitka onefile'da da gecerli.
APP_DIR = Path(__file__).resolve().parent.parent
VENDOR_DIR = APP_DIR / "vendor" / "Win11Debloat"
VENDOR_MANIFEST = APP_DIR / "vendor" / "Win11Debloat.manifest.json"
ICON_PATH = APP_DIR / "appicon" / "favicon.ico"


def data_dir() -> Path:
    """Kullaniciya ait kalici veri klasoru: %LOCALAPPDATA%\\mrd-cln"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / "mrd-cln"
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
