"""Program icon helpers (Difference page): DisplayIcon parsing, PNG encoding, alpha, real extraction."""
import os
import struct
import zlib

import pytest

from mrdcln import icons


def test_parse_icon_spec_variants():
    assert icons.parse_icon_spec(r'"C:\App\a.exe",2') == (r"C:\App\a.exe", 2)
    assert icons.parse_icon_spec(r"C:\App\a.exe,0") == (r"C:\App\a.exe", 0)
    assert icons.parse_icon_spec(r"C:\App\a.ico") == (r"C:\App\a.ico", 0)
    assert icons.parse_icon_spec(r'"C:\Program Files\x y\a.exe"') == (r"C:\Program Files\x y\a.exe", 0)
    assert icons.parse_icon_spec(r"%SYSTEMROOT%\a.dll,-5", {"SYSTEMROOT": r"C:\Windows"}) == (r"C:\Windows\a.dll", -5)
    assert icons.parse_icon_spec("") is None and icons.parse_icon_spec(None) is None


def test_encode_png_is_a_valid_rgba_png():
    pixels = bytes([255, 0, 0, 255, 0, 255, 0, 128])
    png = icons.encode_png(2, 1, pixels)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    w, h, depth, ctype = struct.unpack(">IIBB", png[16:26])
    assert (w, h, depth, ctype) == (2, 1, 8, 6)
    idat = png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8]
    assert zlib.decompress(idat) == b"\x00" + pixels


def test_combine_alpha_opaque_transparent_and_half():
    # BGRA pixels: opaque red / fully transparent / 50% white
    black = bytes([0, 0, 255, 0, 0, 0, 0, 0, 128, 128, 128, 0])
    white = bytes([0, 0, 255, 0, 255, 255, 255, 0, 255, 255, 255, 0])
    out = icons.combine_alpha(black, white)
    assert out[0:4] == bytes([255, 0, 0, 255])         # opaque red stays red
    assert out[7] == 0                                 # transparent
    assert 126 <= out[11] <= 129 and out[8] >= 250     # half-transparent white


@pytest.mark.skipif(os.name != "nt", reason="Windows icon API")
def test_png_for_real_system_exe_and_missing_file():
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "notepad.exe")
    png = icons.png_for(f'"{exe}",0')
    assert png and png.startswith(b"\x89PNG")
    assert icons.png_for(r"C:\definitely\missing.exe") is None
    assert icons.png_for("") is None


@pytest.mark.skipif(os.name != "nt", reason="Windows icon API")
def test_folder_png_is_the_normal_folder_icon():
    png = icons.folder_png()
    assert png and png.startswith(b"\x89PNG")
