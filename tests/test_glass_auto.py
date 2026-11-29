"""First-run glass performance check: decision thresholds, probe runner, settings and App rules."""
import json

import pytest

from mrdcln import glass_probe
from mrdcln.settings import Settings


def _fast():
    return [16.5] * 60, [20.0, 25.0, 30.0]


def _slow_median():
    return [55.0] * 60, [20.0, 25.0, 30.0]


def _slow_stutter():
    # median fine, but 1 tick in 8 is 120 ms: visible stutter
    return [16.0] * 52 + [120.0] * 8, [20.0]


def _slow_redraw():
    return [16.0] * 60, [700.0, 650.0, 30.0]


def _one_slow_first_redraw():
    # measured on a fast PC: the first repaint after startup is slow (Tk warm-up), the rest are fine
    return [16.1] * 80, [480.0, 178.0, 228.0]


# ----------------------------------------------------------------- decision
def test_fast_timings_keep_glass():
    gaps, redraws = _fast()
    assert glass_probe.is_laggy(gaps, redraws) is False


def test_slow_median_turns_glass_off():
    gaps, redraws = _slow_median()
    assert glass_probe.is_laggy(gaps, redraws) is True


def test_stutter_turns_glass_off():
    gaps, redraws = _slow_stutter()
    assert glass_probe.is_laggy(gaps, redraws) is True


def test_slow_full_redraw_turns_glass_off():
    gaps, redraws = _slow_redraw()
    assert glass_probe.is_laggy(gaps, redraws) is True


def test_one_slow_warmup_redraw_keeps_glass():
    gaps, redraws = _one_slow_first_redraw()
    assert glass_probe.is_laggy(gaps, redraws) is False


def test_too_few_samples_is_not_a_verdict():
    assert glass_probe.is_laggy([500.0] * 5, [900.0]) is False


# ----------------------------------------------------------------- probe runner (no Tk)
class FakeLoop:
    """Runs scheduled callbacks on a fake clock: no real waiting, no UI."""

    def __init__(self, tick_cost_ms):
        self.now = 0.0
        self.tick_cost_ms = tick_cost_ms   # how late each tick arrives on top of its 16 ms
        self.queue = []

    def clock(self):              # seconds, like perf_counter
        return self.now / 1000.0

    def schedule(self, ms, fn):   # everything in milliseconds on the fake timeline
        self.queue.append((self.now + ms + self.tick_cost_ms, fn))

    def run(self, limit=10000):
        for _ in range(limit):    # hard stop: a broken probe must fail, not hang
            if not self.queue:
                return
            self.queue.sort(key=lambda t: t[0])
            t, fn = self.queue.pop(0)
            self.now = t
            fn()
        raise AssertionError("probe did not finish")


def _run_probe(tick_cost_ms):
    loop = FakeLoop(tick_cost_ms)
    done = []
    redraws = []
    probe = glass_probe.Probe(schedule=loop.schedule, redraw=lambda: redraws.append(1),
                              on_done=done.append, clock=loop.clock)
    probe.start()
    loop.run()
    return done, redraws


def test_probe_fast_loop_keeps_glass_and_redraws_a_few_times():
    done, redraws = _run_probe(tick_cost_ms=0.0)
    assert done == [False]
    assert len(redraws) == len(glass_probe.REDRAW_TICKS)


def test_probe_slow_loop_reports_laggy():
    done, _ = _run_probe(tick_cost_ms=60.0)
    assert done == [True]


def test_probe_does_not_block(monkeypatch):
    # every step is a scheduled callback: start() returns immediately and nothing runs synchronously
    calls = []
    probe = glass_probe.Probe(schedule=lambda ms, fn: calls.append(ms), redraw=lambda: None,
                              on_done=lambda v: None, clock=lambda: 0.0)
    probe.start()
    assert calls == [glass_probe.TICK_MS]


# ----------------------------------------------------------------- settings migration
def test_fresh_settings_leave_the_check_pending(tmp_path):
    s = Settings(tmp_path / "settings.json")
    assert s["glass"] is True
    assert s["glass_auto_checked"] is False
    assert s["glass_user_set"] is False


def test_existing_glass_false_is_an_explicit_choice(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"glass": False}), encoding="utf-8")
    s = Settings(p)
    assert s["glass"] is False
    assert s["glass_user_set"] is True
    assert s["glass_auto_checked"] is True


def test_existing_glass_true_still_gets_the_check(tmp_path):
    # save() always wrote every default, so an old "glass": true is just the default, not a choice
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"glass": True, "theme": "Ocean"}), encoding="utf-8")
    s = Settings(p)
    assert s["glass"] is True
    assert s["glass_user_set"] is False
    assert s["glass_auto_checked"] is False


def test_new_file_with_flags_is_not_migrated(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"glass": True, "glass_user_set": False, "glass_auto_checked": False}),
                 encoding="utf-8")
    s = Settings(p)
    assert s["glass_user_set"] is False
    assert s["glass_auto_checked"] is False


# ----------------------------------------------------------------- App rules (Tk)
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
    a.GLASS_PROBE_ENABLED = False   # the real probe never runs inside the test suite
    yield a
    a.destroy()


class Recorder:
    def __init__(self):
        self.calls = 0

    def __call__(self, *a, **k):
        self.calls += 1
        return self

    def start(self):   # stands in for Probe.start(): nothing is sampled
        pass


def test_laggy_result_turns_glass_off_and_saves(app, monkeypatch):
    app.settings["glass"] = True
    app.glass_on = True
    app._finish_glass_probe(True)
    assert app.settings["glass"] is False
    assert app.settings["glass_auto_checked"] is True
    assert app.settings["glass_user_set"] is False   # automatic, not the user's choice
    assert app.theme_list.get("glass").checked is False


def test_fast_result_keeps_glass_and_marks_check_done(app):
    app.settings["glass"] = True
    app.glass_on = True
    app._finish_glass_probe(False)
    assert app.settings["glass"] is True
    assert app.settings["glass_auto_checked"] is True


def test_user_choice_wins_over_a_laggy_probe(app):
    app.settings["glass"] = True
    app.glass_on = True
    app._toggle_glass(None, True)              # the user explicitly picks glass
    app._finish_glass_probe(True)              # the probe says laggy anyway
    assert app.settings["glass"] is True
    assert app.settings["glass_user_set"] is True


def test_probe_runs_only_once(app, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(glass_probe, "Probe", rec)
    app.GLASS_PROBE_ENABLED = True
    app.glass_mode = True
    app.glass_on = True
    app.settings["glass_auto_checked"] = False
    app._maybe_probe_glass()
    assert rec.calls == 1
    app.settings["glass_auto_checked"] = True   # what _finish_glass_probe does
    app._maybe_probe_glass()
    assert rec.calls == 1


def test_probe_skipped_when_user_set_glass(app, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(glass_probe, "Probe", rec)
    app.GLASS_PROBE_ENABLED = True
    app.glass_mode = True
    app.glass_on = True
    app.settings["glass_user_set"] = True
    app._maybe_probe_glass()
    assert rec.calls == 0


def test_probe_skipped_when_glass_is_off(app, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(glass_probe, "Probe", rec)
    app.GLASS_PROBE_ENABLED = True
    app.glass_mode = False          # e.g. glass.enable refused or Light theme
    app.glass_on = False
    app._maybe_probe_glass()
    assert rec.calls == 0
