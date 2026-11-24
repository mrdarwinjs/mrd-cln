"""Win11Debloat .reg dosyalarini SALT OKUNUR olarak kayit defteriyle karsilastirir.

Bir ozelligin zaten uygulanip uygulanmadigini anlamak icin kullanilir.
Bu modul kayit defterine asla yazmaz (yalnizca winreg.OpenKey/QueryValueEx).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_KEY_RE = re.compile(r"^\[(-?)(HKEY_[A-Z_]+)\\(.+)\]$")
_VAL_RE = re.compile(r'^"((?:[^"\\]|\\.)*)"=(.*)$')


@dataclass(frozen=True)
class RegValue:
    hive: str
    path: str
    name: str
    kind: str          # dword | sz | delete | other
    value: object


def read_reg_file(path: Path) -> str:
    raw = Path(path).read_bytes()
    for enc in ("utf-16", "utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def parse_reg(text: str) -> list[RegValue]:
    out: list[RegValue] = []
    hive = path = None
    deleted_key = False
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        m = _KEY_RE.match(line)
        if m:
            deleted_key = m.group(1) == "-"
            hive, path = m.group(2), m.group(3)
            if deleted_key:
                out.append(RegValue(hive, path, "", "delete", None))
            continue
        m = _VAL_RE.match(line)
        if not m or hive is None or deleted_key:
            continue
        name = m.group(1).replace('\\"', '"').replace("\\\\", "\\")
        data = m.group(2)
        if data == "-":
            out.append(RegValue(hive, path, name, "delete", None))
        elif data.lower().startswith("dword:"):
            out.append(RegValue(hive, path, name, "dword", int(data[6:], 16)))
        elif data.startswith('"') and data.endswith('"'):
            out.append(RegValue(hive, path, name, "sz", data[1:-1].replace('\\"', '"').replace("\\\\", "\\")))
        else:
            out.append(RegValue(hive, path, name, "other", data))
    return out


def _read_value(hive: str, path: str, name: str):
    import winreg

    hives = {"HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER, "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
             "HKEY_CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT, "HKEY_USERS": winreg.HKEY_USERS}
    h = hives.get(hive)
    if h is None:
        raise KeyError(hive)
    with winreg.OpenKey(h, path, 0, winreg.KEY_READ) as key:
        return winreg.QueryValueEx(key, name)[0]


def is_applied(reg_path: Path, reader=_read_value) -> Optional[bool]:
    """True: tum degerler eslesiyor, False: en az biri farkli, None: karsilastirilamadi."""
    try:
        values = parse_reg(read_reg_file(reg_path))
    except OSError:
        return None
    compared = 0
    for v in values:
        if v.kind not in ("dword", "sz", "delete") or not v.name:
            continue
        if v.hive == "HKEY_USERS":
            continue
        try:
            current = reader(v.hive, v.path, v.name)
            exists = True
        except (OSError, KeyError):
            current, exists = None, False
        compared += 1
        if v.kind == "delete":
            if exists:
                return False
        elif not exists or current != v.value:
            return False
    return True if compared else None
