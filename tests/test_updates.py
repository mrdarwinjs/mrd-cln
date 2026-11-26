"""winget guncelleme tablosu ayristirma ve guncelleme komutlari."""
from mrdcln import maintenance as m

EN = (
    "   - \r   \\ \r                                        \r"
    "Name                               Id                           Version       Available     Source\n"
    "------------------------------------------------------------------------------------------------------\n"
    "Mozilla Firefox (x64 tr)           Mozilla.Firefox              132.0         133.0.3       winget\n"
    "Microsoft Visual C++ 2015-2022 Re… Microsoft.VCRedist.2015+.x64 14.38.33135.0 14.42.34433.0 winget\n"
    "Git                                Git.Git                      2.46.0        2.47.1        winget\n"
    "Uzun Kimlikli Uygulama             Vendor.SomeVeryLongPackageI… 1.0           2.0           winget\n"
    "4 upgrades available.\n"
    "\n"
    "The following packages have an upgrade available, but require explicit targeting for upgrade:\n"
    "Name      Id              Version Available Source\n"
    "--------------------------------------------------\n"
    "Discord   Discord.Discord 1.0.90  1.0.91    winget\n"
)

TR = (
    "Ad                Kimlik             Sürüm    Kullanılabilir Kaynak\n"
    "-------------------------------------------------------------------\n"
    "7-Zip 24.07 (x64) 7zip.7zip          24.07    24.09          winget\n"
    "Notepad++         Notepad++.Notepad++ 8.6.9   8.7.4          winget\n"
    "2 yükseltme kullanılabilir.\n"
)


def test_parse_english_table_with_spinner_and_second_table():
    ups = m.parse_upgrades(EN)
    assert [u.id for u in ups] == ["Mozilla.Firefox", "Microsoft.VCRedist.2015+.x64", "Git.Git",
                                   "Vendor.SomeVeryLongPackageI…", "Discord.Discord"]
    ff = ups[0]
    assert (ff.name, ff.current, ff.available, ff.source) == ("Mozilla Firefox (x64 tr)", "132.0", "133.0.3", "winget")
    assert ups[1].name.endswith("…") and not ups[1].truncated     # ad kisaltmasi sorun degil
    assert ups[3].truncated                                        # kimlik kisaltmasi sorun


def test_parse_turkish_headers():
    ups = m.parse_upgrades(TR)
    assert [(u.id, u.current, u.available) for u in ups] == [("7zip.7zip", "24.07", "24.09"),
                                                            ("Notepad++.Notepad++", "8.6.9", "8.7.4")]


def test_parse_no_table():
    assert m.parse_upgrades("No installed package found matching input criteria.\n") == []


def test_clean_progress_drops_bars_and_spinners():
    assert m.clean_progress("  ██████████████▒▒▒▒  1.00 MB / 2.00 MB") is None
    assert m.clean_progress("  \\ ") is None
    assert m.clean_progress("   - \r  Successfully installed") == "  Successfully installed"


def test_rc_text_hex_for_winget_codes():
    assert m.rc_text(0x8A15002B) == "0x8A15002B"
    assert m.rc_text(-1978335189) == "0x8A15002B"
    assert m.rc_text(1) == "1"


def test_upgrade_cmd_targets_exact_id_silently():
    cmd = m.upgrade_cmd("Git.Git")
    assert cmd[:5] == ["winget", "upgrade", "--id", "Git.Git", "--exact"]
    assert "--silent" in cmd and "--disable-interactivity" in cmd and "--all" not in cmd


def test_check_updates_parses_fake_winget(fake_commands, monkeypatch):
    monkeypatch.setattr(m, "winget_available", lambda: True)
    fake_commands["winget"] = (TR, 0)
    res = m.check_updates()
    assert res.ok and [u.id for u in res.updates] == ["7zip.7zip", "Notepad++.Notepad++"]


def test_check_updates_no_updates_code_is_ok(fake_commands, monkeypatch):
    monkeypatch.setattr(m, "winget_available", lambda: True)
    fake_commands["winget"] = ("No applicable update found.\n", 0x8A15002B)
    res = m.check_updates()
    assert res.ok and res.updates == []


def test_check_updates_real_error_is_reported(fake_commands, monkeypatch):
    monkeypatch.setattr(m, "winget_available", lambda: True)
    fake_commands["winget"] = ("Failed when searching source: winget\n", 0x8A15000F)
    res = m.check_updates()
    assert not res.ok and "0x8A15000F" in res.message and "Failed when searching" in res.message


def test_check_updates_without_winget(monkeypatch):
    monkeypatch.setattr(m, "winget_available", lambda: False)
    res = m.check_updates()
    assert not res.ok and "winget" in res.message
