"""Program icons for the Difference page, with no extra dependencies (no Pillow).

`png_for(spec)` takes a registry DisplayIcon value ("C:\\App\\app.exe,0", quoted or not),
extracts the icon with the Windows API and returns it as PNG bytes that Tk can show
(`tk.PhotoImage(data=base64.b64encode(png))`). Read-only: it only reads icon resources
from files that already exist. Any problem gives None (the page then draws a placeholder).

The icon is drawn onto a black and a white background; comparing the two gives a correct
alpha channel for old icons without one and for modern 32-bit icons alike.
"""
from __future__ import annotations

import os
import re
import struct
import zlib
from typing import Optional

SIZE = 24


def parse_icon_spec(spec: str, env: Optional[dict] = None) -> Optional[tuple[str, int]]:
    """'"C:\\x\\a.exe",2' -> ('C:\\x\\a.exe', 2). None if there is no usable path."""
    if not isinstance(spec, str):
        return None
    spec = spec.strip()
    if not spec:
        return None
    index = 0
    m = re.match(r'^(".*?"|[^,]*?)\s*(?:,\s*(-?\d+))?\s*$', spec)
    if m:
        spec, index = m.group(1), int(m.group(2) or 0)
    path = spec.strip().strip('"').strip()
    environ = os.environ if env is None else env
    path = re.sub(r"%([^%]+)%", lambda mm: environ.get(mm.group(1), mm.group(0)), path)
    return (path, index) if path else None


def encode_png(width: int, height: int, rgba: bytes) -> bytes:
    """Minimal RGBA PNG encoder (8 bit)."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    stride = width * 4
    raw = b"".join(b"\x00" + rgba[y * stride:(y + 1) * stride] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def combine_alpha(on_black: bytes, on_white: bytes) -> bytes:
    """Two BGRA renderings (same icon on black / on white) -> RGBA with real alpha."""
    out = bytearray(len(on_black))
    for i in range(0, len(on_black), 4):
        bb, bg, br = on_black[i], on_black[i + 1], on_black[i + 2]
        wb, wg, wr = on_white[i], on_white[i + 1], on_white[i + 2]
        a = 255 - max(wb - bb, wg - bg, wr - br)
        a = 0 if a < 0 else a
        if a:
            out[i], out[i + 1], out[i + 2] = (min(255, br * 255 // a), min(255, bg * 255 // a),
                                              min(255, bb * 255 // a))
        out[i + 3] = a
    return bytes(out)


def png_for(spec: str, size: int = SIZE) -> Optional[bytes]:
    """The icon named by a DisplayIcon value as PNG bytes, or None."""
    if os.name != "nt":
        return None
    parsed = parse_icon_spec(spec)
    if not parsed or not os.path.isfile(parsed[0]):
        return None
    try:
        rgba = _extract_rgba(parsed[0], parsed[1], size)
    except Exception:
        return None
    return encode_png(size, size, rgba) if rgba else None


_FOLDER_PNG: dict = {}


def folder_png(size: int = SIZE) -> Optional[bytes]:
    """The normal Windows folder icon (cached)."""
    if size not in _FOLDER_PNG:
        root = os.environ.get("SystemRoot", r"C:\Windows")
        _FOLDER_PNG[size] = (png_for(os.path.join(root, "System32", "imageres.dll") + ",3", size)
                             or png_for(os.path.join(root, "System32", "shell32.dll") + ",3", size))
    return _FOLDER_PNG[size]


def _extract_rgba(path: str, index: int, size: int) -> Optional[bytes]:
    import ctypes
    from ctypes import wintypes

    user32, gdi32, shell32 = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.shell32
    # 64-bit handles must be declared, otherwise ctypes truncates them to 32-bit ints
    H, I, U = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint
    for fn, res, args in (
            (shell32.ExtractIconExW, U, (wintypes.LPCWSTR, I, ctypes.POINTER(H), ctypes.POINTER(H), U)),
            (user32.DrawIconEx, wintypes.BOOL, (H, I, I, H, I, I, U, H, U)),
            (user32.DestroyIcon, wintypes.BOOL, (H,)),
            (user32.GetDC, H, (H,)),
            (user32.ReleaseDC, I, (H, H)),
            (gdi32.CreateCompatibleDC, H, (H,)),
            (gdi32.CreateDIBSection, H, (H, ctypes.c_void_p, U, ctypes.POINTER(H), H, wintypes.DWORD)),
            (gdi32.SelectObject, H, (H, H)),
            (gdi32.DeleteObject, wintypes.BOOL, (H,)),
            (gdi32.DeleteDC, wintypes.BOOL, (H,))):
        fn.restype, fn.argtypes = res, args

    large = H()
    small = H()
    got = shell32.ExtractIconExW(path, index, ctypes.byref(large), ctypes.byref(small), 1)
    if not got:
        return None
    hicon = large.value or small.value
    try:
        if not hicon:
            return None

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                        ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                        ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

        hdr = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        renders = []
        try:
            for fill in (0x00, 0xFF):
                bits = ctypes.c_void_p()
                bmp = gdi32.CreateDIBSection(mem, ctypes.byref(hdr), 0, ctypes.byref(bits), None, 0)
                if not bmp:
                    return None
                old = gdi32.SelectObject(mem, bmp)
                ctypes.memset(bits, fill, size * size * 4)
                user32.DrawIconEx(mem, 0, 0, hicon, size, size, 0, None, 3)   # DI_NORMAL
                renders.append(ctypes.string_at(bits, size * size * 4))
                gdi32.SelectObject(mem, old)
                gdi32.DeleteObject(bmp)
        finally:
            gdi32.DeleteDC(mem)
            user32.ReleaseDC(None, screen)
        rgba = combine_alpha(renders[0], renders[1])
        return rgba if any(rgba[3::4]) else None
    finally:
        for h in {large.value, small.value}:
            if h:
                user32.DestroyIcon(h)
