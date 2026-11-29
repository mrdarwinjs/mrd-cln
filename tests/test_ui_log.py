"""Activity log panel: placeholder, first-write replacement and Clear action."""
import customtkinter as ctk
import pytest

from tests.test_gui import app  # noqa: F401  (shared fixture)

pytestmark = pytest.mark.gui

PLACEHOLDER = "Task output will appear here."


def _descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from _descendants(child)


def _text(box) -> str:
    return box.get("1.0", "end").strip()


def test_log_starts_with_placeholder(app):
    assert _text(app.clean_log) == PLACEHOLDER


def test_first_write_replaces_placeholder(app):
    app.clean_out("hello")
    app._drain_ui_queue()
    assert _text(app.clean_log) == "hello"


def test_clear_restores_placeholder(app):
    app.clean_out("hello")
    app.clean_out("world")
    app._drain_ui_queue()
    assert _text(app.clean_log) == "hello\nworld"

    buttons = [w for w in _descendants(app.clean_log.master) if isinstance(w, ctk.CTkButton)
               and w.cget("text") == "Clear"]
    assert len(buttons) == 1
    buttons[0].invoke()
    assert _text(app.clean_log) == PLACEHOLDER

    app.clean_out("again")
    app._drain_ui_queue()
    assert _text(app.clean_log) == "again"


def test_none_is_ignored(app):
    app.clean_out(None)
    app._drain_ui_queue()
    assert _text(app.clean_log) == PLACEHOLDER
