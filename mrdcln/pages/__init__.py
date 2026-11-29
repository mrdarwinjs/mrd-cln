"""Extra pages of the app, one module each.

A page module exposes:
    NAME     English tab name, marked with N_() (also the internal key: switch_tab / frames / nav)
    GLYPH    Segoe Fluent Icons character shown in the sidebar and the page header
    build(app, frame)   builds the page into `frame` (a grid column 0 frame; use app.page_header(...),
                        app.card(...), app.label(...), app.button(...), app.make_list(...), app.make_log(...),
                        app.run_bg(work, done) for background work, app.ui(fn, ...) for UI updates from threads)
    STRINGS  optional translations of the page's own texts: {english: {code: text}} for the 11 languages
             (tr de fr es pt it ru pl ja zh ko). i18n merges them, so no shared locale file is touched.

Where a page sits in the sidebar is set in INSERT_AFTER (None = first).
"""
from __future__ import annotations

import importlib

# module name -> the tab it goes after (by English tab name); None = at the top
INSERT_AFTER: dict[str, str | None] = {
    "dashboard": None,
    "startup": "Speed up",
    "diskusage": "Startup",
    "services": "Debloat",
    "restore": "Repair",
}

MODULES: list = []
for _name in INSERT_AFTER:
    try:
        MODULES.append(importlib.import_module(f"{__name__}.{_name}"))
    except Exception as _exc:   # a broken page must never stop the app from starting
        print(f"[pages] {_name} could not be loaded: {_exc}")


def merge_tabs(base: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The base tab list with every page module inserted at its place."""
    tabs = list(base)
    for mod in MODULES:
        after = INSERT_AFTER.get(mod.__name__.rsplit(".", 1)[-1])
        entry = (mod.NAME, mod.GLYPH)
        if after is None:
            tabs.insert(0, entry)
        else:
            idx = next((i for i, (n, _) in enumerate(tabs) if n == after), len(tabs) - 1)
            tabs.insert(idx + 1, entry)
    return tabs
