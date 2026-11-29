"""Windows glass (blurred acrylic) window background, macOS "vibrancy" style.

The whole window is drawn by DWM over a blurred, tinted copy of what is behind it
(SetWindowCompositionAttribute + ACCENT_ENABLE_ACRYLICBLURBEHIND). The tint color
and opacity come from the theme, so each dark theme gets its own colored glass.

How Tk content looks on top of it: GDI writes alpha=0, so DWM composites the
client area ADDITIVELY over the glass. Pure black (GLASS_BG) is fully clear glass,
a dark color shows up as a slightly lighter translucent layer (cards, sidebar),
and light text stays crisp. gui.py uses a matching "glass palette" for that.

Unlike the old color-key approach, nothing is click-through and rounded corners
have no dark fringe. Only changes the window's own appearance and never writes
anything permanent to the system. Silently turns off on unsupported versions.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from . import system

GLASS_BG = "#000000"   # window ground in glass mode: black = fully clear glass

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_NONE = 1
DWMWA_COLOR_DEFAULT = 0xFFFFFFFF

WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
ACCENT_FLAG_DRAW_ALL_BORDERS = 0x1E0   # left|top|right|bottom borders


class MARGINS(ctypes.Structure):
    _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int), ("top", ctypes.c_int), ("bottom", ctypes.c_int)]


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int), ("GradientColor", ctypes.c_uint),
                ("AnimationId", ctypes.c_int)]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]


def supported() -> bool:
    """Smooth acrylic accent + rounded DWM corners: Windows 11 22H2 (build 22621) and later."""
    return system.IS_WINDOWS and system.windows_build() >= 22621


def _hwnd(window) -> int:
    window.update_idletasks()
    return ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()


def _set(hwnd: int, attr: int, value: int) -> bool:
    v = ctypes.c_uint(value & 0xFFFFFFFF)
    return ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v)) == 0


def _colorref(hex_color: str) -> int:
    """'#rrggbb' -> COLORREF (0x00BBGGRR)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


def gradient_color(tint: str, opacity: float) -> int:
    """'#rrggbb' + opacity (0..1) -> the accent policy's 0xAABBGGRR tint."""
    a = max(0, min(255, round(opacity * 255)))
    return (a << 24) | _colorref(tint)


def _accent(hwnd: int, state: int, color: int = 0) -> bool:
    policy = ACCENT_POLICY(state, ACCENT_FLAG_DRAW_ALL_BORDERS if state else 0, color, 0)
    data = WINDOWCOMPOSITIONATTRIBDATA(WCA_ACCENT_POLICY, ctypes.cast(ctypes.pointer(policy), ctypes.c_void_p),
                                       ctypes.sizeof(policy))
    return bool(ctypes.windll.user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data)))


def _extend_frame(hwnd: int, on: bool) -> None:
    m = MARGINS(-1, -1, -1, -1) if on else MARGINS(0, 0, 0, 0)
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(m))


def dark_titlebar(window, dark: bool = True) -> None:
    if system.IS_WINDOWS:
        try:
            _set(_hwnd(window), DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if dark else 0)
            _set(_hwnd(window), DWMWA_WINDOW_CORNER_PREFERENCE, 2)  # rounded corners
        except Exception:
            pass


def caption_color(tint: str, opacity: float) -> str:
    """A solid title bar color close to how the glass looks over an average desktop (the
    title bar itself cannot be glass: an extended frame turns the accent black)."""
    h = tint.lstrip("#")
    return "#" + "".join(f"{round(int(h[i:i + 2], 16) * opacity + 0x50 * (1 - opacity)):02x}" for i in (0, 2, 4))


def enable(window, tint: str = "#101318", opacity: float = 0.74, border: str = "") -> bool:
    """Turns the whole window into tinted glass. border: optional '#rrggbb' hairline around the window."""
    if not supported():
        return False
    try:
        hwnd = _hwnd(window)
        dark_titlebar(window, True)
        window.wm_attributes("-transparentcolor", "")      # leftovers from the old color-key method
        _set(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NONE)  # the accent draws the backdrop, not the system
        _extend_frame(hwnd, False)                          # an extended frame would turn the accent black
        if border:
            _set(hwnd, DWMWA_BORDER_COLOR, _colorref(border))
        _set(hwnd, DWMWA_CAPTION_COLOR, _colorref(caption_color(tint, opacity)))
        return _accent(hwnd, ACCENT_ENABLE_ACRYLICBLURBEHIND, gradient_color(tint, opacity))
    except Exception:
        return False


def disable(window) -> None:
    if not supported():
        return
    try:
        hwnd = _hwnd(window)
        _accent(hwnd, ACCENT_DISABLED)
        _extend_frame(hwnd, False)
        _set(hwnd, DWMWA_BORDER_COLOR, DWMWA_COLOR_DEFAULT)
        _set(hwnd, DWMWA_CAPTION_COLOR, DWMWA_COLOR_DEFAULT)
    except Exception:
        pass
