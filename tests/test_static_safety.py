"""Source audit: dangerous commands/patterns must not appear in the project."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted([*ROOT.joinpath("mrdcln").glob("*.py"), ROOT / "main.py", ROOT / "builder.py"])

FORBIDDEN = {
    r"shell\s*=\s*True": "shell=True (command injection risk)",
    r"\bbcdedit\b": "boot configuration",
    r"\btakeown\b": "taking ownership of system files",
    r"\bicacls\b": "changing system permissions",
    r"\bvssadmin\b": "deleting shadow copies/restore points",
    r"\bdiskpart\b": "disk partitioning",
    r"\bcipher\s+/w": "disk wiping",
    r"\bformat\s+[a-z]:": "disk formatting",
    r"reg(\.exe)?\s+(delete|add|import)": "registry write",
    r"Remove-Item": "PowerShell file deletion",
    r"\bdel\s+/[fsq]": "cmd bulk deletion",
    r"\b(rd|rmdir)\s+/s": "cmd folder deletion",
    r"winreg\.(SetValue|SetValueEx|CreateKey|CreateKeyEx|DeleteKey|DeleteKeyEx|DeleteValue)\b": "registry write",
    r"Disable-ComputerRestore": "disabling System Restore",
    r"Stop-Service|sc(\.exe)?\s+(stop|delete|config)": "stopping/deleting services",
    r'"-Sysprep"|"-ForceRemoveEdge"|"-SkipRegistryBackup"': "blocked Win11Debloat parameter",
}

DELETE_CALLS = re.compile(r"\b(os\.remove|os\.unlink|os\.rmdir|shutil\.rmtree|\.unlink\(|\.rmdir\()")
DELETE_ALLOWED = {"safety.py"}


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.name)
def test_no_dangerous_patterns(src):
    text = src.read_text(encoding="utf-8")
    hits = [f"{msg}: {m.group(0)!r}" for pat, msg in FORBIDDEN.items()
            for m in re.finditer(pat, text, flags=re.IGNORECASE)]
    assert not hits, f"{src.name}: " + "; ".join(hits)


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.name)
def test_file_deletion_only_through_safety_module(src):
    if src.name in DELETE_ALLOWED:
        return
    lines = src.read_text(encoding="utf-8").splitlines()
    bad = []
    for i, line in enumerate(lines):
        if DELETE_CALLS.search(line) and not line.lstrip().startswith("#"):
            context = "\n".join(lines[max(0, i - 4):i])
            if "safety-reviewed" not in context:
                bad.append(f"line {i + 1}: {line.strip()}")
    assert not bad, f"{src.name} deletes outside the safety module: {bad}"


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.name)
def test_processes_only_via_system_module(src):
    if src.name in ("system.py", "builder.py"):
        return
    text = src.read_text(encoding="utf-8")
    calls = re.findall(r"subprocess\.(Popen|run|call|check_output)\(", text)
    if src.name == "main.py":
        # only the pip install for a missing customtkinter
        assert calls == [] and text.count("subprocess.check_call(") == 1
    else:
        assert calls == [], f"{src.name} starts processes directly"


def test_vendor_not_imported_or_modified_by_code():
    """Code never writes to vendor/Win11Debloat files (only reads/copies them)."""
    for src in SOURCES:
        text = src.read_text(encoding="utf-8")
        for m in re.finditer(r"VENDOR_DIR[^\n]*\.(write_text|write_bytes|open\([^)]*['\"]w)", text):
            pytest.fail(f"{src.name} writes to the vendor folder: {m.group(0)}")
