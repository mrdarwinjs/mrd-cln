"""Interface language: English source strings -> per-language catalogs.

Every user-visible string in the code is written in English and passed through `t()`:

    t("Scan")                                   # plain text
    t("{n} updates found.", n=3)                # placeholders use {name}; translators keep them
    N_("Cleanup")                               # marks a string for translation without translating it yet
                                                # (module/class level constants, evaluated before the language is set)

A catalog is `mrdcln/locales/<code>.py` exposing `STRINGS: dict[str, str]` (English source -> translation).
Missing catalog, missing key or a broken translation always falls back to the English text.
"""
from __future__ import annotations

import importlib
import string

# (code, English name, native name). This is the order of the picker: Turkish first, then English.
LANGS: list[tuple[str, str, str]] = [
    ("tr", "Turkish", "Türkçe"),
    ("en", "English", "English"),
    ("de", "German", "Deutsch"),
    ("fr", "French", "Français"),
    ("es", "Spanish", "Español"),
    ("pt", "Portuguese", "Português"),
    ("it", "Italian", "Italiano"),
    ("ru", "Russian", "Русский"),
    ("ja", "Japanese", "日本語"),
    ("zh", "Chinese (Simplified)", "简体中文"),
    ("ko", "Korean", "한국어"),
    ("pl", "Polish", "Polski"),
]
DEFAULT = "en"
CODES = [c for c, _, _ in LANGS]

_active = DEFAULT
_catalog: dict[str, str] = {}


def _load(code: str) -> dict[str, str]:
    """The catalog for a language, or {} (English) when there is none or it is broken."""
    if code == DEFAULT or code not in CODES:
        return {}
    try:
        mod = importlib.import_module(f"{__package__}.locales.{code}")
        strings = getattr(mod, "STRINGS", {})
        out = {k: v for k, v in strings.items() if isinstance(k, str) and isinstance(v, str) and v}
    except Exception:
        out = {}
    out.update(_page_strings(code))
    return out


def _page_strings(code: str) -> dict[str, str]:
    """Translations that live next to a page (mrdcln/pages/<page>.py: STRINGS = {english: {code: text}})."""
    out: dict[str, str] = {}
    try:
        from . import pages
        for mod in pages.MODULES:
            for k, per_lang in getattr(mod, "STRINGS", {}).items():
                v = per_lang.get(code) if isinstance(per_lang, dict) else None
                if isinstance(k, str) and isinstance(v, str) and v:
                    out[k] = v
    except Exception:
        pass
    return out


def set_language(code: str) -> str:
    """Makes `code` the active language (unknown codes become English). Returns the code in effect."""
    global _active, _catalog
    code = code if code in CODES else DEFAULT
    _catalog = _load(code)
    _active = code
    return code


def current() -> str:
    return _active


def placeholders(text: str) -> set[str]:
    """The {names} used by a format string ('' for positional/empty fields is ignored)."""
    out: set[str] = set()
    try:
        for _lit, field, _spec, _conv in string.Formatter().parse(text):
            if field:
                out.add(field.split(".")[0].split("[")[0])
    except ValueError:
        pass
    return out


def t(text: str, /, **fmt) -> str:
    """Translates an English source string; with keyword arguments the result is formatted with them."""
    out = _catalog.get(text, text)
    if not fmt:
        return out
    try:
        return out.format(**fmt)
    except (KeyError, IndexError, ValueError):
        return text.format(**fmt)      # a broken translation must never break the screen


def N_(text: str, /) -> str:
    """Marks a string for extraction; translate it later with t() when it is shown."""
    return text


def lang_name(code: str) -> str:
    return next((f"{native}  ·  {eng}" if native != eng else native for c, eng, native in LANGS if c == code), code)


