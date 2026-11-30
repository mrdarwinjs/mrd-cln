"""Checks a compiled backend: it answers over pipes and carries the untouched Win11Debloat copy.

    python tools/check_backend.py <folder with mrd-cln-backend.exe>

Only read-only requests are sent.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mrdcln.debloat import verify_vendor  # noqa: E402

REQUESTS = [("hello", {}), ("i18n", {"code": "tr"}), ("debloat.catalog", {}), ("clean.targets", {})]


def main(folder: str) -> int:
    base = Path(folder).resolve()
    exe = base / "mrd-cln-backend.exe"
    lines = "".join(json.dumps({"id": i, "method": m, "params": p}) + "\n" for i, (m, p) in enumerate(REQUESTS))
    done = subprocess.run([str(exe)], input=lines.encode("utf-8"), capture_output=True, timeout=180)
    answers = {a["id"]: a for a in (json.loads(x) for x in done.stdout.decode("utf-8").splitlines() if x.strip())}
    problems = []
    for i, (method, _) in enumerate(REQUESTS):
        answer = answers.get(i)
        if not answer or not answer.get("ok") or not answer.get("result"):
            problems.append(f"{method}: {answer.get('error') if answer else 'no answer'}")
    if not problems:
        if not answers[1]["result"]["strings"].get("Dashboard"):
            problems.append("i18n: the Turkish catalog is missing")
        if not answers[2]["result"]["apps"]:
            problems.append("debloat.catalog: no apps")
    differing = verify_vendor(base / "vendor" / "Win11Debloat", base / "vendor" / "Win11Debloat.manifest.json")
    if differing:
        problems.append(f"vendor copy differs in {len(differing)} files, e.g. {', '.join(differing[:5])}")
    if problems:
        print("\n".join(problems))
        print(done.stderr.decode("utf-8", "replace")[-2000:])
        return 1
    print(f"backend OK: {len(REQUESTS)} requests answered, vendor copy identical")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
