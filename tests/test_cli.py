"""The command-line interface, driven with scripted input. Real processes and writes stay blocked (conftest)."""
import pytest

import main
from mrdcln import cleaner, cli, conflicts, maintenance, optimizer, system
from mrdcln.settings import Settings


def drive(*answers, settings=None):
    """Runs the CLI with these answers (then end of input). Returns (exit code, output, questions)."""
    feed, out, asked = iter(answers), [], []

    def ask(prompt):
        asked.append(prompt)
        try:
            return next(feed)
        except StopIteration:
            raise EOFError

    app = cli.Cli(settings or Settings(), ask=ask, out=lambda *a: out.append(" ".join(map(str, a))))
    return app.run(), "\n".join(out), asked


def test_selection_syntax():
    assert cli.parse_selection("1 3 5-7", 9) == [0, 2, 4, 5, 6]
    assert cli.parse_selection("2,2,1", 3) == [1, 0]
    assert cli.parse_selection("all", 3) == [0, 1, 2]
    for bad in ("", "0", "4", "3-1", "x", "1-", "-2"):
        assert cli.parse_selection(bad, 3) is None, bad


def test_end_of_input_and_ctrl_c_exit_cleanly():
    assert drive()[0] == 0

    def interrupt(prompt):
        raise KeyboardInterrupt

    assert cli.Cli(Settings(), ask=interrupt, out=lambda *a: None).run() == 0


def test_main_menu_lists_every_feature():
    _, out, _ = drive("0")
    for name in ("Dashboard", "Cleanup", "Speed up", "Startup apps", "Disk usage", "Win11Debloat", "Services",
                 "Repair", "Restore points", "App updates", "Difference", "Settings"):
        assert name in out


def test_a_failing_action_returns_to_the_menu(monkeypatch):
    monkeypatch.setattr(maintenance, "check_updates", lambda: 1 / 0)
    code, out, _ = drive("10", "nonsense", "0")
    assert code == 0 and "ZeroDivisionError" in out and "Unknown choice." in out


@pytest.fixture
def fake_cleaner(monkeypatch):
    calls = []
    monkeypatch.setattr(cleaner, "scan", lambda targets: [cleaner.ScanResult(t, 1, 1024, True) for t in targets])

    def clean(targets, **kw):
        calls.append(([t.id for t in targets], kw["dry_run"]))
        return cleaner.CleanReport(files=1, bytes=1024, dry_run=kw["dry_run"])

    monkeypatch.setattr(cleaner, "clean", clean)
    return calls


def test_cleanup_asks_before_deleting(fake_cleaner):
    settings = Settings()
    drive("2", "3", "n", "0", "0", settings=settings)
    assert fake_cleaner == []
    _, _, asked = drive("2", "3", "y", "0", "0", settings=settings)
    assert any("Delete these files?" in q for q in asked)
    assert fake_cleaner and fake_cleaner[0][1] is False
    assert settings["last_clean"]["bytes"] == 1024


def test_recycle_bin_is_announced_and_selection_is_saved(fake_cleaner):
    settings = Settings()
    number = str([t.id for t in cleaner.TARGETS].index("recycle_bin") + 1)
    _, out, _ = drive("2", "2", number, "3", "n", "0", "0", settings=settings)
    assert "recycle_bin" in Settings()["clean_targets"]
    assert "emptied PERMANENTLY" in out and fake_cleaner == []


def test_dry_run_override_is_used_but_never_saved(fake_cleaner):
    settings = Settings()
    settings.session["dry_run"] = True
    _, out, asked = drive("2", "3", "0", "12", "2", "0", "0", settings=settings)
    assert fake_cleaner[0][1] is True and not any("Delete" in q for q in asked)
    assert "DRY RUN" in out
    assert Settings()["dry_run"] is False                    # another setting was saved, dry run was not


def test_speed_up_applies_only_what_was_chosen(monkeypatch):
    applied = []
    suggestions = [optimizer.Suggestion("a", "First", "d", "High", "clean", auto_safe=True),
                   optimizer.Suggestion("b", "Second", "d", "Low", "clean")]
    monkeypatch.setattr(optimizer, "collect_snapshot", lambda s=None: optimizer.Snapshot())
    monkeypatch.setattr(optimizer, "suggest", lambda snap: list(suggestions))
    monkeypatch.setattr(conflicts, "detect", lambda: [])
    monkeypatch.setattr(optimizer, "apply_suggestion", lambda s, **kw: applied.append(s.id) or True)
    _, out, _ = drive("3", "2", "y", "", "0")
    assert applied == ["b"] and "Score: 71/100" in out
    applied.clear()
    drive("3", "safe", "n", "", "0")
    assert applied == []


def test_debloat_preset_in_dry_run_prints_the_parameters(system_guard):
    settings = Settings()
    settings.session["dry_run"] = True
    _, out, _ = drive("6", "4", "8", "0", "0", settings=settings)
    assert "-DisableTelemetry" in out and "Exit code: 0" in out
    assert system_guard.commands == []


def test_debloat_category_selection_shows_up_in_the_review():
    _, out, _ = drive("6", "1", "1", "1", "", "6", "0", "0")
    assert "selected: 1 settings" in out


def test_system_changes_need_administrator(monkeypatch, system_guard):
    monkeypatch.setattr(system, "is_admin", lambda: False)
    monkeypatch.setattr(system, "relaunch_as_admin", lambda *a: pytest.fail("not confirmed"))
    _, out, _ = drive("8", "2", "n", "0", "9", "2", "n", "0", "0")
    assert out.count("requires administrator rights") == 2 and system_guard.commands == []


def test_repair_runs_only_after_yes(monkeypatch):
    ran = []
    monkeypatch.setattr(system, "is_admin", lambda: True)
    monkeypatch.setattr(maintenance, "run_repair", lambda cmd, log: ran.append(cmd) or 0)
    drive("8", "2", "n", "0", "0")
    assert ran == []
    drive("8", "2", "y", "0", "0")
    assert ran == [maintenance.SFC_CMD]


def test_updates_only_the_chosen_apps(monkeypatch):
    done = []
    ups = [maintenance.Upgrade("One", "a.one", "1", "2"), maintenance.Upgrade("Two", "a.two", "1", "2")]
    monkeypatch.setattr(maintenance, "check_updates", lambda: maintenance.UpdateCheck(ups, True))
    monkeypatch.setattr(maintenance, "upgrade_one", lambda pid, log, **kw: done.append(pid) or 0)
    _, out, _ = drive("10", "2", "y", "0")
    assert done == ["a.two"] and "1/1 apps updated." in out


def test_auto_mode_stays_off_on_conflict(monkeypatch):
    monkeypatch.setattr(conflicts, "detect", lambda: [conflicts.Conflict("CCleaner", "installed", "CCleaner")])
    _, out, _ = drive("12", "6", "0", "0")
    assert "BLOCKED" in out and Settings()["auto_optimize"] is False


def test_main_dry_run_flag_reaches_the_cli(monkeypatch):
    seen = {}
    monkeypatch.setattr(main, "_ensure_console", lambda: None)
    monkeypatch.setattr(cli, "run", lambda settings: seen.update(dry=settings["dry_run"], saved=settings.data["dry_run"]) or 0)
    assert main.main(["--cli", "--dry-run"]) == 0
    assert seen == {"dry": True, "saved": False}
