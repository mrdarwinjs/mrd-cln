"""Collects every translatable English source string and writes mrdcln/locales/_template.json.

    python tools/extract_strings.py

Sources:
  * every t("...") / N_("...") call with a literal first argument in mrdcln/*.py (ast, nothing is executed);
  * texts that live in data tables of other modules and are translated with t(variable) at display time:
    the cleanup targets (name, description) and the Difference category titles.

The output is a sorted JSON list; a translator copies it into mrdcln/locales/<code>.py as
`STRINGS = {"English source": "translation", ...}`, keeping {placeholders} unchanged.
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "mrdcln"
OUT = PKG / "locales" / "_template.json"
MARKERS = {"t", "N_"}


def strings_in_source(source: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MARKERS
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            if node.args[0].value.strip():
                found.add(node.args[0].value)
    return found


def data_table_strings() -> set[str]:
    """Texts from other modules' tables that gui.py translates through t(variable)."""
    sys.path.insert(0, str(ROOT))
    out: set[str] = set()
    try:
        from mrdcln import cleaner, difference
        for target in cleaner.TARGETS:
            out.update(s for s in (target.name, target.description) if s)
        out.update(difference.CATEGORY_TITLES.values())
    except Exception:
        pass
    return out


def extract() -> list[str]:
    found: set[str] = set()
    for path in sorted([*PKG.glob("*.py"), *(PKG / "pages").glob("*.py")]):
        found |= strings_in_source(path.read_text(encoding="utf-8"))
    found |= data_table_strings()
    return sorted(found, key=lambda s: (s.casefold(), s))


def main() -> int:
    strings = extract()
    OUT.write_text(json.dumps(strings, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(strings)} strings -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
