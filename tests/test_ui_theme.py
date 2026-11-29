"""Theme page UI: the glass toggle follows the current theme; the Effects card is content-sized."""
import pytest

pytestmark = pytest.mark.gui


@pytest.fixture
def app(monkeypatch):
    try:
        import customtkinter  # noqa: F401
        from mrdcln import glass, gui, maintenance
    except Exception as exc:
        pytest.skip(f"customtkinter not available: {exc}")
    monkeypatch.setattr(maintenance, "task_exists", lambda: False)
    # don't change the window appearance during tests: no DWM calls
    monkeypatch.setattr(glass, "enable", lambda w, *a: False)
    monkeypatch.setattr(glass, "disable", lambda w: None)
    monkeypatch.setattr(glass, "dark_titlebar", lambda *a: None)
    try:
        a = gui.App(dry_run=True)
    except Exception as exc:  # no display (CI)
        if "display" in str(exc).lower():
            pytest.skip("no display")
        raise
    a.withdraw()
    a.update()
    yield a
    a.destroy()


def test_light_theme_disables_glass_row(app):
    from mrdcln import gui
    app.apply_theme("Light")
    item = app.theme_list.get("glass")
    assert item.enabled is False
    assert item.sub == gui.App.GLASS_SUB_LIGHT


def test_dark_theme_enables_glass_row_when_supported(app):
    from mrdcln import glass, gui
    app.apply_theme("Dark")
    item = app.theme_list.get("glass")
    assert item.enabled is bool(glass.supported())
    assert item.sub.startswith(gui.App.GLASS_SUB)


def test_theme_switches_keep_saved_glass_setting(app):
    app.settings["glass"] = False
    for name in ("Light", "Dark", "Light", "Purple"):
        app.apply_theme(name)
        assert app.settings["glass"] is False
        assert app.theme_list.get("glass").checked is False


def test_effects_card_is_content_sized(app):
    import time
    # a withdrawn window has 1px canvases; map it invisibly so the layout is real
    app.attributes("-alpha", 0.0)
    app.deiconify()
    app.switch_tab("Theme")
    for _ in range(5):
        app.update()
        time.sleep(0.06)  # let the debounced (40 ms) re-render run
    lst = app.theme_list
    assert lst.fit_content
    # the card is exactly as tall as its content: no scrollbar, no empty stretch
    assert lst.winfo_height() <= lst._content_h + 24
    assert not lst._scroll_visible


def test_glass_palette_dims_surfaces_and_keeps_text():
    from mrdcln import glass, gui
    t = gui.THEMES["Ocean"]
    g = gui.glass_palette(t)
    assert g["bg"] == glass.GLASS_BG == "#000000"     # clear glass under everything

    def lum(c):
        return sum(int(c[i:i + 2], 16) for i in (1, 3, 5))
    for k in ("side", "card", "card2", "border"):
        assert lum(g[k]) < lum(t[k])                   # additive layers: dimmer than the solid colors
    assert g["text"] == t["text"] and g["accent"] == t["accent"]
    assert g["menu"] == t["card2"]                     # native popup menus stay solid
    assert g["tint"] == t["bg"]


def test_gradient_color_is_aabbggrr():
    from mrdcln import glass
    assert glass.gradient_color("#0b0e14", 0.72) == 0xB8140E0B
    assert glass.gradient_color("#ffffff", 0) == 0x00FFFFFF


def test_refused_glass_falls_back_to_solid_palette(app):
    from mrdcln import gui
    app.settings["glass"] = True
    app.apply_theme("Dark")                             # the fixture's enable() always refuses
    assert app.glass_on is False and app.glass_mode is False
    assert app.pal is gui.THEMES["Dark"]
    assert app.cget("fg_color") == gui.THEMES["Dark"]["bg"]
