"""Dashboard: read-only system facts (sysinfo), the page, its refresh loop and the hooks that feed its tiles."""
import time

import pytest

from mrdcln import sysinfo


# ------------------------------------------------------------------ sysinfo (no Windows needed)
def test_memory_percent():
    m = sysinfo.Memory(total=16 * 1024 ** 3, available=4 * 1024 ** 3)
    assert m.used == 12 * 1024 ** 3 and m.percent == pytest.approx(75.0)
    assert sysinfo.Memory(total=0, available=0).percent == 0.0


def test_cpu_meter_uses_deltas_and_primes_on_first_call():
    seq = iter([(100, 300, 100), (150, 400, 200)])          # kernel includes idle
    meter = sysinfo.CpuMeter(lambda: next(seq))
    assert meter.sample() is None                           # first call only primes
    # delta: idle 50, kernel 100, user 100 -> busy = (200 - 50) / 200 = 75 %
    assert meter.sample() == pytest.approx(75.0)


def test_cpu_meter_handles_unreadable_and_zero_delta():
    assert sysinfo.CpuMeter(lambda: None).sample() is None
    same = sysinfo.CpuMeter(lambda: (1, 2, 3))
    same.sample()
    assert same.sample() is None


def test_split_uptime_and_windows_name():
    assert sysinfo.split_uptime(3 * 86400 + 4 * 3600 + 5 * 60 + 9) == (3, 4, 5)
    assert sysinfo.split_uptime(-5) == (0, 0, 0)
    assert sysinfo.windows_name(22631) == ("11", 22631) and sysinfo.windows_name(19045) == ("10", 19045)
    assert sysinfo.windows_name(0)[0] in ("", "10", "11")


def test_startup_count_sums_run_keys_and_survives_errors():
    seen = []

    def counter(hive, path):
        seen.append((hive, path))
        if "WOW6432Node" in path:
            raise OSError("missing")
        return 2
    assert sysinfo.startup_count(counter) == 4              # HKCU + HKLM, the failing key is skipped
    assert len(seen) == 3


def test_readers_never_raise_off_windows(monkeypatch):
    monkeypatch.setattr(sysinfo.system, "IS_WINDOWS", False)
    assert sysinfo.memory_status() is None and sysinfo.uptime_seconds() is None
    assert sysinfo._system_times() is None and sysinfo.startup_count() is None


def test_drive_usage_of_a_real_folder_and_a_bad_path(tmp_path):
    used, total = sysinfo.drive_usage(str(tmp_path))
    assert 0 < used <= total
    assert sysinfo.drive_usage(str(tmp_path / "nope" / "nope")) is None


# ------------------------------------------------------------------ the page
@pytest.fixture
def app(monkeypatch):
    pytest.importorskip("customtkinter")
    from mrdcln import glass, gui, maintenance
    monkeypatch.setattr(maintenance, "task_exists", lambda: False)
    monkeypatch.setattr(maintenance, "installer_size", lambda *a, **k: None)   # no winget/network in tests
    monkeypatch.setattr(glass, "enable", lambda w, *a: False)
    monkeypatch.setattr(glass, "disable", lambda w: None)
    monkeypatch.setattr(glass, "dark_titlebar", lambda *a: None)
    monkeypatch.setattr(sysinfo, "memory_status", lambda: sysinfo.Memory(16 * 1024 ** 3, 4 * 1024 ** 3))
    monkeypatch.setattr(sysinfo, "drive_usage", lambda path=None: (90 * 1024 ** 3, 100 * 1024 ** 3))
    monkeypatch.setattr(sysinfo, "uptime_seconds", lambda: 2 * 86400 + 3 * 3600)
    monkeypatch.setattr(sysinfo, "startup_count", lambda counter=None: 7)
    monkeypatch.setattr(sysinfo, "windows_name", lambda build=None: ("11", 22631))
    cpu = iter([None] + [40.0] * 50)
    monkeypatch.setattr(sysinfo.CpuMeter, "sample", lambda self: next(cpu, 40.0))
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
    from mrdcln import i18n
    i18n.set_language("en")                                                     # tests switch languages


def _dash(app):
    return app._tab_hooks["Dashboard"].__self__


def test_dashboard_is_the_first_tab_and_the_home_page(app):
    from mrdcln import gui
    assert gui.TAB_NAMES[0] == "Dashboard" and app.active_tab == "Dashboard"
    assert "Dashboard" in app.frames and "Dashboard" in app.nav


def test_dashboard_shows_gauges_summary_and_startup_count(app):
    d = _dash(app)
    app.update()
    assert d.gauges["ram"][0].cget("text") == "75%" and "12.0 GB of 16.0 GB" in d.gauges["ram"][2].cget("text")
    assert d.gauges["disk"][0].cget("text") == "90%"
    assert d.gauges["disk"][0].cget("text_color") == app.pal["warn"]          # >= 85 % turns to the warning color
    assert d.uptime_lbl.cget("text") == "Up 2 d 3 h"
    assert d.tiles["startup"][0].cget("text") == "7"
    assert d.dry_badge.winfo_manager() == "pack"                              # dry-run mode is shown


def test_cpu_gauge_fills_after_the_second_sample(app):
    d = _dash(app)
    assert d.gauges["cpu"][0].cget("text") == "—"                             # first sample only primes the meter
    d.refresh_gauges()
    assert d.gauges["cpu"][0].cget("text") == "40%"


def test_tiles_are_empty_until_the_other_pages_record_something(app):
    d = _dash(app)
    assert d.tiles["clean"][0].cget("text") == "Never"
    assert d.tiles["speed"][1].cget("text") == "Not analyzed yet"
    assert d.tiles["updates"][1].cget("text") == "Not checked yet"


def test_record_helpers_feed_the_tiles(app):
    from mrdcln.pages import dashboard as dash

    class Rep:
        dry_run, bytes, files = False, 5 * 1024 ** 2, 12
    dash.record_clean(app.settings, Rep())
    dash.record_speed(app.settings, 82)
    dash.record_updates(app.settings, 3)
    d = _dash(app)
    d.refresh_tiles()
    assert d.tiles["clean"][0].cget("text") == "5.0 MB" and "12 files" in d.tiles["clean"][1].cget("text")
    assert d.tiles["speed"][0].cget("text") == "82" and "just now" in d.tiles["speed"][1].cget("text")
    assert d.tiles["updates"][0].cget("text") == "3"
    dash.record_updates(app.settings, 0)
    d.refresh_tiles()
    assert d.tiles["updates"][0].cget("text") == "✔"


def test_dry_run_cleanup_is_not_recorded(app):
    from mrdcln.pages import dashboard as dash

    class Rep:
        dry_run, bytes, files = True, 99, 1
    dash.record_clean(app.settings, Rep())
    assert app.settings["last_clean"] is None


def test_pages_report_to_the_dashboard(app):
    from mrdcln import maintenance
    app.switch_tab("Updates")
    app._upd_render(maintenance.UpdateCheck([maintenance.Upgrade("A", "A.A", "1", "2", "winget")] * 1, True))
    assert app.settings["last_update_check"]["count"] == 1
    app._upd_render(maintenance.UpdateCheck([], True))
    assert app.settings["last_update_check"]["count"] == 0
    app._upd_render(maintenance.UpdateCheck([], False, "winget not found."))
    assert app.settings["last_update_check"]["count"] == 0                     # a failed check records nothing new


def test_quick_actions_and_tiles_only_switch_tabs(app):
    d = _dash(app)
    assert [tab for tab, _ in d.quick] == ["Cleanup", "Speed up", "Updates", "Startup", "Disk"]
    for tab, btn in d.quick:
        app.switch_tab("Dashboard")
        btn.invoke()
        assert app.active_tab == tab
    app.switch_tab("Dashboard")
    d.open("Speed up")                                                          # what clicking a tile does
    assert app.active_tab == "Speed up"


def test_loop_runs_only_while_the_dashboard_is_active(app, monkeypatch):
    d = _dash(app)
    assert d.job is not None                                                    # running on the home page
    app.switch_tab("Cleanup")
    monkeypatch.setattr("mrdcln.pages.dashboard.REFRESH_MS", 20)
    d.stop()
    d.start()                                                                   # (re)start with a short interval
    end = time.monotonic() + 0.5
    while time.monotonic() < end:
        app.update()
        time.sleep(0.01)
    assert d.job is None                                                        # it noticed the tab changed and ended
    calls = []
    real = d.refresh_gauges
    monkeypatch.setattr(d, "refresh_gauges", lambda: (calls.append(1), real()))
    app.switch_tab("Dashboard")                                                 # the tab hook restarts the loop
    end = time.monotonic() + 0.3
    while time.monotonic() < end:
        app.update()
        time.sleep(0.01)
    assert len(calls) >= 3 and d.job is not None
    app.switch_tab("Settings")


def test_loop_survives_a_language_rebuild_and_stops_for_destroyed_widgets(app):
    old = _dash(app)
    app._rebuild_ui("tr")
    for _ in range(5):
        app.update()
    new = _dash(app)
    assert new is not old and not old.alive() and old.job is None             # the destroyed page stopped its loop
    assert new.alive() and new.job is not None
    old._tick()                                                                 # a stale callback must be harmless
    assert old.job is None


def test_dashboard_is_translated_after_a_language_switch(app):
    app._rebuild_ui("de")
    app.update()
    assert app.nav["Dashboard"][2].cget("text") == "Übersicht"
    assert _dash(app).uptime_lbl.cget("text").startswith("Laufzeit")
