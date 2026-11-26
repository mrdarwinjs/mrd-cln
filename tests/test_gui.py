"""Arayuz duman testi: tum sekmeler, temalar ve tuval listeleri hatasiz calisir."""
import os

import pytest

pytestmark = pytest.mark.gui


@pytest.fixture
def app(monkeypatch):
    try:
        import customtkinter  # noqa: F401
        from mrdcln import glass, gui, maintenance
    except Exception as exc:
        pytest.skip(f"customtkinter yok: {exc}")
    monkeypatch.setattr(maintenance, "task_exists", lambda: False)
    # testte pencere gorunumu degismesin: DWM cagrilari yapilmaz
    monkeypatch.setattr(glass, "enable", lambda w, *a: False)
    monkeypatch.setattr(glass, "disable", lambda w: None)
    monkeypatch.setattr(glass, "dark_titlebar", lambda *a: None)
    try:
        a = gui.App(dry_run=True)
    except Exception as exc:  # ekran yok (CI)
        if "display" in str(exc).lower():
            pytest.skip("ekran yok")
        raise
    a.withdraw()
    a.update()
    yield a
    a.destroy()


class Ev:
    def __init__(self, x, y):
        self.x, self.y = x, y


def click_item(lst, key):
    """Bir CanvasList satirina gercek tiklama olayi gonderir."""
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
    app.switch_tab("Temizlik")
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
    app._finish_toggle_auto([conflicts.Conflict("CCleaner", "kurulu", "CCleaner")])
    assert app.set_list.get("auto_optimize").checked is False
    assert app.settings["auto_optimize"] is False
    assert shown and "CCleaner" in shown[0][1]


def test_auto_switch_click_does_not_enable_immediately(app, monkeypatch):
    """Anahtara tiklamak, cakisma denetimi bitmeden otomatik modu ACMAZ."""
    from mrdcln import conflicts
    monkeypatch.setattr(conflicts, "detect", lambda: [conflicts.Conflict("Razer Cortex", "çalışıyor", "x")])
    app.switch_tab("Ayarlar")
    app.update()
    click_item(app.set_list, "auto_optimize")
    assert app.set_list.get("auto_optimize").checked is False
    assert app.settings["auto_optimize"] is False


def test_auto_switch_allowed_without_conflict(app):
    app._finish_toggle_auto([])
    assert app.settings["auto_optimize"] is True
    assert app.set_list.get("auto_optimize").checked is True


def test_theme_radio_and_glass_toggle_persist(app):
    app.switch_tab("Tema")
    app.update()
    click_item(app.theme_list, "theme:Mor")
    assert app.settings["theme"] == "Mor" and app.theme_name == "Mor"
    app._toggle_glass(None, False)
    assert app.settings["glass"] is False


def test_settings_saved_to_temp_localappdata(app):
    app._set_theme("Okyanus")
    path = app.settings.path
    assert str(path).startswith(os.environ["LOCALAPPDATA"])
    assert path.exists()


def test_turkish_uppercase():
    from mrdcln.widgets import tr_upper
    assert tr_upper("Otomatik hızlandırma") == "OTOMATİK HIZLANDIRMA"
    assert tr_upper("Güvenlik") == "GÜVENLİK"


def _fake_check(*ids):
    from mrdcln import maintenance
    ups = [maintenance.Upgrade(f"App {i}", i, "1.0", "2.0", "winget") for i in ids]
    return maintenance.UpdateCheck(ups, True)


def test_updates_page_lists_packages_with_versions(app):
    app.switch_tab("Güncellemeler")
    app._upd_render(_fake_check("Git.Git", "Mozilla.Firefox", "Vendor.Long…"))
    app.update()
    pkgs = app._upd_packages()
    assert [p.key for p in pkgs] == ["pkg:Git.Git", "pkg:Mozilla.Firefox", "pkg:Vendor.Long…"]
    assert pkgs[0].right == "1.0  →  2.0" and pkgs[0].checked
    assert not pkgs[2].enabled and not pkgs[2].checked          # kisaltilmis kimlik secilemez
    assert app.upd_count.cget("text") == "3"
    assert app.upd_btn_update.cget("text") == "Seçilenleri güncelle (2)"


def test_updates_toggle_all_and_click(app):
    app.switch_tab("Güncellemeler")
    app._upd_render(_fake_check("A.A", "B.B"))
    app.update()
    app._upd_toggle_all()
    assert not any(p.checked for p in app._upd_packages())
    assert app.upd_btn_update.cget("state") == "disabled"
    click_item(app.upd_list, "pkg:A.A")
    assert app.upd_list.get("pkg:A.A").checked
    assert app.upd_btn_update.cget("text") == "Seçilenleri güncelle (1)"


def test_updates_empty_and_error_states(app):
    from mrdcln import maintenance
    app.switch_tab("Güncellemeler")
    app._upd_render(maintenance.UpdateCheck([], True))
    assert app.upd_title.cget("text") == "Her şey güncel"
    app._upd_render(maintenance.UpdateCheck([], False, "winget bulunamadı."))
    assert app.upd_title.cget("text") == "Denetlenemedi"
    assert app.upd_list.items[0].tone == "warn"


def test_updates_dry_run_does_not_run_winget(app, monkeypatch):
    from mrdcln import maintenance
    called = []
    monkeypatch.setattr(maintenance, "upgrade_one", lambda *a: called.append(a) or 0)
    app.switch_tab("Güncellemeler")
    app._upd_render(_fake_check("A.A"))
    app._upd_selected()
    assert called == [] and "simülasyon" in app.upd_list.get("pkg:A.A").right


def test_updates_progress_bar_hidden_when_idle(app):
    app.switch_tab("Güncellemeler")
    app._upd_progress(0.5)
    app.update()
    assert app.upd_bar.grid_info()
    app._upd_progress(None)
    app.update()
    assert not app.upd_bar.grid_info()

