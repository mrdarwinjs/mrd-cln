"""The bundled interface font (Figtree, SIL Open Font License, see fonts/OFL.txt).

The files are registered for this process only (FR_PRIVATE): nothing is installed
on the system and the registration disappears when the app exits.
"""
from __future__ import annotations

import ctypes

from . import paths, system

FAMILY = "Figtree"
FILES = ("Figtree-Regular.ttf", "Figtree-Bold.ttf")
# Figtree has no Cyrillic or CJK letters: these languages keep the Windows font.
UNSUPPORTED_LANGS = frozenset({"ru", "ja", "zh", "ko"})
_FR_PRIVATE = 0x10
_loaded = False


def load() -> bool:
    """Makes the bundled font usable by Tk. False if that is not possible (the app then uses Segoe)."""
    global _loaded
    if _loaded or not system.IS_WINDOWS:
        return _loaded
    try:
        add = ctypes.windll.gdi32.AddFontResourceExW
        _loaded = all([add(str(paths.FONTS_DIR / name), _FR_PRIVATE, 0) for name in FILES])
    except Exception:
        _loaded = False
    return _loaded
