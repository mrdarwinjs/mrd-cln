"""Kaynak kod denetimi: tehlikeli komutlar/kaliplar projede bulunmamali."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted([*ROOT.joinpath("mrdcln").glob("*.py"), ROOT / "main.py", ROOT / "builder.py"])

FORBIDDEN = {
    r"shell\s*=\s*True": "shell=True (komut enjeksiyonu riski)",
    r"\bbcdedit\b": "önyükleme yapılandırması",
    r"\btakeown\b": "sistem dosyası sahipliği alma",
    r"\bicacls\b": "sistem izinlerini değiştirme",
    r"\bvssadmin\b": "gölge kopya/geri yükleme noktası silme",
    r"\bdiskpart\b": "disk bölümleme",
    r"\bcipher\s+/w": "disk silme",
    r"\bformat\s+[a-z]:": "disk biçimlendirme",
    r"reg(\.exe)?\s+(delete|add|import)": "kayıt defteri yazma",
    r"Remove-Item": "PowerShell dosya silme",
    r"\bdel\s+/[fsq]": "cmd toplu silme",
    r"\b(rd|rmdir)\s+/s": "cmd klasör silme",
    r"winreg\.(SetValue|SetValueEx|CreateKey|CreateKeyEx|DeleteKey|DeleteKeyEx|DeleteValue)\b": "kayıt defteri yazma",
    r"Disable-ComputerRestore": "sistem geri yüklemeyi kapatma",
    r"Stop-Service|sc(\.exe)?\s+(stop|delete|config)": "servis durdurma/silme",
    r'"-Sysprep"|"-ForceRemoveEdge"|"-SkipRegistryBackup"': "engellenmiş Win11Debloat parametresi",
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
                bad.append(f"satır {i + 1}: {line.strip()}")
    assert not bad, f"{src.name} safety modülü dışında silme yapıyor: {bad}"


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.name)
def test_processes_only_via_system_module(src):
    if src.name in ("system.py", "builder.py"):
        return
    text = src.read_text(encoding="utf-8")
    calls = re.findall(r"subprocess\.(Popen|run|call|check_output)\(", text)
    if src.name == "main.py":
        # yalnizca eksik customtkinter icin pip kurulumu
        assert calls == [] and text.count("subprocess.check_call(") == 1
    else:
        assert calls == [], f"{src.name} doğrudan süreç başlatıyor"


def test_vendor_not_imported_or_modified_by_code():
    """Kod, vendor/Win11Debloat dosyalarina yazmaz (sadece okur/kopyalar)."""
    for src in SOURCES:
        text = src.read_text(encoding="utf-8")
        for m in re.finditer(r"VENDOR_DIR[^\n]*\.(write_text|write_bytes|open\([^)]*['\"]w)", text):
            pytest.fail(f"{src.name} vendor klasörüne yazıyor: {m.group(0)}")
