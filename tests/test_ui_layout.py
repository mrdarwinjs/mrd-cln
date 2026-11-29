"""GUI layout tests: summary-card subtitles wrap to their column, and the empty placeholders look neutral."""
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


def _wrap(label) -> int:
    return int(str(label.cget("wraplength")))


def _settle(app, rounds: int = 3):
    for _ in range(rounds):
        app.update()


def test_clean_subtitle_wraps_within_its_column_at_min_size(app):
    app.deiconify()
    app.geometry("1020x700")
    app.switch_tab("Cleanup")
    _settle(app)
    width = app.clean_sub.winfo_width()
    if width < 50:
        pytest.skip("widget geometry unavailable in this environment")
    assert 0 < _wrap(app.clean_sub) <= width


def test_subtitles_wrap_on_all_summary_cards(app):
    app.deiconify()
    app.geometry("1020x700")
    for tab, label_name in [("Cleanup", "clean_sub"), ("Speed up", "speed_summary"),
                            ("Debloat", "db_sub"), ("Updates", "upd_sub")]:
        app.switch_tab(tab)
        _settle(app)
        label = getattr(app, label_name, None)
        if label is None:  # e.g. the Debloat card is not built without the Win11Debloat bridge
            continue
        width = label.winfo_width()
        if width < 50:
            pytest.skip("widget geometry unavailable in this environment")
        assert 0 < _wrap(label) <= width, tab


def test_empty_placeholders_are_neutral_page_icons(app):
    from mrdcln.gui import TABS
    app.switch_tab("Cleanup")
    app.update()
    assert app.clean_total.cget("text") == dict(TABS)["Cleanup"]
    assert app.clean_total.cget("text_color") == app.pal["subtext"]
    assert app.speed_score.cget("text") == dict(TABS)["Speed up"]
    assert app.speed_score.cget("text_color") == app.pal["subtext"]
    assert app.upd_count.cget("text") == dict(TABS)["Updates"]
    assert app.upd_count.cget("text_color") == app.pal["subtext"]
