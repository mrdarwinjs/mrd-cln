"""Interface language: t() behavior, the language list, catalogs and the Settings picker."""
import importlib.util
import json
import pkgutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from mrdcln import i18n

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def english_after():
    yield
    i18n.set_language("en")


def _fake_catalog(monkeypatch, catalogs: dict):
    monkeypatch.setattr(i18n, "_load", lambda code: dict(catalogs.get(code, {})))


# ------------------------------------------------------------------ t()
def test_t_falls_back_to_english_and_formats():
    i18n.set_language("en")
    assert i18n.t("Scan") == "Scan"
    assert i18n.t("{n} updates found.", n=3) == "3 updates found."
    assert i18n.t("literal {braces} stay without kwargs") == "literal {braces} stay without kwargs"
    assert i18n.N_("Cleanup") == "Cleanup"


def test_set_language_uses_catalog_and_unknown_key_falls_back(monkeypatch):
    _fake_catalog(monkeypatch, {"de": {"Scan": "Scannen", "{n} updates found.": "{n} Updates gefunden."}})
    assert i18n.set_language("de") == "de" and i18n.current() == "de"
    assert i18n.t("Scan") == "Scannen"
    assert i18n.t("{n} updates found.", n=2) == "2 Updates gefunden."
    assert i18n.t("Not translated yet") == "Not translated yet"
    assert i18n.set_language("xx") == "en" and i18n.t("Scan") == "Scan"      # unknown code -> English


def test_broken_translation_never_breaks_the_screen(monkeypatch):
    _fake_catalog(monkeypatch, {"fr": {"{n} files": "{nombre} fichiers", "100%": "{"}})
    i18n.set_language("fr")
    assert i18n.t("{n} files", n=4) == "4 files"          # translator broke the placeholder: English is used


def test_missing_or_bad_catalog_is_english(monkeypatch):
    i18n.set_language("pl")                               # no pl.py yet in phase 1, or a valid one later
    assert i18n.t("zzz not a real source string") == "zzz not a real source string"
    real = i18n._load
    def boom(name):
        raise ImportError(name)
    monkeypatch.setattr(i18n, "importlib", SimpleNamespace(import_module=boom))
    broken = real("de")
    from mrdcln import pages
    page_keys = {k for m in pages.MODULES for k in getattr(m, "STRINGS", {})}
    assert set(broken) <= page_keys                              # the main catalog is gone: English fallback
    assert broken.get("Dashboard") == "Übersicht"               # pages carry their own translations, still there


# ------------------------------------------------------------------ the language list
def test_language_list_order_and_uniqueness():
    codes = [c for c, _, _ in i18n.LANGS]
    assert len(codes) == len(set(codes)) == 12
    assert codes[0] == "tr" and codes[1] == "en"          # Turkish first, then English, then 10 more
    assert set(codes) >= {"de", "fr", "es", "pt", "it", "ru", "ja", "zh", "ko", "pl"}
    assert all(eng and native for _, eng, native in i18n.LANGS)
    assert i18n.DEFAULT == "en"
    assert i18n.lang_name("tr").startswith("Türkçe") and i18n.lang_name("en") == "English"


# ------------------------------------------------------------------ catalogs and template
def _catalog_modules():
    import mrdcln.locales as pkg
    return [m.name for m in pkgutil.iter_modules(pkg.__path__) if not m.name.startswith("_")]


def test_every_catalog_is_a_known_language_with_matching_placeholders():
    for name in _catalog_modules():
        assert name in i18n.CODES, f"locales/{name}.py is not in i18n.LANGS"
        strings = i18n._load(name)
        for src, tr in strings.items():
            assert i18n.placeholders(src) == i18n.placeholders(tr), f"{name}: placeholders differ for {src!r}"


def _extractor():
    spec = importlib.util.spec_from_file_location("extract_strings", ROOT / "tools" / "extract_strings.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_template_is_up_to_date_and_catalog_keys_exist_in_it():
    mod = _extractor()
    template = json.loads((ROOT / "mrdcln" / "locales" / "_template.json").read_text(encoding="utf-8"))
    assert template == mod.extract(), "run: python tools/extract_strings.py"
    assert len(template) > 200 and "Scan" in template
    for name in _catalog_modules():
        unknown = set(i18n._load(name)) - set(template)
        assert not unknown, f"{name}: keys that are not source strings: {sorted(unknown)[:3]}"


def test_extractor_finds_t_and_n_calls_only_with_literals():
    mod = _extractor()
    found = mod.strings_in_source('t("A")\nN_("B")\nt(x)\nt("C {n}", n=1)\nother("D")\nt("  ")\n')
    assert found == {"A", "B", "C {n}"}


# ------------------------------------------------------------------ Settings page picker
@pytest.fixture
def make_app(monkeypatch):
    try:
        import customtkinter  # noqa: F401
        from mrdcln import glass, gui, maintenance
    except Exception as exc:
        pytest.skip(f"customtkinter not available: {exc}")
    monkeypatch.setattr(maintenance, "task_exists", lambda: False)
    monkeypatch.setattr(glass, "enable", lambda w, *a: False)
    monkeypatch.setattr(glass, "disable", lambda w: None)
    monkeypatch.setattr(glass, "dark_titlebar", lambda *a: None)
    apps = []

    def make():
        try:
            a = gui.App(dry_run=True)
        except Exception as exc:
            if "display" in str(exc).lower():
                pytest.skip("no display")
            raise
        a.withdraw()
        a.update()
        apps.append(a)
        return a
    yield make
    for a in apps:
        a.destroy()


def test_settings_page_has_language_picker_turkish_first_and_saves(make_app):
    app = make_app()
    app.switch_tab("Settings")
    app.update()
    values = list(app.lang_menu.cget("values"))
    assert len(values) == 12 and values[0].startswith("Türkçe") and values[1] == "English"
    assert app.lang_menu.get() == "English"                              # default
    assert app.lang_icon.cget("text") == app.LANG_GLYPH
    app._on_language(app.lang_names["tr"])
    assert app.settings["language"] == "tr"
    saved = json.loads(app.settings.path.read_text(encoding="utf-8"))
    assert saved["language"] == "tr"                                     # saved right away


def test_app_starts_in_the_saved_language_with_english_keys(make_app, monkeypatch):
    from mrdcln import paths
    _fake_catalog(monkeypatch, {"tr": {"Settings": "Ayarlar", "Cleanup": "Temizlik", "Scan": "Tara"}})
    (paths.data_dir()).mkdir(parents=True, exist_ok=True)
    (paths.data_dir() / "settings.json").write_text(json.dumps({"language": "tr"}), encoding="utf-8")
    app = make_app()
    assert i18n.current() == "tr"
    row, icon, label = app.nav["Settings"]                               # internal keys stay English
    assert label.cget("text") == "Ayarlar" and app.nav["Cleanup"][2].cget("text") == "Temizlik"
    assert "Settings" in app.frames
    assert app.lang_menu.get().startswith("Türkçe")
    assert app.clean_btn_scan.cget("text") == "Tara"


def test_default_english_texts_are_unchanged(make_app):
    app = make_app()
    assert i18n.current() == "en"
    assert app.nav["Settings"][2].cget("text") == "Settings"
    assert app.clean_btn_scan.cget("text") == "Scan"


def test_placeholder_may_be_called_text():
    """The first parameter is positional-only, so {text} (and {self}-like names) work as placeholders."""
    assert i18n.t("Updating: {text}", text="Git") == "Updating: Git"


def _spin(app, ms=400):
    import time
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.update()
        time.sleep(0.01)


def test_language_switches_live_without_restart_and_keeps_the_tab(make_app, monkeypatch):
    _fake_catalog(monkeypatch, {"tr": {"Settings": "Ayarlar", "Cleanup": "Temizlik", "Scan": "Tara"},
                                "de": {"Settings": "Einstellungen", "Cleanup": "Bereinigung", "Scan": "Scannen"}})
    app = make_app()
    app.switch_tab("Settings")
    app.update()
    app._on_language(app.lang_names["tr"])
    _spin(app)
    assert i18n.current() == "tr" and app.active_tab == "Settings"        # same page stays open
    assert app.nav["Settings"][2].cget("text") == "Ayarlar" and app.clean_btn_scan.cget("text") == "Tara"
    assert app.lang_menu.get().startswith("Türkçe")
    app._on_language(app.lang_names["de"])                               # and again, from the rebuilt page
    _spin(app)
    assert app.nav["Cleanup"][2].cget("text") == "Bereinigung" and app.clean_btn_scan.cget("text") == "Scannen"
    app._on_language(app.lang_names["en"])
    _spin(app)
    assert app.nav["Settings"][2].cget("text") == "Settings"
    assert app.settings["language"] == "en"


def test_language_switch_waits_while_a_task_runs(make_app, monkeypatch):
    _fake_catalog(monkeypatch, {"tr": {"Settings": "Ayarlar"}})
    app = make_app()
    app.switch_tab("Settings")
    app.busy = True
    app._on_language(app.lang_names["tr"])
    _spin(app, 200)
    app.busy = False
    assert app.settings["language"] == "tr"                              # saved for the next start
    assert i18n.current() == "en" and app.nav["Settings"][2].cget("text") == "Settings"   # UI untouched
