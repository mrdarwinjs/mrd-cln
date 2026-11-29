"""CanvasList scrollbar: hidden when the content fits, shown when it overflows."""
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
    # the canvas needs a real size, so the window is mapped but fully transparent
    a.attributes("-alpha", 0.0)
    a.deiconify()
    a.update()
    yield a
    a.destroy()


def _settle(app, lst):
    """Lets geometry and pending <Configure>/render callbacks run."""
    for _ in range(3):
        app.update()
        lst.canvas.update_idletasks()


def test_scrollbar_hidden_when_content_fits(app):
    from mrdcln.widgets import Item
    app.switch_tab("Speed up")
    lst = app.sugg_list
    lst.set_items([Item("hint", "text", "Click «Analyze» to see suggestions.", tone="muted")])
    _settle(app, lst)
    assert lst._scroll_visible is False
    assert not lst.scroll.winfo_ismapped()


def test_scrollbar_shown_when_content_overflows(app):
    from mrdcln.widgets import Item
    app.switch_tab("Speed up")
    lst = app.sugg_list
    lst.set_items([Item(f"k{i}", "check", f"row {i}") for i in range(60)])
    _settle(app, lst)
    assert lst._scroll_visible is True
    assert lst.scroll.winfo_ismapped()


def test_scrollbar_hides_again_after_items_shrink(app):
    from mrdcln.widgets import Item
    app.switch_tab("Speed up")
    lst = app.sugg_list
    lst.set_items([Item(f"k{i}", "check", f"row {i}") for i in range(60)])
    _settle(app, lst)
    assert lst._scroll_visible is True
    lst.set_items([Item("only", "check", "single row")])
    _settle(app, lst)
    assert lst._scroll_visible is False
    assert not lst.scroll.winfo_ismapped()


def test_wheel_does_nothing_when_scrollbar_hidden(app):
    from mrdcln.widgets import Item

    class WheelEv:
        delta = -120

    app.switch_tab("Speed up")
    lst = app.sugg_list
    lst.set_items([Item("hint", "text", "short")])
    _settle(app, lst)
    assert lst._scroll_visible is False
    calls = []
    lst.canvas.yview_scroll = lambda *a, **k: calls.append(a)
    lst._on_wheel(WheelEv())
    assert calls == []


def test_render_does_not_loop_on_width_change(app):
    """Hiding the bar widens the canvas; the resulting <Configure> must settle."""
    from mrdcln.widgets import Item
    app.switch_tab("Speed up")
    lst = app.sugg_list
    lst.set_items([Item(f"k{i}", "check", f"row {i}") for i in range(60)])
    _settle(app, lst)
    lst.set_items([Item("only", "check", "single row")])
    _settle(app, lst)
    before = lst._scroll_visible
    for _ in range(3):
        lst.render()
        app.update()
    assert lst._scroll_visible == before
