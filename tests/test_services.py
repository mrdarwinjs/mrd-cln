"""Services: READ-ONLY. Parsing, listing (fake registry), the well-known explanations and the page."""
import pathlib
import time

import pytest

from mrdcln import services_mgr as sm
from mrdcln import system

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORBIDDEN = ("Set-ItemProperty", "Set-Service", "sc config", "winreg.Set", "CreateKey", "powershell", "New-Item")

SC_OUT = """
SERVICE_NAME: DiagTrack
DISPLAY_NAME: Connected User Experiences and Telemetry
        TYPE               : 20  WIN32_SHARE_PROCESS
        STATE              : 4  RUNNING
                                (STOPPABLE, NOT_PAUSABLE, ACCEPTS_PRESHUTDOWN)
        WIN32_EXIT_CODE    : 0  (0x0)

SERVICE_NAME: Fax
DISPLAY_NAME: Fax
        TYPE               : 10  WIN32_OWN_PROCESS
        STATE              : 1  STOPPED
        WIN32_EXIT_CODE    : 1077  (0x435)
"""


class FakeReg:
    """list_subkeys / read_value for HKLM\\SYSTEM\\CurrentControlSet\\Services."""

    def __init__(self, services):
        self.services = services

    def list_subkeys(self, hive, path):
        return list(self.services)

    def read_value(self, hive, path, name):
        svc = path.rsplit("\\", 1)[1]
        return self.services[svc][name]


def _svc(name, **kw):
    return sm.Service(name, kw.pop("display", name), start=kw.pop("start", 2), **kw)


# ------------------------------------------------------------------ read-only guarantee
@pytest.mark.parametrize("rel", ["mrdcln/services_mgr.py", "mrdcln/pages/services.py"])
def test_source_has_no_way_to_change_anything(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    hits = [w for w in FORBIDDEN if w.lower() in text.lower()]
    assert not hits, f"{rel} must stay read-only, found: {hits}"
    for name in ("change_start_type", "restore_original", "save_backup", "load_backup", "CURATED"):
        assert not hasattr(sm, name)


# ------------------------------------------------------------------ reading
def test_parse_sc_query():
    assert sm.parse_sc_query(SC_OUT) == {"DiagTrack": "RUNNING", "Fax": "STOPPED"}
    assert sm.parse_sc_query("") == {}


def test_list_services_filters_drivers_and_user_instances_and_sorts():
    reg = FakeReg({
        "Zed": {"Type": 0x10, "Start": 2, "DisplayName": "Zed Helper", "ImagePath": r'"C:\Program Files\Zed\zed.exe"'},
        "Alpha": {"Type": 0x20, "Start": 3, "DisplayName": "alpha svc", "Description": "does things",
                  "ImagePath": r"C:\Windows\system32\svchost.exe -k netsvcs"},
        "Late": {"Type": 0x10, "Start": 2, "DelayedAutostart": 1, "DisplayName": "Late one", "ImagePath": ""},
        "SomeDriver": {"Type": 1, "Start": 3, "DisplayName": "driver"},
        "UserSvc_1a2b": {"Type": 0x50, "Start": 3, "DisplayName": "per-user copy"},
        "Broken": {"Start": 2},                                   # no Type: skipped
    })
    runner = lambda cmd, timeout=None: system.CommandResult(0, SC_OUT)
    out = sm.list_services(reg, runner)
    assert [s.name for s in out] == ["Alpha", "Late", "Zed"]       # by display name, case-insensitive
    by = {s.name: s for s in out}
    assert by["Alpha"].start_id == "demand" and by["Alpha"].description == "does things"
    assert by["Late"].start_id == "auto_delayed" and by["Zed"].start_id == "auto"
    assert by["Zed"].third_party is True and by["Alpha"].third_party is False
    assert sm.list_services(FakeReg({}), runner) == []


def test_list_services_only_runs_the_read_only_query():
    seen = []

    def runner(cmd, timeout=None):
        seen.append(cmd)
        return system.CommandResult(0, SC_OUT)
    sm.list_services(FakeReg({"A": {"Type": 0x10, "Start": 2}}), runner)
    assert seen == [["sc", "query", "type=", "service", "state=", "all"]]


def test_list_services_keeps_going_when_sc_fails():
    def boom(cmd, timeout=None):
        raise OSError("no sc")
    out = sm.list_services(FakeReg({"A": {"Type": 0x10, "Start": 2}}), boom)
    assert [s.name for s in out] == ["A"] and out[0].state == ""


def test_third_party_detection():
    assert not _svc("a", image_path=r"C:\WINDOWS\System32\svchost.exe -k x").third_party
    assert not _svc("a", image_path=r"\SystemRoot\System32\smss.exe").third_party
    assert not _svc("a", image_path=r"system32\svchost.exe").third_party
    assert _svc("a", image_path=r'"C:\Program Files\Vendor\svc.exe" /service').third_party
    assert not _svc("a", image_path="").third_party


# ------------------------------------------------------------------ the explanations
def test_every_well_known_service_has_a_sentence_and_translation():
    from mrdcln.pages import services as page
    assert set(page.EXPLAIN) == set(sm.KNOWN)
    for text in page.EXPLAIN.values():
        assert text in page.STRINGS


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


def _services():
    return [_svc("DiagTrack", display="Telemetry", start=2, state="RUNNING",
                 image_path=r"C:\Windows\system32\svchost.exe"),
            _svc("Fax", display="Fax", start=4, state="STOPPED"),
            _svc("VendorSvc", display="Vendor helper", start=2, state="RUNNING",
                 image_path=r'"C:\Program Files\Vendor\v.exe"', description="Keeps things updated"),
            _svc("WinOwn", display="Windows thing", start=3, image_path=r"C:\Windows\system32\x.exe")]


@pytest.fixture
def page(app, monkeypatch):
    monkeypatch.setattr(sm, "list_services", lambda *a, **k: _services())
    app.switch_tab("Services")
    app.update()
    return app._services_page


def _rows(page):
    return {i.key: i for i in page.list.items}


@pytest.mark.gui
def test_page_shows_known_and_other_services_as_plain_information(page, app):
    page.scan()
    _wait_idle(app)
    rows = _rows(page)
    assert {"svc:DiagTrack", "svc:Fax", "other:VendorSvc"} <= set(rows)
    assert "other:WinOwn" not in rows                                         # Windows' own: hidden by default
    assert all(i.kind in ("text", "header", "toggle") for i in page.list.items)    # no action buttons anywhere
    assert all(not i.action for i in page.list.items)
    diag = rows["svc:DiagTrack"]
    assert "Sends usage" in diag.sub and "DiagTrack" in diag.sub and "Automatic · running" in diag.sub
    assert "Disabled · stopped" in rows["svc:Fax"].sub
    assert "Automatic · running" in rows["other:VendorSvc"].sub and "Keeps things updated" in rows["other:VendorSvc"].sub
    assert page.count.cget("text") == "4" and page.title.cget("text") == "4 services in total"
    assert page.sub.cget("text") == "1 added by other software  ·  2 running"
    app.update()


@pytest.mark.gui
def test_show_all_toggle_adds_windows_services(page, app):
    page.scan()
    _wait_idle(app)
    page._toggle_all(page.list.get("showall"), True)
    assert "other:WinOwn" in _rows(page) and "other:VendorSvc" in _rows(page)
    assert page.list.get("showall").checked is True


@pytest.mark.gui
def test_open_services_console_button(page, app, monkeypatch):
    opened = []
    monkeypatch.setattr(system, "open_target", lambda target: opened.append(target))
    page.open_console()
    assert opened == ["services.msc"]

    def boom(target):
        raise OSError("blocked")
    monkeypatch.setattr(system, "open_target", boom)
    page.open_console()
    _wait_idle(app)
    assert "[ERROR] Couldn't open the Services console: blocked" in page.log_box.get("1.0", "end")


@pytest.mark.gui
def test_unreadable_service_list_shows_a_warning(page, app, monkeypatch):
    monkeypatch.setattr(sm, "list_services", lambda *a, **k: [])
    page.scan()
    _wait_idle(app)
    assert page.title.cget("text") == "No services found" and page.list.items[0].tone == "warn"
