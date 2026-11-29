"""Language catalogs: one module per language code (tr.py, de.py, ...), each exposing
`STRINGS = {"English source text": "translation", ...}`.

The list of source strings to translate is generated into _template.json by
tools/extract_strings.py. Placeholders such as {n} or {name} must be kept as they are.
"""
