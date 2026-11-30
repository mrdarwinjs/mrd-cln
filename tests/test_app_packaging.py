"""Packaging of the Tauri app: the compiled backend and how the sign-in task reaches it."""
import json
import os
import runpy
import sys

import builder
import main
from mrdcln import maintenance, system

BACKEND = r"C:\Program Files\mrd cleaner\backend\mrd-cln-backend.exe"


def test_task_in_the_packaged_app_starts_the_backend_with_auto(monkeypatch):
    monkeypatch.setattr(system, "is_compiled", lambda: True)
    monkeypatch.setattr(sys, "argv", [BACKEND])
    assert maintenance.launch_command() == [os.path.abspath(BACKEND), "--auto"]


def test_the_backend_entry_point_handles_auto(monkeypatch):
    seen = []
    monkeypatch.setattr(main, "run_auto", lambda dry: seen.append(dry) or 0)
    monkeypatch.setattr(sys, "argv", [BACKEND, "--auto", "--dry-run"])
    try:
        runpy.run_path(os.path.join(builder.ROOT, "bridge_main.py"), run_name="__main__")
    except SystemExit as stop:
        assert stop.code == 0
    assert seen == [True]


def test_builder_bundles_the_backend_with_the_vendor_copy():
    cmd = builder.backend_cmd()
    assert "--include-raw-dir=vendor=vendor" in cmd and cmd[-1] == "bridge_main.py"
    with open(os.path.join(builder.APP_DIR, "src-tauri", "tauri.bundle.conf.json"), encoding="utf-8") as fh:
        assert json.load(fh)["bundle"]["resources"] == {"backend/": "backend/"}
    assert "--include-raw-dir=vendor=vendor" in builder.nuitka_cmd()          # the onefile EXE too
    with open(os.path.join(builder.APP_DIR, "src-tauri", "tauri.conf.json"), encoding="utf-8") as fh:
        bundle = json.load(fh)["bundle"]
    assert bundle["windows"]["nsis"]["installMode"] == "perMachine"       # admin-only folder for the elevated task
    assert "resources" not in bundle                                      # dev builds work without a compiled backend
