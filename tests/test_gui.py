"""GUI smoke test: all tabs, themes and canvas lists work without errors."""
import os

import pytest

pytestmark = pytest.mark.gui


@pytest.fixture
def app(monkeypatch):
    try:
        import customtkinter  # noqa: F401
        from mrdcln import glass, gui, maintenance
    except Exception as exc:
        pytest.skip(f"customtkinter not available: {exc}")
    monkeypatch.setattr(maintenance, "task_exists", lambda: False)
    monkeypatch.setattr(maintenance, "installer_size", lambda *a, **k: None)   # no winget/network in tests
    # don't change the window appearance during tests: no DWM calls
    monkeypatch.setattr(glass, "enable", lambda w, *a: False)
    monkeypatch.setattr(glass, "disable", lambda w: None)
    monkeypatch.setattr(glass, "dark_titlebar", lambda *a: None)
    try:
        a = gui.App(dry_run=True)
    except Exception as exc:  # no display (CI)
        if "display" in str(exc).lower():
            pytest.skip("no display")
        raise
    a.withdraw()
    a.update()
    yield a
    a.destroy()


class Ev:
    def __init__(self, x, y):
        self.x, self.y = x, y


def click_item(lst, key):
    """Sends a real click event to a CanvasList row."""
    lst.render()
    for y0, y1, it, box in lst.rows:
        if it.key == key:
            lst.canvas.yview_moveto(0)
            lst.canvas.yview_scroll(int(y0), "units")
            top = lst.canvas.canvasy(0)
            if box:
                lst._on_click(Ev((box[0] + box[2]) / 2, (box[1] + box[3]) / 2 - top))
            else:
                lst._on_click(Ev(30, (y0 + y1) / 2 - top))
            return it
    raise KeyError(key)


def test_all_tabs_and_themes(app):
    from mrdcln import gui
    for tab in gui.TAB_NAMES:
        app.switch_tab(tab)
        app.update()
    for theme in gui.THEMES:
        app.apply_theme(theme)
        app.update()


def test_fonts_resolved(app):
    from mrdcln import gui
    assert gui.FONT_TEXT and gui.FONT_DISPLAY
    assert app.fonts["body"].actual("family")


def test_debloat_page_selection(app):
    app._db_select_perf()
    feats, apps = app._db_selection()
    assert set(feats) == set(app.bridge.performance_preset())
    app._db_select_defaults()
    feats, _ = app._db_selection()
    assert "DisableTelemetry" in feats
    app._db_toggle_apps()
    app.update()
    app._db_select_default_apps()
    _, apps = app._db_selection()
    assert apps and all(app.bridge.apps[a].recommendation == "safe" for a in apps)
    app.bridge.validate(*app._db_selection())
    app._db_clear()
    assert app._db_selection() == ([], [])


def test_debloat_radio_group_exclusive(app):
    grp = next(it.group for it in app.db_list.items if it.kind == "radio")
    options = [it for it in app.db_list.items if it.kind == "radio" and it.group == grp and it.data.get("feature")]
    app.update()
    click_item(app.db_list, options[0].key)
    click_item(app.db_list, options[1].key)
    chosen = [it for it in app.db_list.items if it.kind == "radio" and it.group == grp and it.checked]
    assert chosen == [options[1]]
    feats, _ = app._db_selection()
    app.bridge.validate(feats)


def test_click_toggles_checkbox(app):
    app.switch_tab("Cleanup")
    app.update()
    key = app.clean_list.items[0].key
    before = app.clean_list.get(key).checked
    click_item(app.clean_list, key)
    assert app.clean_list.get(key).checked is (not before)
    assert (key in app.settings["clean_targets"]) is (not before)


def test_app_search_filters(app):
    app._db_show("__apps__")
    app.db_search.insert(0, "xbox")
    app._db_filter_apps()
    keys = [it.key for it in app.db_apps_list.items if it.kind == "check" and not it.key.startswith("pkg:")]
    assert keys and len(keys) < len(app.bridge.apps)
    for k in keys:
        a = app.bridge.apps[k]
        assert "xbox" in f"{a.name} {a.id} {a.description}".lower()


def test_scroll_to_category(app):
    app.switch_tab("Debloat")
    app.update()
    last_cat = [it.key for it in app.db_list.items if it.kind == "header"][-1]
    app._db_show(last_cat.split(":", 1)[1])
    app.update()
    assert app.db_list.canvas.yview()[0] > 0


def test_auto_switch_blocked_by_conflict(app, monkeypatch):
    from mrdcln import conflicts, gui
    shown = []
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda *a, **k: shown.append(a))
    app._finish_toggle_auto([conflicts.Conflict("CCleaner", "installed", "CCleaner")])
    assert app.set_list.get("auto_optimize").checked is False
    assert app.settings["auto_optimize"] is False
    assert shown and "CCleaner" in shown[0][1]


def test_auto_switch_click_does_not_enable_immediately(app, monkeypatch):
    """Clicking the switch does NOT turn on automatic mode before the conflict check finishes."""
    from mrdcln import conflicts
    monkeypatch.setattr(conflicts, "detect", lambda: [conflicts.Conflict("Razer Cortex", "running", "x")])
    app.switch_tab("Settings")
    app.update()
    click_item(app.set_list, "auto_optimize")
    assert app.set_list.get("auto_optimize").checked is False
    assert app.settings["auto_optimize"] is False


def test_auto_switch_allowed_without_conflict(app):
    app._finish_toggle_auto([])
    assert app.settings["auto_optimize"] is True
    assert app.set_list.get("auto_optimize").checked is True


def test_theme_radio_and_glass_toggle_persist(app):
    app.switch_tab("Theme")
    app.update()
    app._pick_theme("Purple")                               # click on a theme preview card
    assert app.settings["theme"] == "Purple" and app.theme_name == "Purple"
    if app.theme_list.get("glass").enabled:                 # switch is disabled where glass isn't supported
        click_item(app.theme_list, "glass")
        assert app.settings["glass"] is False
    app._toggle_glass(None, False)
    assert app.settings["glass"] is False


def test_settings_saved_to_temp_localappdata(app):
    app._set_theme("Ocean")
    path = app.settings.path
    assert str(path).startswith(os.environ["LOCALAPPDATA"])
    assert path.exists()


def test_headers_are_plain_uppercase(app):
    app.switch_tab("Settings")
    app.update()
    lst = app.set_list
    lst.render()
    texts = [lst.canvas.itemcget(i, "text") for i in lst.canvas.find_all()
             if lst.canvas.type(i) == "text"]
    assert "AUTOMATIC SPEED-UP" in texts and "SAFETY" in texts


def _fake_check(*ids):
    from mrdcln import maintenance
    ups = [maintenance.Upgrade(f"App {i}", i, "1.0", "2.0", "winget") for i in ids]
    return maintenance.UpdateCheck(ups, True)


def test_updates_page_lists_packages_with_versions(app):
    app.switch_tab("Updates")
    app._upd_render(_fake_check("Git.Git", "Mozilla.Firefox", "Vendor.Long…"))
    app.update()
    pkgs = app._upd_packages()
    assert [p.key for p in pkgs] == ["pkg:Git.Git", "pkg:Mozilla.Firefox", "pkg:Vendor.Long…"]
    assert pkgs[0].right == "1.0  →  2.0" and pkgs[0].checked
    assert not pkgs[2].enabled and not pkgs[2].checked          # truncated IDs can't be selected
    assert app.upd_count.cget("text") == "3"
    assert app.upd_btn_update.cget("text") == "Update selected (2)"


def test_updates_toggle_all_and_click(app):
    app.switch_tab("Updates")
    app._upd_render(_fake_check("A.A", "B.B"))
    app.update()
    app._upd_toggle_all()
    assert not any(p.checked for p in app._upd_packages())
    assert app.upd_btn_update.cget("state") == "disabled"
    click_item(app.upd_list, "pkg:A.A")
    assert app.upd_list.get("pkg:A.A").checked
    assert app.upd_btn_update.cget("text") == "Update selected (1)"


def test_updates_empty_and_error_states(app):
    from mrdcln import maintenance
    app.switch_tab("Updates")
    app._upd_render(maintenance.UpdateCheck([], True))
    assert app.upd_title.cget("text") == "Everything is up to date"
    app._upd_render(maintenance.UpdateCheck([], False, "winget not found."))
    assert app.upd_title.cget("text") == "Couldn't check"
    assert app.upd_list.items[0].tone == "warn"


def test_updates_dry_run_does_not_run_winget(app, monkeypatch):
    from mrdcln import maintenance
    called = []
    monkeypatch.setattr(maintenance, "upgrade_one", lambda *a: called.append(a) or 0)
    app.switch_tab("Updates")
    app._upd_render(_fake_check("A.A"))
    app._upd_selected()
    assert called == [] and "dry run" in app.upd_list.get("pkg:A.A").right


def test_updates_progress_bar_hidden_when_idle(app):
    app.switch_tab("Updates")
    app._upd_progress(0.5)
    app.update()
    assert app.upd_bar.grid_info()
    app._upd_progress(None)
    app.update()
    assert not app.upd_bar.grid_info()



def test_switch_tab_raises_page_without_unmapping(app):
    """Switching tabs doesn't hide pages (no flicker/transparent blinking); the selected one is raised."""
    visited = []
    for name in ("Debloat", "Updates", "Cleanup"):
        app.switch_tab(name)
        app.update()
        visited.append(name)
        assert all(app.frames[n].grid_info() for n in visited)
        stack = list(app.tk.call("winfo", "children", app.content._w))   # stacking order, bottom to top
        assert str(app.frames[name]) == stack[-1]


def test_settings_choice_saves_value(app):
    app.switch_tab("Settings")
    app.update()
    app.set_list.choose("auto_interval_hours", "Once a week", 168)
    assert app.settings["auto_interval_hours"] == 168
    assert app.set_list.get("auto_interval_hours").right == "Once a week"
    app.set_list.choose("min_file_age_hours", "Older than 6 hours", 6)
    assert app.settings["min_file_age_hours"] == 6


def test_footer_shows_privilege_and_simulation(app):
    app._paint_footer()
    app.update()
    assert app.badge_dry.winfo_manager() == "pack"          # fixture dry_run=True
    if app.is_admin:
        assert "Administrator" in app.badge_admin.cget("text") and not app.admin_link.winfo_manager()
    else:
        assert "Standard" in app.badge_admin.cget("text") and app.admin_link.winfo_manager() == "pack"
    app.settings.data["dry_run"] = False
    app._paint_footer()
    assert not app.badge_dry.winfo_manager()


def test_status_pulse_stops_when_idle(app):
    app.busy = True
    app._set_status("Working…")
    assert app._pulse_job
    app.busy = False
    app._pulse()
    assert app._pulse_job is None
    assert app.status_dot.cget("text_color") == app.pal["good"]


def test_clean_summary_and_freed_rows(app):
    """Cleanup: the summary shows the total of selected areas; space freed after cleanup is shown in green."""
    from mrdcln import cleaner
    MB = 1024 * 1024
    t0, t1 = cleaner.TARGETS[0], cleaner.TARGETS[1]
    app.switch_tab("Cleanup")
    for it in app.clean_list.items:
        it.checked = it.key in (t0.id, t1.id)
    app._show_sizes([cleaner.ScanResult(t0, 5, 300 * MB, True), cleaner.ScanResult(t1, 5, 100 * MB, True)])
    assert app.clean_total.cget("text") == cleaner.human_size(400 * MB)
    app._show_sizes([cleaner.ScanResult(t0, 1, 50 * MB, True), cleaner.ScanResult(t1, 5, 100 * MB, True)],
                    before={t0.id: 300 * MB, t1.id: 100 * MB})
    row = app.clean_list.get(t0.id)
    assert row.tone == "good" and "cleaned" in row.right and cleaner.human_size(250 * MB) in row.right
    assert app.clean_list.get(t1.id).tone != "good"


def test_clean_toggle_all_saves_selection(app):
    app.switch_tab("Cleanup")
    app._clean_toggle_all()
    first = all(i.checked for i in app.clean_list.items)
    app._clean_toggle_all()
    assert all(i.checked for i in app.clean_list.items) is (not first)
    assert len(app.settings["clean_targets"]) == (0 if first else len(app.clean_list.items))


def test_speed_render_groups_tiles_and_score(app):
    from mrdcln import optimizer
    S = optimizer.Suggestion
    suggs = [S("a", "A", "", "High", "clean", True), S("b", "B", "", "Medium", None),
             S("c", "C", "", "Low", "power_balanced", True)]
    snap = optimizer.Snapshot(ram_total=8 * 1024 ** 3, ram_used_pct=91, disk_total=100, disk_free=50,
                              startup_count=3, uptime_hours=5)
    app.switch_tab("Speed up")
    app._render_suggestions(snap, suggs, [])
    keys = [i.key for i in app.sugg_list.items]
    assert keys == ["hdr_High", "s0", "hdr_Medium", "s1", "hdr_Low", "s2"]
    assert app.speed_score.cget("text") == str(100 - 25 - 4)          # an info suggestion (no action) doesn't lower the score
    assert app.speed_tiles["ram"][0].cget("text") == "%91"
    assert app.speed_tiles["ram"][0].cget("text_color") == app.pal["warn"]
    app._speed_mark_applied({id(suggs[0]): True, id(suggs[2]): False})
    assert app.sugg_list.get("s0").right == "dry run"                  # fixture dry_run=True
    assert app.sugg_list.get("s2").tone == "warn"


def test_theme_cards_mark_selection_and_follow_theme(app):
    app.switch_tab("Theme")
    app.update()
    assert set(app._theme_cards) == set(__import__("mrdcln.gui", fromlist=["THEMES"]).THEMES)
    app._pick_theme("Cyber")
    cards = app._theme_cards
    assert cards["Cyber"]["mark"].cget("text") == "✓ Selected"
    assert cards["Cyber"]["card"].cget("border_color") == app.pal["accent"]
    assert cards["Purple"]["mark"].cget("text") == ""
    app.apply_theme("Ocean")                                 # a direct theme change refreshes the cards too
    assert cards["Ocean"]["mark"].cget("text") == "✓ Selected"


def test_canvaslist_hover_moves_highlight_without_rerender(app):
    app.switch_tab("Settings")
    app.update()
    lst = app.set_list
    lst.render()
    calls = []
    orig = lst.render
    lst.render = lambda: calls.append(1) or orig()
    tog = lst.get("dry_run")
    act = next(it for it in lst.items if it.kind == "action")
    lst._set_hover(tog)
    assert lst.canvas.itemcget(lst._hl, "state") == "normal"
    lst._set_hover(act)                                      # the action button switches to its hover color
    shape, normal, hover = lst._shapes[act.key]
    assert lst.canvas.itemcget(shape, "fill") == hover
    lst._set_hover(None)
    assert lst.canvas.itemcget(lst._hl, "state") == "hidden"
    assert lst.canvas.itemcget(shape, "fill") == normal
    assert calls == []                                       # hover doesn't redraw the whole list
    lst.render = orig


def test_page_header_has_tab_icon(app):
    from mrdcln import gui
    tiles = [w for w, role in app.themed if role == "headicon"]
    assert len(tiles) == len(gui.TAB_NAMES)


def test_debloat_summary_and_category_counts(app):
    app._db_clear()
    assert app.db_count.cget("text") == "0" and app.db_btn_apply.cget("state") == "disabled"
    app._db_select_perf()
    feats, apps = app._db_selection()
    assert app.db_count.cget("text") == str(len(feats) + len(apps))
    assert app.db_btn_apply.cget("state") == "normal"
    counts = sum(int(it.right) for it in app.db_nav.items if it.key.startswith("nav:") and it.right)
    assert counts == len(feats)                      # category counters match the selection
    app._db_show("__apps__")
    assert app.db_nav.get("nav:__apps__").checked


def test_repair_status_card_shows_result(app):
    app.switch_tab("Repair")
    assert app._rep_start("sfc", "SFC scan")
    assert app.rep_bar.grid_info() and "running" in app.rep_list.get("sfc").right
    app._rep_result("sfc", "SFC scan", False, "✖ Exit code 2.")
    assert not app.rep_bar.grid_info()
    assert app.rep_list.get("sfc").tone == "warn" and "failed" in app.rep_title.cget("text")


def wait_idle(app, timeout=5.0):
    """Waits for the run_bg job and its done callback (UI queue) to finish."""
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.update()
        if not app.busy and app._ui_queue.empty():
            app.update()
            return
        time.sleep(0.02)
    raise TimeoutError("background job did not finish")


def test_run_bg_reenables_debloat_apply(app):
    app.busy = True
    app._db_select_perf()
    assert app.db_btn_apply.cget("state") == "disabled"
    app.busy = False
    app.run_bg(lambda: None)
    wait_idle(app)
    assert app.db_btn_apply.cget("state") == "normal"


def test_scan_clean_analyze_errors_reset_summary(app, monkeypatch):
    from mrdcln import cleaner, optimizer

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(app, "error", lambda m: None)
    monkeypatch.setattr(cleaner, "scan", boom)
    monkeypatch.setattr(cleaner, "clean", boom)
    monkeypatch.setattr(optimizer, "collect_snapshot", boom)
    app.switch_tab("Cleanup")
    app.do_scan()
    wait_idle(app)
    assert app.clean_title.cget("text") == "Scan failed"
    for it in app.clean_list.items:
        it.checked = it.key == cleaner.TARGETS[0].id
    app.do_clean()
    wait_idle(app)
    assert app.clean_title.cget("text") == "Cleanup failed"
    app.do_analyze()
    wait_idle(app)
    assert app.speed_title.cget("text") == "Analysis failed"
    assert "Checking" not in app.speed_summary.cget("text")


def test_clean_freed_marks_only_cleaned_targets(app):
    from mrdcln import cleaner
    MB = 1024 * 1024
    t0, t1 = cleaner.TARGETS[0], cleaner.TARGETS[1]
    app.switch_tab("Cleanup")
    app._show_sizes([cleaner.ScanResult(t0, 1, 50 * MB, True), cleaner.ScanResult(t1, 1, 10 * MB, True)],
                    before={t0.id: 300 * MB, t1.id: 100 * MB}, cleaned={t0.id})
    assert app.clean_list.get(t0.id).tone == "good"
    assert "cleaned" not in app.clean_list.get(t1.id).right


def test_debloat_run_exception_shows_rc_text(app, monkeypatch):
    from mrdcln import conflicts, debloat, maintenance

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(debloat, "run", boom)
    monkeypatch.setattr(conflicts, "detect", lambda: [])
    monkeypatch.setattr(app, "ask", lambda m: True)
    monkeypatch.setattr(app, "error", lambda m: None)
    app._db_select_perf()
    app._db_apply()
    wait_idle(app)
    sub = app.db_sub.cget("text")
    assert "None" not in sub and maintenance.rc_text(-1) in sub


def test_apply_safe_skips_already_applied(app, monkeypatch):
    from mrdcln import optimizer
    S = optimizer.Suggestion
    suggs = [S("a", "A", "", "High", "clean", True), S("c", "C", "", "Low", "power_balanced", True)]
    snap = optimizer.Snapshot(ram_total=8 * 1024 ** 3, ram_used_pct=50, disk_total=100, disk_free=50,
                              startup_count=3, uptime_hours=5)
    app.switch_tab("Speed up")
    app._render_suggestions(snap, suggs, [])
    app.settings["dry_run"] = False
    try:
        app._speed_mark_applied({id(suggs[0]): True})
    finally:
        app.settings["dry_run"] = True
    got = []
    monkeypatch.setattr(app, "do_apply", lambda ss: got.append(list(ss)))
    app.do_apply_safe()
    assert got == [[suggs[1]]]
    app._render_suggestions(snap, suggs, [])          # re-analysis: tracking is reset
    app.do_apply_safe()
    assert got[-1] == suggs


def test_debloat_marks_already_applied_without_checking(app):
    feat = next(it for it in app.db_list.items if it.kind == "check" and it.data.get("feature"))
    fid = feat.data["feature"]
    app._db_mark_applied({fid: True})
    assert feat.right.startswith("✔ applied")
    assert not feat.checked
    app._db_mark_applied({fid: False})
    assert "applied" not in feat.right


def test_debloat_success_clears_selection(app):
    app._db_select_defaults()
    assert app._db_selection()[0]
    app._db_finish(0, dry=False)
    assert app._db_selection() == ([], [])
    assert app.db_btn_apply.cget("state") == "disabled"
    assert app.db_title.cget("text") == "changes applied"


def test_debloat_dry_run_keeps_selection_and_says_nothing_changed(app):
    app._db_select_defaults()
    app._db_finish(0, dry=True)
    assert app._db_selection()[0]
    assert "nothing was changed" in app.db_sub.cget("text")


def test_selection_change_while_busy_keeps_status_text(app):
    app.busy = True
    app.clean_title.configure(text="Cleaning…")
    app._clean_sizes = {"user_temp": 1024}
    app._clean_refresh()
    assert app.clean_title.cget("text") == "Cleaning…"
    app.db_title.configure(text="applying…")
    app._db_refresh()
    assert app.db_title.cget("text") == "applying…"
    app.busy = False


def test_update_busy_check_comes_before_confirmation(app, monkeypatch):
    from mrdcln.widgets import Item
    pkg = type("P", (), {"id": "x.y", "current": "1", "available": "2"})()
    app.upd_list.set_items([Item("pkg:x", "check", "X", checked=True, data={"pkg": pkg})])
    app.settings.data["dry_run"] = False
    asked = []
    monkeypatch.setattr(app, "ask", lambda msg: asked.append(msg) or True)
    monkeypatch.setattr(app, "warn", lambda msg: None)
    app.busy = True
    app._upd_selected()
    app.busy = False
    assert asked == []


def test_update_shows_download_size_and_progress(app, monkeypatch):
    from mrdcln import maintenance
    seen = []

    def fake_upgrade(pid, log, progress, **kw):   # runs on the worker thread: no Tk calls here
        mb = 1024 ** 2
        import time
        for done in (0, 10, 25):
            progress(maintenance.Progress(done=done * mb, total=25 * mb))
            time.sleep(0.2)                    # the GUI repaints at most every 0.15 s
        return 0
    monkeypatch.setattr(maintenance, "upgrade_one", fake_upgrade)
    real_status = app._upd_status
    monkeypatch.setattr(app, "_upd_status", lambda *a, **k: (seen.append(a[2]), real_status(*a, **k)))
    monkeypatch.setattr(app, "ask", lambda msg: True)
    app.settings.data["dry_run"] = False
    app.switch_tab("Updates")
    app._upd_render(_fake_check("A.A"))
    app._upd_selected()
    wait_idle(app)
    it = app.upd_list.get("pkg:A.A")
    assert it.right == "✔ 2.0 · 25.0 MB" and it.tone == "good"
    assert "25.0 MB downloaded" in app.upd_sub.cget("text")
    assert any("Downloading 10.0 MB / 25.0 MB (40%)" in sub for sub in seen)
    assert any("installing" in sub and "UAC" in sub for sub in seen)       # whole installer on disk: install phase


def test_update_list_shows_download_sizes(app, monkeypatch):
    from mrdcln import maintenance
    monkeypatch.setattr(maintenance, "installer_size", lambda pid, ver="": 288976160 if pid == "A.A" else None)
    app.switch_tab("Updates")
    app._upd_render(_fake_check("A.A", "B.B"))
    end = __import__("time").monotonic() + 5
    while __import__("time").monotonic() < end and "size unknown" not in app.upd_list.get("pkg:B.B").sub:
        app.update()
    assert "download 275.6 MB" in app.upd_list.get("pkg:A.A").sub
    assert "size unknown" in app.upd_list.get("pkg:B.B").sub
    assert "Total download ≈ 275.6 MB" in app.upd_sub.cget("text")
