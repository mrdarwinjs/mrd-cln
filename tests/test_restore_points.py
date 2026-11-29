"""Restore page: listing/creating restore points (restore_points) and the page that shows them."""
import json
import re
import time
from datetime import datetime
from pathlib import Path

import pytest

from mrdcln import restore_points as rp
from mrdcln import system

ROOT = Path(__file__).resolve().parent.parent


class _Run:
    """system.run replacement: records the commands, returns a canned output."""

    def __init__(self, stdout, returncode=0):
        self.stdout, self.returncode, self.calls = stdout, returncode, []

    def __call__(self, cmd, timeout=None):
        self.calls.append(cmd)
        return system.CommandResult(self.returncode, self.stdout)


@pytest.fixture(autouse=True)
def _windows(monkeypatch):
    monkeypatch.setattr(system, "IS_WINDOWS", True)


SAMPLE = json.dumps([
    {"Seq": 3, "Desc": "mrd-cln Win11Debloat", "Time": "2026-11-29T16:35:00.1234567+03:00", "Type": 12},
    {"Seq": 1, "Desc": "Windows Update", "Time": "2026-10-01T08:00:00.0000000+03:00", "Type": 0},
    {"Seq": 2, "Desc": "Installed X", "Time": "2026-10-20T09:30:00.5000000+03:00", "Type": 10},
])


# ----------------------------------------------------------------------------- parsing
def test_parse_time_handles_powershell_seven_digit_fractions():
    t = rp.parse_time("2026-11-29T16:35:00.1234567+03:00")
    assert t.year == 2026 and t.hour == 16 and t.utcoffset().total_seconds() == 3 * 3600
    assert rp.parse_time("garbage") is None and rp.parse_time(None) is None


def test_parse_points_sorts_newest_first_and_tolerates_noise():
    pts = rp.parse_points("WARNING: something\n" + SAMPLE + "\n")
    assert [p.sequence for p in pts] == [3, 2, 1]
    assert pts[0].description == "mrd-cln Win11Debloat" and pts[0].type_code == 12
    assert isinstance(pts[0].created, datetime)


def test_parse_points_single_object_empty_and_garbage():
    one = rp.parse_points('{"Seq": 7, "Desc": "Only", "Time": "2026-01-01T00:00:00.0000000+00:00", "Type": 12}')
    assert [p.sequence for p in one] == [7]
    assert rp.parse_points("[]") == [] and rp.parse_points("") == [] and rp.parse_points("[not json") == []
    dup = rp.parse_points(json.dumps([{"Seq": 1, "Desc": "a", "Time": None, "Type": "x"},
                                      {"Seq": 1, "Desc": "b", "Time": None, "Type": 12}]))
    assert len(dup) == 1 and dup[0].description == "b" and dup[0].created is None


# ----------------------------------------------------------------------------- listing
def test_list_restore_points_ok_and_runs_powershell_once():
    run = _Run(SAMPLE)
    res = rp.list_restore_points(run)
    assert res.status == "ok" and len(res.points) == 3 and len(run.calls) == 1
    assert "Get-ComputerRestorePoint" in " ".join(run.calls[0])


def test_list_restore_points_needs_admin_and_other_errors():
    assert rp.list_restore_points(_Run("FAILED Access denied ", 1)).status == "admin"
    res = rp.list_restore_points(_Run("FAILED The service cannot be started", 1))
    assert res.status == "error" and "service" in res.message
    assert rp.list_restore_points(_Run("", 1)).status == "error"
    assert rp.list_restore_points(_Run("[]")).points == []             # protection off / none yet: ok but empty


# ----------------------------------------------------------------------------- creating
def test_create_restore_point_outcomes():
    run = _Run("CREATED")
    assert rp.create_restore_point("my point", run).status == "created"
    assert "my point" in " ".join(run.calls[0]) and "Checkpoint-Computer" in " ".join(run.calls[0])
    recent = rp.create_restore_point("x", _Run("RECENT 95"))
    assert (recent.status, recent.minutes) == ("recent", 95)
    failed = rp.create_restore_point("x", _Run("FAILED Access denied", 1))
    assert failed.status == "failed" and failed.message == "Access denied"
    assert rp.create_restore_point("x", _Run("", 3)).status == "failed"


def test_description_is_sanitised_so_it_cannot_inject_powershell():
    assert rp.safe_description("a'; Remove-Item C:\\ -Recurse #") == "a Remove-Item C -Recurse "
    run = _Run("CREATED")
    rp.create_restore_point("x'; calc #", run)
    script = run.calls[0][-1]
    assert "x calc " in script and "'; calc" not in script
    assert rp.safe_description("") == rp.DEFAULT_NAME


def test_open_system_protection_uses_the_helper():
    seen = []
    rp.open_system_protection(seen.append)
    assert seen == ["SystemPropertiesProtection.exe"]


def test_module_never_deletes_restore_points_or_shadow_copies():
    code = (ROOT / "mrdcln" / "restore_points.py").read_text(encoding="utf-8")
    code += (ROOT / "mrdcln" / "pages" / "restore.py").read_text(encoding="utf-8")
    for bad in ("Remove-ComputerRestorePoint", "vssadmin", "Disable-ComputerRestore", "DeleteInstance",
                "delete shadows", "Remove-Item"):
        assert re.search(re.escape(bad), code, re.IGNORECASE) is None, bad


# ----------------------------------------------------------------------------- the page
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


def _log(page) -> str:
    _wait_idle(page.app)                       # log lines travel through the app's UI queue
    return page.box.get("1.0", "end")


def _points():
    return rp.RestoreList(rp.parse_points(SAMPLE))


@pytest.mark.gui
def test_restore_tab_exists_and_starts_with_a_hint(app):
    assert "Restore" in app.frames and "Restore" in app.nav
    page = app._restore_page
    assert page.title.cget("text") == "Not loaded yet"
    assert page.list.items[0].key == "hint"


@pytest.mark.gui
def test_refresh_without_admin_asks_for_elevation_and_runs_nothing(app, monkeypatch):
    asked = []
    monkeypatch.setattr(system, "is_admin", lambda: False)
    monkeypatch.setattr(app, "need_admin", lambda what: asked.append(what) or False)
    monkeypatch.setattr(rp, "list_restore_points", lambda *a, **k: pytest.fail("must not list without admin"))
    page = app._restore_page
    page.refresh()
    assert asked == ["Listing restore points"]
    assert "requires administrator rights" in page.list.items[0].text and page.list.items[0].tone == "warn"


@pytest.mark.gui
def test_refresh_lists_points_newest_first_with_dates_and_types(app, monkeypatch):
    monkeypatch.setattr(system, "is_admin", lambda: True)
    monkeypatch.setattr(rp, "list_restore_points", lambda *a, **k: _points())
    page = app._restore_page
    page.refresh()
    _wait_idle(app)
    assert page.title.cget("text") == "Restore points: 3" and page.count.cget("text") == "3"
    assert page.sub.cget("text") == "Newest: 2026-11-29 16:35"
    rows = page.list.items
    assert [r.text for r in rows] == ["mrd-cln Win11Debloat", "Installed X", "Windows Update"]
    assert rows[0].sub == "Modify settings" and rows[0].right == "2026-11-29 16:35"
    assert rows[1].sub == "Device driver install" and rows[2].sub == "Application install"


@pytest.mark.gui
def test_refresh_with_no_points_explains_how_to_turn_system_protection_on(app, monkeypatch):
    monkeypatch.setattr(system, "is_admin", lambda: True)
    monkeypatch.setattr(rp, "list_restore_points", lambda *a, **k: rp.RestoreList([]))
    page = app._restore_page
    page.refresh()
    _wait_idle(app)
    assert page.title.cget("text") == "No restore points"
    assert "System Protection may be turned off" in page.list.items[0].text


@pytest.mark.gui
def test_refresh_error_is_shown_not_raised(app, monkeypatch):
    monkeypatch.setattr(system, "is_admin", lambda: True)
    monkeypatch.setattr(rp, "list_restore_points", lambda *a, **k: rp.RestoreList([], "error", "boom"))
    page = app._restore_page
    page.refresh()
    _wait_idle(app)
    assert page.title.cget("text") == "Couldn't load" and "boom" in page.list.items[0].text
    assert "[ERROR]" in _log(page)


@pytest.mark.gui
def test_create_in_dry_run_only_logs(app, monkeypatch):
    monkeypatch.setattr(rp, "create_restore_point", lambda *a, **k: pytest.fail("dry run must not create"))
    app.settings.data["dry_run"] = True
    page = app._restore_page
    page.create()
    assert "[DRY RUN]" in _log(page) and rp.DEFAULT_NAME in _log(page)


@pytest.mark.gui
def test_create_needs_admin_and_confirmation(app, monkeypatch):
    monkeypatch.setattr(rp, "create_restore_point", lambda *a, **k: pytest.fail("must not create"))
    app.settings.data["dry_run"] = False
    page = app._restore_page
    monkeypatch.setattr(app, "need_admin", lambda what: False)
    page.create()                                                      # not admin: stops (the app asked to elevate)
    monkeypatch.setattr(app, "need_admin", lambda what: True)
    monkeypatch.setattr(app, "ask", lambda msg: False)
    page.create()                                                      # user said no
    assert not app.busy


@pytest.mark.gui
def test_create_reports_created_and_refreshes_the_list(app, monkeypatch):
    made = []
    monkeypatch.setattr(system, "is_admin", lambda: True)
    monkeypatch.setattr(rp, "create_restore_point",
                        lambda name, *a, **k: made.append(name) or rp.CreateResult("created"))
    monkeypatch.setattr(rp, "list_restore_points", lambda *a, **k: _points())
    monkeypatch.setattr(app, "need_admin", lambda what: True)
    monkeypatch.setattr(app, "ask", lambda msg: True)
    app.settings.data["dry_run"] = False
    page = app._restore_page
    page.create()
    _wait_idle(app)
    _wait_idle(app)                                                    # the refresh that follows
    assert made == [rp.DEFAULT_NAME] and "Restore point created" in _log(page)
    assert len(page.list.items) == 3


@pytest.mark.gui
def test_create_recent_explains_the_24_hour_rule(app, monkeypatch):
    monkeypatch.setattr(system, "is_admin", lambda: False)             # no refresh after it
    monkeypatch.setattr(rp, "create_restore_point", lambda *a, **k: rp.CreateResult("recent", minutes=90))
    monkeypatch.setattr(app, "need_admin", lambda what: True)
    monkeypatch.setattr(app, "ask", lambda msg: True)
    monkeypatch.setattr(app, "need_admin", lambda what: True)
    app.settings.data["dry_run"] = False
    page = app._restore_page
    monkeypatch.setattr(page, "refresh", lambda: None)
    page.create()
    _wait_idle(app)
    assert page.title.cget("text") == "Nothing new was created"
    assert "90 minutes" in page.sub.cget("text") and "24 hours" in page.sub.cget("text")


@pytest.mark.gui
def test_create_failure_is_reported(app, monkeypatch):
    monkeypatch.setattr(rp, "create_restore_point", lambda *a, **k: rp.CreateResult("failed", "disk full"))
    monkeypatch.setattr(app, "need_admin", lambda what: True)
    monkeypatch.setattr(app, "ask", lambda msg: True)
    app.settings.data["dry_run"] = False
    page = app._restore_page
    page.create()
    _wait_idle(app)
    assert page.title.cget("text") == "Couldn't create it" and "disk full" in page.sub.cget("text")
    assert "[ERROR]" in _log(page) and str(page.btn_create.cget("state")) == "normal"


@pytest.mark.gui
def test_open_system_protection_button(app, monkeypatch):
    seen = []
    monkeypatch.setattr(rp, "open_system_protection", lambda *a, **k: seen.append(1))
    page = app._restore_page
    page.open_protection()
    assert seen == [1] and "Opening System Protection" in _log(page)
