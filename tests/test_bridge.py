"""The JSON bridge used by the Tauri window. Real processes and writes stay blocked (conftest)."""
import io
import json

import pytest

from mrdcln import bridge, cleaner, conflicts, maintenance, system
from mrdcln.settings import Settings


@pytest.fixture
def call():
    sent = []
    server = bridge.Bridge(Settings(), sent.append)

    def run(method, **params):
        sent.clear()
        server.handle({"id": 7, "method": method, "params": params})
        assert sent[-1]["id"] == 7
        return sent[-1]

    run.server, run.sent = server, sent
    return run


def test_unknown_methods_and_bad_parameters_are_refused(call):
    for answer in (call("os.system", cmd="calc"), call("clean.run"), call("open", target="cmd.exe"),
                   call("settings.set", key="auto_optimize", value=True),
                   call("settings.set", key="last_auto_run", value=0), call("repair.run", tool="format")):
        assert answer["ok"] is False and answer["error"]


def test_hello_and_translations(call):
    hello = call("hello")["result"]
    assert hello["version"] and hello["settings"]["theme"] and len(hello["languages"]) == 12
    assert call("i18n", code="tr")["result"]["strings"]["Dashboard"]
    assert call("i18n", code="en")["result"]["strings"] == {}


def test_settings_are_typed_and_saved(call):
    assert call("settings.set", key="dry_run", value=1)["result"] is True
    assert call("settings.set", key="clean_targets", value=["user_temp", "C:\\Windows"])["result"] == ["user_temp"]
    assert Settings()["dry_run"] is True


def test_clean_streams_the_log_and_only_cleans_known_ids(call, monkeypatch):
    seen = {}

    def clean(targets, **kw):
        seen["ids"] = [t.id for t in targets]
        kw["log"]("working")
        return cleaner.CleanReport(files=2, bytes=10, dry_run=kw["dry_run"])

    monkeypatch.setattr(cleaner, "clean", clean)
    monkeypatch.setattr(cleaner, "scan", lambda t: [])
    answer = call("clean.run", ids=["user_temp", "nonsense"])
    assert answer["ok"] and seen["ids"] == ["user_temp"]
    assert {"id": 7, "event": "log", "data": "working"} in call.sent
    assert call("clean.run", ids=["nonsense"])["ok"] is False


def test_system_changes_need_administrator(call, monkeypatch, system_guard):
    monkeypatch.setattr(system, "is_admin", lambda: False)
    for method, params in (("repair.run", {"tool": "sfc"}), ("restore.create", {}), ("task.set", {"enabled": True}),
                           ("debloat.apply", {"features": ["DisableTelemetry"], "apps": []})):
        answer = call(method, **params)
        assert answer["ok"] is False and "administrator" in answer["error"], method
    assert system_guard.commands == []


def test_debloat_dry_run_validates_and_runs_nothing(call, system_guard):
    call.server.settings["dry_run"] = True
    assert call("debloat.apply", features=["DisableTelemetry"], apps=[])["result"]["rc"] == 0
    assert call("debloat.apply", features=["Sysprep"], apps=[])["ok"] is False
    assert system_guard.commands == []


def test_only_apps_from_the_last_check_can_be_updated(call, monkeypatch):
    done = []
    monkeypatch.setattr(maintenance, "upgrade_one", lambda pid, *a, **k: done.append(pid) or 0)
    assert call("updates.apply", ids=["evil.package"])["ok"] is False
    monkeypatch.setattr(maintenance, "check_updates",
                        lambda: maintenance.UpdateCheck([maintenance.Upgrade("A", "a.a", "1", "2")], True))
    call("updates.check")
    assert call("updates.apply", ids=["a.a"])["result"]["results"] == {"a.a": 0}
    assert done == ["a.a"]


def test_auto_mode_is_blocked_by_a_conflict(call, monkeypatch):
    monkeypatch.setattr(conflicts, "detect", lambda: [conflicts.Conflict("CCleaner", "installed", "CCleaner")])
    result = call("auto.set", enabled=True)["result"]
    assert result["enabled"] is False and "CCleaner" in result["blocked"]


def test_one_changing_task_at_a_time(call):
    assert call.server._busy.acquire(blocking=False)
    try:
        answer = call("clean.run", ids=["user_temp"])
        assert answer["ok"] is False and "still running" in answer["error"]
        assert call("clean.targets")["ok"] is True            # reading still works
    finally:
        call.server._busy.release()


def test_disk_scan_stays_on_local_drives(call, monkeypatch):
    assert call("disk.scan", path="\\\\server\\share")["ok"] is False


def test_only_offered_setting_values_are_accepted(call):
    for key, value in (("min_file_age_hours", -1), ("auto_interval_hours", 0), ("theme", "x"), ("language", "xx")):
        assert call("settings.set", key=key, value=value)["ok"] is False, key
    assert call("settings.set", key="min_file_age_hours", value=72)["result"] == 72


def test_startup_auto_respects_the_switch_and_turns_off_on_conflict(call, monkeypatch):
    found = [conflicts.Conflict("CCleaner", "installed", "CCleaner")]
    monkeypatch.setattr(conflicts, "detect", lambda: found)
    assert call("auto.startup")["result"]["blocked"] == ""            # auto mode is off: nothing happens
    call.server.settings["auto_optimize"] = True
    assert "CCleaner" in call("auto.startup")["result"]["blocked"]
    assert Settings()["auto_optimize"] is False


def test_a_closed_window_does_not_stop_a_running_task(monkeypatch):
    finished = []

    class Gone(io.StringIO):
        def write(self, text):
            raise OSError("broken pipe")

    def clean(targets, **kw):
        kw["log"]("line")
        finished.append(True)
        return cleaner.CleanReport()

    monkeypatch.setattr(cleaner, "clean", clean)
    monkeypatch.setattr(cleaner, "scan", lambda t: [])
    request = '{"id": 1, "method": "clean.run", "params": {"ids": ["user_temp"]}}\n'
    assert bridge.serve(Settings(), io.StringIO(request), Gone()) == 0
    assert finished == [True]


def test_serve_speaks_one_json_object_per_line():
    requests = '{"id": 1, "method": "clean.targets"}\nnot json\n\n'
    out = io.StringIO()
    assert bridge.serve(Settings(), io.StringIO(requests), out) == 0
    answers = [json.loads(line) for line in out.getvalue().splitlines()]
    assert {a["id"] for a in answers} == {1, None}
    assert next(a for a in answers if a["id"] == 1)["result"]


def test_window_themes_match_the_python_themes():
    import re

    from mrdcln import gui, paths

    source = (paths.APP_DIR / "app" / "src" / "themes.ts").read_text(encoding="utf-8")
    found = {}
    for name, body in re.findall(r'^  "([^"]+)": \{(.*)\},$', source, flags=re.MULTILINE):
        found[name] = dict(re.findall(r'(\w+): "([^"]*)"', body))
    assert list(found) == list(gui.THEMES) == list(bridge.CHOICES["theme"])
    for name, colors in found.items():
        assert all(gui.THEMES[name][key] == value for key, value in colors.items()), name


def test_every_window_text_has_a_translation_source():
    """Each literal t("…") in app/src is a string the Python catalogs know."""
    import json
    import re

    from mrdcln import i18n, pages, paths

    known = set(json.loads((paths.APP_DIR / "mrdcln" / "locales" / "_template.json").read_text(encoding="utf-8")))
    known |= {key for module in pages.MODULES for key in getattr(module, "STRINGS", {})}
    known |= set(i18n._load("tr"))
    missing = set()
    for path in (paths.APP_DIR / "app" / "src").rglob("*.ts"):
        for literal in re.findall(r'\bt\("((?:[^"\\]|\\.)*)"', path.read_text(encoding="utf-8")):
            text = json.loads(f'"{literal}"')
            if text not in known:
                missing.add(text)
    assert not missing, sorted(missing)
