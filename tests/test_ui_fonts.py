"""The bundled font and the generated app icon."""
import importlib.util
import struct

from mrdcln import fonts, gui, paths
from tests.test_gui import app  # noqa: F401  (shared fixture)


def test_font_files_and_license_are_bundled():
    for name in fonts.FILES:
        assert (paths.FONTS_DIR / name).read_bytes()[:4] == b"\x00\x01\x00\x00", name
    assert "SIL Open Font License" in (paths.FONTS_DIR / "OFL.txt").read_text(encoding="utf-8")


def test_builder_embeds_the_fonts():
    import builder
    assert "--include-data-dir=fonts=fonts" in builder.nuitka_cmd()


def test_latin_languages_use_figtree_and_others_keep_segoe(app):  # noqa: F811
    app._rebuild_ui("tr")
    assert gui.FONT_TEXT == gui.FONT_DISPLAY == fonts.FAMILY
    assert app.fonts["body"].actual("family") == fonts.FAMILY
    app._rebuild_ui("ru")
    assert gui.FONT_TEXT.startswith("Segoe")
    assert app.fonts["head"].cget("family").startswith("Segoe")
    app._rebuild_ui("en")
    assert app.fonts["small"].cget("family") == fonts.FAMILY


def test_icon_file_matches_the_generator():
    spec = importlib.util.spec_from_file_location("make_icon", paths.APP_DIR / "tools" / "make_icon.py")
    make_icon = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_icon)
    data = paths.ICON_PATH.read_bytes()
    count = struct.unpack("<H", data[4:6])[0]
    assert [data[6 + 16 * i] or 256 for i in range(count)] == list(make_icon.SIZES)
    assert data.endswith(make_icon.encode_png(256, 256, make_icon.render(256)))
