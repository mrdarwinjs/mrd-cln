"""Suggestions, conflict detection and automatic speed-up."""
import time

import pytest

from mrdcln import conflicts, optimizer
from mrdcln.optimizer import GB, MB, Snapshot
from mrdcln.settings import DEFAULTS, Settings


@pytest.fixture
def settings(tmp_path):
    s = Settings(tmp_path / "settings.json")
    s["auto_optimize"] = True
    return s


def healthy() -> Snapshot:
    return Snapshot(ram_total=16 * GB, ram_used_pct=40, disk_total=500 * GB, disk_free=200 * GB, junk_bytes=10 * MB,
                    startup_count=3, uptime_hours=5, power_scheme=optimizer.BALANCED, has_battery=True,
                    tweaks={f: True for f in optimizer.TWEAKS_TO_CHECK})


# --------------------------------------------------------------- conflicts
def test_detect_installed_and_running():
    found = conflicts.detect(installed=["CCleaner", "Google Chrome", "Razer Cortex"],
                             running=["explorer.exe", "ProcessLasso.exe"])
    names = {(c.program, c.how) for c in found}
    assert ("CCleaner", "installed") in names
    assert ("Razer Cortex", "installed") in names
    assert ("Process Lasso", "running") in names


@pytest.mark.parametrize("innocent", ["Google Chrome", "Microsoft Office", "Steam", "Visual Studio Code",
                                      "Optimizer Pro Toolkit SDK", "CCleanerBrowserHelperX"])
def test_no_false_positive(innocent):
    assert conflicts.detect(installed=[innocent], running=[]) == []


def test_blocking_message_lists_programs():
    msg = conflicts.blocking_message([conflicts.Conflict("CCleaner", "installed", "CCleaner")])
    assert "CCleaner" in msg and "BLOCKED" in msg


# --------------------------------------------------------------- suggestions
def test_healthy_system_no_suggestions():
    assert optimizer.suggest(healthy()) == []


def test_suggestions_for_slow_system():
    s = healthy()
    s.junk_bytes = 3 * GB
    s.disk_free = 20 * GB
    s.power_scheme = optimizer.POWER_SAVER
    s.startup_count = 20
    s.uptime_hours = 200
    s.ram_used_pct = 95
    s.tweaks["DisableTelemetry"] = False
    ids = [x.id for x in optimizer.suggest(s)]
    for want in ("clean_junk", "low_disk", "power_balanced", "startup", "restart", "ram", "debloat_perf"):
        assert want in ids
    assert optimizer.suggest(s)[0].impact == "High"


def test_high_perf_only_suggested_without_battery_and_not_auto():
    s = healthy()
    s.has_battery = False
    (sug,) = optimizer.suggest(s)
    assert sug.id == "power_high" and not sug.auto_safe


def test_visual_suggestion_not_auto():
    s = healthy()
    s.ram_total = 4 * GB
    s.tweaks["DisableAnimations"] = False
    (sug,) = optimizer.suggest(s)
    assert sug.id == "debloat_visual" and not sug.auto_safe


def test_auto_safe_suggestions_are_reversible_kinds():
    s = healthy()
    s.junk_bytes, s.power_scheme, s.startup_count = 3 * GB, optimizer.POWER_SAVER, 30
    s.tweaks["DisableTelemetry"] = False
    for sug in optimizer.suggest(s):
        if sug.auto_safe:
            assert sug.action in ("clean", "power_balanced", "debloat")


# -------------------------------------------------------- automatic speed-up
def test_auto_blocked_when_conflict(settings, system_guard):
    snap = healthy()
    snap.junk_bytes = 5 * GB
    res = optimizer.auto_optimize(settings, snapshot=snap, log=lambda m: None,
                                  detected=[conflicts.Conflict("CCleaner", "installed", "CCleaner")])
    assert not res.ran and res.conflicts and res.applied == []
    assert system_guard.commands == []
    assert settings["last_auto_run"] == 0


def test_auto_off_does_nothing(settings):
    settings["auto_optimize"] = False
    res = optimizer.auto_optimize(settings, snapshot=healthy(), detected=[], log=lambda m: None)
    assert not res.ran


def test_auto_respects_interval(settings):
    settings["last_auto_run"] = time.time() - 3600
    res = optimizer.auto_optimize(settings, snapshot=healthy(), detected=[], log=lambda m: None)
    assert not res.ran and "not due" in res.reason


def test_auto_dry_run_applies_only_safe(settings, monkeypatch, tmp_path, system_guard):
    settings["dry_run"] = True
    monkeypatch.setattr(optimizer.system, "is_admin", lambda: True)
    monkeypatch.setenv("TEMP", str(tmp_path / "t"))
    (tmp_path / "t").mkdir()
    snap = healthy()
    snap.junk_bytes, snap.power_scheme, snap.startup_count, snap.has_battery = 3 * GB, optimizer.POWER_SAVER, 30, False
    snap.tweaks["DisableTelemetry"] = False
    logs = []
    res = optimizer.auto_optimize(settings, snapshot=snap, detected=[], log=logs.append)
    assert res.ran
    assert set(res.applied) == {"clean_junk", "power_balanced", "debloat_perf"}
    assert "startup" not in res.applied and "power_high" not in res.applied
    assert system_guard.commands == []        # no commands in a dry run
    assert settings["last_auto_run"] == 0     # a dry run doesn't record the time


def test_auto_non_admin_only_cleans(settings, monkeypatch, tmp_path):
    settings["dry_run"] = True
    monkeypatch.setattr(optimizer.system, "is_admin", lambda: False)
    monkeypatch.setenv("TEMP", str(tmp_path))
    snap = healthy()
    snap.junk_bytes, snap.power_scheme = 3 * GB, optimizer.POWER_SAVER
    snap.tweaks["DisableTelemetry"] = False
    res = optimizer.auto_optimize(settings, snapshot=snap, detected=[], log=lambda m: None)
    assert res.applied == ["clean_junk"]


def test_power_scheme_change_records_previous(settings, fake_commands, system_guard):
    fake_commands["powercfg"] = ("Power Scheme GUID: a1841308-3541-4fab-bc81-f71556f20b4a  (Power saver)", 0)
    assert optimizer.set_power_scheme(optimizer.BALANCED, settings, lambda m: None, dry_run=False)
    assert settings["previous_power_scheme"] == optimizer.POWER_SAVER
    assert system_guard.commands[-1] == ["powercfg", "/setactive", optimizer.BALANCED]


def test_power_scheme_rejects_unknown_guid(settings):
    with pytest.raises(ValueError):
        optimizer.set_power_scheme("deadbeef; shutdown /s", settings, lambda m: None, dry_run=False)


# ------------------------------------------------------------------ settings
def test_settings_defaults_and_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(p)
    assert s.data == DEFAULTS
    assert s["auto_optimize"] is False and s["create_restore_point"] is True
    s["theme"] = "Purple"
    assert Settings(p)["theme"] == "Purple"


def test_settings_corrupt_file_falls_back(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{broken json", encoding="utf-8")
    assert Settings(p).data == DEFAULTS


def test_settings_unknown_key_rejected(tmp_path):
    with pytest.raises(KeyError):
        Settings(tmp_path / "s.json")["hack"] = 1


def test_legacy_turkish_theme_is_migrated(tmp_path):
    from mrdcln.settings import Settings
    p = tmp_path / "settings.json"
    p.write_text('{"theme": "Okyanus"}', encoding="utf-8")
    assert Settings(p)["theme"] == "Ocean"
