"""Startup apps: READ-ONLY. Scanning (fake registry/folders), the on/off flag, helpers and the page."""
import pathlib
import time

import pytest

from mrdcln import startup_apps as sa

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = sa.APPROVED_BASE
FORBIDDEN = ("Set-ItemProperty", "Set-Service", "sc config", "winreg.Set", "CreateKey", "powershell", "New-Item")


class FakeReader:
    """values(hive, path) -> [(name, data, type)] from a dict {(hive, path): {name: (data, type)}}."""

    def __init__(self, data):
        self.data = data

    def values(self, hive, path):
        return [(n, d, t) for n, (d, t) in self.data.get((hive, path), {}).items()]


def _flag(enabled):
    return (bytes([2 if enabled else 3, 0, 0, 0]) + bytes(8), 3)


# ------------------------------------------------------------------ read-only guarantee
@pytest.mark.parametrize("rel", ["mrdcln/startup_apps.py", "mrdcln/pages/startup.py"])
def test_source_has_no_way_to_change_anything(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    hits = [w for w in FORBIDDEN if w.lower() in text.lower()]
    assert not hits, f"{rel} must stay read-only, found: {hits}"
    for name in ("write_flag", "set_enabled", "flag_bytes"):
        assert not hasattr(sa, name)


# ------------------------------------------------------------------ the flag
def test_parse_state_follows_task_manager_bytes():
    assert sa.parse_state(bytes([2]) + bytes(11)) is True
    assert sa.parse_state(bytes([6]) + bytes(11)) is True
    assert sa.parse_state(bytes([3]) + bytes(11)) is False
    assert sa.parse_state(bytes([7]) + bytes(11)) is False
    assert sa.parse_state(None) is True and sa.parse_state(b"") is True    # no value = enabled


# ------------------------------------------------------------------ helpers
def test_command_exe_variants():
    env = {"ProgramFiles": r"C:\Program Files"}
    assert sa.command_exe(r'"C:\Apps\a b\app.exe" --min', env) == r"C:\Apps\a b\app.exe"
    assert sa.command_exe(r"C:\Apps\app.exe -s", env) == r"C:\Apps\app.exe"
    assert sa.command_exe(r'"%ProgramFiles%\X\x.exe"', env) == r"C:\Program Files\X\x.exe"
    assert sa.command_exe("", env) == "" and sa.command_exe('"unterminated', env) == ""


def _lnk(target: str) -> bytes:
    base = target.encode("latin-1") + b"\x00"
    info = bytearray(28) + base + b"\x00"
    info[0:4] = len(info).to_bytes(4, "little")
    info[4:8] = (28).to_bytes(4, "little")
    info[8:12] = (1).to_bytes(4, "little")               # VolumeIDAndLocalBasePath
    info[16:20] = (28).to_bytes(4, "little")             # local base path offset
    info[24:28] = (28 + len(base)).to_bytes(4, "little")  # (empty) common path suffix
    head = bytearray(0x4C)
    head[0:4] = b"L\x00\x00\x00"
    head[0x14:0x18] = (2).to_bytes(4, "little")           # HasLinkInfo only
    return bytes(head) + bytes(info)


def test_lnk_target_reads_the_local_path(tmp_path):
    f = tmp_path / "App.lnk"
    f.write_bytes(_lnk(r"C:\Apps\x.exe"))
    assert sa.lnk_target(str(f)) == r"C:\Apps\x.exe"
    (tmp_path / "bad.lnk").write_bytes(b"not a shortcut")
    assert sa.lnk_target(str(tmp_path / "bad.lnk")) == ""
    assert sa.lnk_target(str(tmp_path / "missing.lnk")) == ""


def test_publisher_of_a_real_system_file():
    import os
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "notepad.exe")
    if not os.path.isfile(exe):
        pytest.skip("no notepad.exe")
    assert "Microsoft" in sa.publisher_of(exe)
    assert sa.publisher_of(r"C:\definitely\missing.exe") == ""


# ------------------------------------------------------------------ scan
def test_scan_lists_run_keys_and_folders_with_states(tmp_path):
    user_dir, common_dir = tmp_path / "user", tmp_path / "common"
    user_dir.mkdir()
    common_dir.mkdir()
    (user_dir / "Tool.lnk").write_bytes(_lnk(r"C:\Tool\tool.exe"))
    (user_dir / "desktop.ini").write_text("x")
    (common_dir / "run.bat").write_text("echo")
    reader = FakeReader({
        ("HKCU", RUN): {"Alpha": (r'"C:\A\alpha.exe" -x', 1), "Skip": (b"bin", 3), "Empty": ("", 1)},
        ("HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"): {"Beta": (r"C:\B\beta.exe", 2)},
        ("HKLM", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"): {"Gamma": (r"C:\G\g.exe", 1)},
        ("HKCU", APPROVED + r"\Run"): {"alpha": _flag(False)},                      # name match is case-insensitive
        ("HKLM", APPROVED + r"\Run32"): {"Gamma": _flag(True)},
        ("HKCU", APPROVED + r"\StartupFolder"): {"Tool.lnk": _flag(False)},
    })
    items = sa.scan(reader, {"folder_user": str(user_dir), "folder_common": str(common_dir)})
    by = {i.name: i for i in items}
    assert set(by) == {"Alpha", "Beta", "Gamma", "Tool", "run"}                     # binary/empty values and desktop.ini skipped
    assert [i.name for i in items] == sorted(by, key=str.casefold)
    assert by["Alpha"].enabled is False and by["Beta"].enabled is True and by["Gamma"].enabled is True
    assert by["Alpha"].exe == r"C:\A\alpha.exe" and by["Alpha"].scope == "user" and by["Beta"].scope == "machine"
    assert by["Gamma"].location == "hklm_run32" and by["Gamma"].approved_path.endswith(r"\Run32")
    assert by["Tool"].enabled is False and by["Tool"].command == r"C:\Tool\tool.exe"
    assert by["run"].location == "folder_common" and by["run"].scope == "machine"


def test_scan_survives_a_broken_reader_and_missing_keys():
    class Boom:
        def values(self, hive, path):
            raise OSError("denied")
    assert sa.scan(Boom(), {}) == []
    assert sa.scan(FakeReader({}), {}) == []


def test_scan_changes_nothing(tmp_path):
    """A scan only reads: the fake reader has no write method at all and the folders stay as they were."""
    folder = tmp_path / "s"
    folder.mkdir()
    (folder / "a.lnk").write_bytes(_lnk(r"C:\x.exe"))
    before = sorted(p.name for p in folder.iterdir())
    sa.scan(FakeReader({}), {"folder_user": str(folder)})
    assert sorted(p.name for p in folder.iterdir()) == before


# ------------------------------------------------------------------ the page
@pytest.fixture
def app(monkeypatch):
    try:
        import customtkinter  # noqa: F401
        from mrdcln import glass, gui, maintenance
    except Exception as exc:
        pytest.skip(f"customtkinter not available: {exc}")
    monkeypatch.setattr(maintenance, "task_exists", lambda: False)
    monkeypatch.setattr(glass, "enable", lambda w, *a: False)
    monkeypatch.setattr(glass, "disable", lambda w: None)
    monkeypatch.setattr(glass, "dark_titlebar", lambda *a: None)
    try:
        a = gui.App(dry_run=True)
    except Exception as exc:
        if "display" in str(exc).lower():
            pytest.skip("no display")
        raise
    a.withdraw()
    a.update()
    yield a
    a.destroy()


def _wait_idle(app, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.update()
        if not app.busy and app._ui_queue.empty():
            app.update()
            return
        time.sleep(0.02)
    raise TimeoutError("background job did not finish")


def _fake_items():
    return [sa.StartupItem("hkcu_run|Alpha", "Alpha", r"C:\A\alpha.exe", "hkcu_run", "user", "HKCU",
                           APPROVED + r"\Run", "Alpha", True, r"C:\A\alpha.exe", "Acme Inc."),
            sa.StartupItem("hklm_run|Beta", "Beta", r"C:\B\beta.exe", "hklm_run", "machine", "HKLM",
                           APPROVED + r"\Run", "Beta", False, r"C:\B\beta.exe")]


@pytest.fixture
def page(app, monkeypatch):
    from mrdcln import icons
    monkeypatch.setattr(sa, "scan", lambda *a, **k: _fake_items())
    monkeypatch.setattr(sa, "fill_publishers", lambda items: None)
    monkeypatch.setattr(icons, "png_for", lambda spec, size=24: None)
    app.switch_tab("Startup")
    app.update()
    return app._startup_page


@pytest.mark.gui
def test_page_lists_entries_with_state_and_summary_and_no_switches(page, app):
    page.scan()
    _wait_idle(app)
    rows = {i.key: i for i in page.list.items}
    assert {"hkcu_run|Alpha", "hklm_run|Beta", "hint"} <= set(rows)
    assert all(i.kind == "text" for i in page.list.items)                     # nothing clickable: no switches, no buttons
    alpha, beta = rows["hkcu_run|Alpha"], rows["hklm_run|Beta"]
    assert alpha.right == "On" and beta.right == "Off" and beta.tone == "muted"
    assert alpha.icon == ""                                                    # no icon found: placeholder tile
    assert "Acme Inc." in alpha.sub and "Run key (current user)" in alpha.sub
    assert "Task Manager" in rows["hint"].text
    assert page.count.cget("text") == "2" and page.title.cget("text") == "2 apps start with Windows"
    assert page.sub.cget("text") == "1 of them are turned off."
    app.update()                                                               # drawing icon tiles and right text must not fail
    texts = [page.list.canvas.itemcget(i, "text") for i in page.list.canvas.find_all()
             if page.list.canvas.type(i) == "text"]
    assert "On" in texts and "Off" in texts


@pytest.mark.gui
def test_clicking_a_row_does_nothing(page, app, monkeypatch):
    from types import SimpleNamespace
    page.scan()
    _wait_idle(app)
    app.update()
    y0, y1, it, _ = next(r for r in page.list.rows if r[2].key == "hkcu_run|Alpha")
    page.list._on_click(SimpleNamespace(x=40, y=(y0 + y1) // 2))
    assert it.checked is False and it.data["item"].enabled is True


@pytest.mark.gui
def test_open_task_manager_button(page, app, monkeypatch):
    from mrdcln import system
    opened = []
    monkeypatch.setattr(system, "open_target", lambda target: opened.append(target))
    page.open_taskmgr()
    assert opened == ["taskmgr.exe"]

    def boom(target):
        raise OSError("no such program")
    monkeypatch.setattr(system, "open_target", boom)
    page.open_taskmgr()
    _wait_idle(app)
    assert "[ERROR] Couldn't open Task Manager: no such program" in page.log_box.get("1.0", "end")


@pytest.mark.gui
def test_empty_scan_shows_a_friendly_state(page, app, monkeypatch):
    monkeypatch.setattr(sa, "scan", lambda *a, **k: [])
    page.scan()
    _wait_idle(app)
    assert page.title.cget("text") == "No startup apps found" and page.list.items[0].key == "none"
