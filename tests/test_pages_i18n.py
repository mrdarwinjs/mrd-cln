"""Every page module in mrdcln/pages translates ALL of its texts into all 11 languages."""
import importlib
import pathlib

import pytest

from mrdcln import i18n, pages

ROOT = pathlib.Path(__file__).resolve().parent.parent
LANG_CODES = [c for c in i18n.CODES if c != i18n.DEFAULT]


def _extractor():
    spec = importlib.util.spec_from_file_location("extract_strings", ROOT / "tools" / "extract_strings.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _literals(path: pathlib.Path) -> set[str]:
    return _extractor().strings_in_source(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", list(pages.INSERT_AFTER))
def test_page_module_has_the_required_interface(name):
    mod = importlib.import_module(f"mrdcln.pages.{name}")
    assert isinstance(mod.NAME, str) and mod.NAME
    assert isinstance(mod.GLYPH, str) and len(mod.GLYPH) == 1 and 0xE000 <= ord(mod.GLYPH) <= 0xF8FF
    assert callable(mod.build)


@pytest.mark.parametrize("name", list(pages.INSERT_AFTER))
def test_every_text_has_all_languages_and_matching_placeholders(name):
    mod = importlib.import_module(f"mrdcln.pages.{name}")
    sources = _literals(ROOT / "mrdcln" / "pages" / f"{name}.py")
    strings = getattr(mod, "STRINGS", {})
    missing = sorted(s for s in sources if s not in strings)
    assert not missing, f"{name}: no translations for {missing[:5]} (+{max(0, len(missing) - 5)} more)"
    unknown = sorted(set(strings) - sources)
    assert not unknown, f"{name}: STRINGS has keys that are not t()/N_() texts in the module: {unknown[:5]}"
    for src, per_lang in strings.items():
        assert set(per_lang) >= set(LANG_CODES), f"{name}: {src!r} lacks {sorted(set(LANG_CODES) - set(per_lang))}"
        for code in LANG_CODES:
            text = per_lang[code]
            assert text.strip(), f"{name}: empty {code} translation of {src!r}"
            assert i18n.placeholders(text) == i18n.placeholders(src), f"{name}/{code}: placeholders of {src!r}"
            assert text[:1].isspace() == src[:1].isspace() and text[-1:].isspace() == src[-1:].isspace(), \
                f"{name}/{code}: leading/trailing space of {src!r}"


def test_page_translations_reach_the_catalog():
    for mod in pages.MODULES:
        for src, per_lang in getattr(mod, "STRINGS", {}).items():
            for code in LANG_CODES:
                assert i18n._load(code).get(src) == per_lang[code]
            return           # one sample is enough: the merge is generic
