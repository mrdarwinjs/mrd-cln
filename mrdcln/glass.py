"""Windows 11 cam (acrylic/Mica) pencere arka plani.

DWM'e pencerenin arka planini sistem "backdrop"u (bulanik acrylic) ile
cizmesini soyler. Pencere zemini bir anahtar renkle (GLASS_BG) boyanir ve
bu renk saydam yapilir: kartlarin arasindaki bosluklar bulanik cam olur,
kartlar ise TAMAMEN OPAK kalir; yazilar her arka planda okunur.

(Siyah zemin + DwmExtendFrame tek basina kullanilsaydi GDI pikselleri
alfa=0 oldugu icin tum kartlar da arka planla toplanip soluk gorunurdu.)

Yalnizca pencerenin kendi gorunumunu degistirir (DwmSetWindowAttribute),
sisteme kalici hicbir sey yazmaz. Desteklenmeyen surumlerde sessizce kapanir.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from . import system

GLASS_BG = "#010203"   # anahtar renk: bu renkteki pikseller cam olur

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_NONE, DWMSBT_MAINWINDOW, DWMSBT_TRANSIENTWINDOW = 1, 2, 3   # yok, Mica, Acrylic


class MARGINS(ctypes.Structure):
    _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int), ("top", ctypes.c_int), ("bottom", ctypes.c_int)]


def supported() -> bool:
    """Sistem backdrop'u Windows 11 22H2 (build 22621) ve sonrasinda var."""
    return system.IS_WINDOWS and system.windows_build() >= 22621


def _hwnd(window) -> int:
    window.update_idletasks()
    return ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()


def _set(hwnd: int, attr: int, value: int) -> bool:
    v = ctypes.c_int(value)
    return ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v)) == 0


def dark_titlebar(window, dark: bool = True) -> None:
    if system.IS_WINDOWS:
        try:
            _set(_hwnd(window), DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if dark else 0)
            _set(_hwnd(window), DWMWA_WINDOW_CORNER_PREFERENCE, 2)  # yuvarlak koseler
        except Exception:
            pass


def enable(window, kind: int = DWMSBT_TRANSIENTWINDOW) -> bool:
    if not supported():
        return False
    try:
        hwnd = _hwnd(window)
        dark_titlebar(window, True)
        window.wm_attributes("-transparentcolor", GLASS_BG)
        m = MARGINS(-1, -1, -1, -1)
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(m))
        return _set(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, kind)
    except Exception:
        return False


def disable(window) -> None:
    if not supported():
        return
    try:
        hwnd = _hwnd(window)
        window.wm_attributes("-transparentcolor", "")
        _set(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NONE)
        m = MARGINS(0, 0, 0, 0)
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(m))
    except Exception:
        pass
