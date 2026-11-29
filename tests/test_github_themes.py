"""GitHub Dark / GitHub Light themes: complete palettes, selectable, saved, glass rules."""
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
    monkeypatch.setattr(glass, "enable", lambda w, *a: False)
    monkeypatch.setattr(glass, "disable", lambda w: None)
    monkeypatch.setattr(glass, "dark_titlebar", lambda *a: None)
    try:
        a = gui.App(dry_run=True)
    except Exception as exc:
        if "display" in str(exc).lower():
            pytest.skip("no display")
        raise
    a.withdraw()
    a.update()
    yield a
    a.destroy()


def test_github_themes_have_every_color_key():
    from mrdcln import gui
    keys = set(gui.THEMES["Dark"])
    for name in ("GitHub Dark", "GitHub Light"):
        assert set(gui.THEMES[name]) == keys, name


def test_github_theme_modes_and_glass_flags():
    from mrdcln import gui
    assert gui.THEMES["GitHub Dark"]["mode"] == "dark" and gui.THEMES["GitHub Dark"]["glass"] is True
    assert gui.THEMES["GitHub Light"]["mode"] == "light" and gui.THEMES["GitHub Light"]["glass"] is False


def test_github_theme_cards_exist_and_can_be_picked(app):
    assert {"GitHub Dark", "GitHub Light"} <= set(app._theme_cards)
    for name in ("GitHub Dark", "GitHub Light"):
        app._pick_theme(name)
        assert app.settings["theme"] == name and app.theme_name == name
        assert app._theme_cards[name]["mark"].cget("text") == "✓ Selected"


def test_github_light_disables_glass_row(app):
    from mrdcln import gui
    app.apply_theme("GitHub Light")
    assert app.theme_list.get("glass").enabled is False
    assert app.theme_list.get("glass").sub == gui.App.GLASS_SUB_LIGHT
