"""vendor/Win11Debloat icin SHA-256 manifest uretir / dogrular.

Kullanim:
    python tools/vendor_manifest.py write <upstream_commit>   # manifest yaz
    python tools/vendor_manifest.py check                     # dogrula
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor" / "Win11Debloat"
MANIFEST = ROOT / "vendor" / "Win11Debloat.manifest.json"
UPSTREAM = "https://github.com/Raphire/Win11Debloat.git"


def file_hashes(base: Path) -> dict:
    out = {}
    for p in sorted(base.rglob("*")):
        if p.is_file():
            out[p.relative_to(base).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def write(commit: str) -> None:
    data = {"upstream": UPSTREAM, "commit": commit, "files": file_hashes(VENDOR)}
    MANIFEST.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"{len(data['files'])} dosya yazildi -> {MANIFEST}")


def check() -> int:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    current = file_hashes(VENDOR)
    bad = sorted(k for k in set(data["files"]) | set(current) if data["files"].get(k) != current.get(k))
    for k in bad:
        print("FARKLI:", k)
    print("OK" if not bad else f"{len(bad)} dosya farkli")
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "write":
        write(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "check":
        sys.exit(check())
    else:
        print(__doc__)
        sys.exit(2)
