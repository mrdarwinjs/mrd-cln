"""Lazy page building: only the visible page at startup, the rest on demand or when idle."""
from mrdcln import gui
from tests.test_gui import app as eager_app  # noqa: F401  (shared fixture: patches dialogs and glass)

import pytest


@pytest.fixture
def app(eager_app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(gui.App, "LAZY_PAGES", True)
    eager_app._rebuild_ui("en")          # rebuild the shell the way a normal start does
    return eager_app


def test_only_the_visible_page_is_built(app):
    assert app._built == {app.active_tab}
    assert not app.frames["Debloat"].winfo_children()


def test_visiting_a_tab_builds_it_once(app):
    app.switch_tab("Cleanup")
    widgets = app.frames["Cleanup"].winfo_children()
    assert widgets
    app.switch_tab("Debloat")
    app.switch_tab("Cleanup")
    assert app.frames["Cleanup"].winfo_children() == widgets


def test_idle_builder_finishes_every_page(app):
    for _ in gui.TAB_NAMES:
        app._idle_build()
    assert app._built == set(gui.TAB_NAMES)


def test_theme_and_language_work_with_pending_pages(app):
    app.apply_theme("Ocean")
    app._rebuild_ui("de", "Cleanup")
    app.apply_theme("Light")                      # must not touch widgets of the destroyed pages
    app.switch_tab("Theme")
    assert app.theme_list.get("glass") is not None


def test_startup_auto_builds_the_settings_page(app, monkeypatch):
    monkeypatch.setattr(app, "run_bg", lambda work, done=None: None)
    app._startup_auto()
    assert "Settings" in app._built
