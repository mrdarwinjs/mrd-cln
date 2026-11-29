"""Application and data folder paths."""
import os
from pathlib import Path

# Source root (where main.py lives). Also valid in a Nuitka onefile build.
APP_DIR = Path(__file__).resolve().parent.parent
VENDOR_DIR = APP_DIR / "vendor" / "Win11Debloat"
VENDOR_MANIFEST = APP_DIR / "vendor" / "Win11Debloat.manifest.json"
ICON_PATH = APP_DIR / "appicon" / "favicon.ico"
FONTS_DIR = APP_DIR / "fonts"


def data_dir() -> Path:
    """Per-user persistent data folder: %LOCALAPPDATA%\\mrd-cln"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / "mrd-cln"
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
