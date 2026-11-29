"""winget upgrade table parsing and upgrade commands."""
from mrdcln import maintenance as m

EN = (
    "   - \r   \\ \r                                        \r"
    "Name                               Id                           Version       Available     Source\n"
    "------------------------------------------------------------------------------------------------------\n"
    "Mozilla Firefox (x64 tr)           Mozilla.Firefox              132.0         133.0.3       winget\n"
    "Microsoft Visual C++ 2015-2022 Re… Microsoft.VCRedist.2015+.x64 14.38.33135.0 14.42.34433.0 winget\n"
    "Git                                Git.Git                      2.46.0        2.47.1        winget\n"
    "App With A Long Id                 Vendor.SomeVeryLongPackageI… 1.0           2.0           winget\n"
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
    assert ups[1].name.endswith("…") and not ups[1].truncated     # a truncated name is fine
    assert ups[3].truncated                                        # a truncated id is a problem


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


def test_parse_progress_download_sizes():
    p = m.parse_progress("  ██████████▒▒▒▒▒▒▒▒▒▒  12.0 MB / 45.5 MB")
    assert p.done == round(12 * 1024 ** 2) and p.total == round(45.5 * 1024 ** 2)
    assert abs(p.fraction - 12 / 45.5) < 1e-6
    # every unit, Turkish decimal comma, line overwritten with \r
    assert m.parse_progress("   - \r  ███▒▒  512 KB / 1,50 GB").total == round(1.5 * 1024 ** 3)
    assert m.parse_progress("  █▒  10 B / 2 TB").total == 2 * 1024 ** 4


def test_parse_progress_percent_and_non_progress():
    p = m.parse_progress("  ████████▒▒▒▒▒▒▒▒▒▒▒▒  40%")
    assert p.percent == 40 and p.total is None and p.fraction == 0.4
    assert m.parse_progress("Successfully installed") is None
    assert m.parse_progress("Found Git [Git.Git] Version 2.47.1") is None
    assert m.parse_progress("Installer 100% verified") is None     # a % without a bar is just text


def test_fmt_size_units():
    assert m.fmt_size(512) == "512 B"
    assert m.fmt_size(1536) == "1.5 KB"
    assert m.fmt_size(45.5 * 1024 ** 2) == "45.5 MB"
    assert m.fmt_size(1.2 * 1024 ** 3) == "1.20 GB"
    assert m.fmt_size(3 * 1024 ** 4) == "3.00 TB"
    assert m.fmt_size(None) == "?"


def test_upgrade_one_reports_progress_and_logs_size_once(monkeypatch):
    lines = ["Found Git [Git.Git] Version 2.47.1",
             "  ██▒▒▒▒▒▒  1.00 MB / 60.0 MB",
             "  ██████▒▒  30.0 MB / 60.0 MB",
             "  ████████  60.0 MB / 60.0 MB",
             "Starting package install...",
             "  ████▒▒▒▒  50%",
             "Successfully installed"]
    monkeypatch.setattr(m, "winget_available", lambda: True)

    def fake_stream(cmd, on_line, timeout=None):
        for ln in lines:
            on_line(ln)
        return 0
    monkeypatch.setattr(m.system, "stream", fake_stream)
    log, prog = [], []
    assert m.upgrade_one("Git.Git", log.append, prog.append) == 0
    assert [round(p.fraction, 2) for p in prog] == [0.02, 0.5, 1.0, 0.5]
    assert log.count("   Download size: 60.0 MB") == 1
    assert not any("█" in ln for ln in log)
    assert "   Successfully installed" in log


def test_parse_progress_ignores_plain_text_with_sizes():
    assert m.parse_progress("Installing 50% of 7 MB / 9 MB done") is None
    assert m.parse_progress("Downloading https://example.com/setup.exe") is None
    assert m.clean_progress("Installing 50% of 7 MB / 9 MB done") is not None


def test_parse_progress_spinner_prefix_and_percent_spacing():
    assert m.parse_progress("\r   \ \r  ██▒▒ 3.0 MB / 9.0 MB").done == 3 * 1024 ** 2
    assert m.parse_progress("  ██▒▒  100 %").percent == 100
    assert m.parse_progress("  ██▒▒  250%").fraction == 1.0


def test_fmt_size_rounding_promotes_unit():
    assert m.fmt_size(1023.96 * 1024) == "1.0 MB"
    assert m.fmt_size(1023.99) == "1.0 KB"


def test_installer_urls_prefers_x64():
    out = ("Installer:\n  Installer Type: exe\n  Installer Url: https://x.test/app-arm64.exe\n"
           "  Installer Url: https://x.test/app-x64.exe\n  Installer SHA256: abc\n")
    assert m.installer_urls(out) == ["https://x.test/app-x64.exe", "https://x.test/app-arm64.exe"]
    assert m.installer_urls("No installer here") == []


def test_installer_size_uses_show_url_and_head(monkeypatch):
    monkeypatch.setattr(m, "winget_available", lambda: True)
    seen = []
    monkeypatch.setattr(m.system, "run", lambda cmd, timeout=None: seen.append(cmd) or m.system.CommandResult(
        0, "  Installer Url: https://x.test/a-x64.exe\n"))
    monkeypatch.setattr(m, "_head_size", lambda url, timeout=10: 288976160 if url.endswith("a-x64.exe") else None)
    assert m.installer_size("A.A", "2.0") == 288976160
    assert "--version" in seen[0] and "2.0" in seen[0]
    monkeypatch.setattr(m.system, "run", lambda cmd, timeout=None: m.system.CommandResult(0, "nothing"))
    assert m.installer_size("A.A") is None


def test_upgrade_one_reads_progress_from_winget_temp_folder(monkeypatch, tmp_path):
    """winget prints no bar into a pipe, so progress comes from the installer growing on disk."""
    import time
    monkeypatch.setattr(m, "winget_available", lambda: True)
    monkeypatch.setenv("TEMP", str(tmp_path))
    folder = tmp_path / "WinGet" / "A.A.2.0"
    folder.mkdir(parents=True)

    def fake_stream(cmd, on_line, timeout=None):
        for n in (10, 40, 100):                       # bytes on disk of a 100-byte installer
            (folder / "setup.exe").write_bytes(b"x" * n)
            time.sleep(0.12)
        on_line("Successfully installed")
        return 0
    monkeypatch.setattr(m.system, "stream", fake_stream)
    log, prog = [], []
    assert m.upgrade_one("A.A", log.append, prog.append, size=100, version="2.0", poll=0.03) == 0
    fr = [p.fraction for p in prog]
    assert fr and fr[-1] == 1.0 and fr == sorted(fr) and 0.1 in fr
    assert "   Download size: 100 B" in log


def test_dir_bytes_missing_folder_is_zero(tmp_path):
    assert m.dir_bytes(str(tmp_path / "nope")) == 0
