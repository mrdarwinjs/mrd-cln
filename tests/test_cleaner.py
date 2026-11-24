"""cleaner.py: gercek temizlik yalnizca izinli kokleri etkiler."""
import os
import time

import pytest

from mrdcln import cleaner


def fill(d, n=3, old=True):
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        p = d / f"f{i}.tmp"
        p.write_bytes(b"0" * 1024)
        if old:
            t = time.time() - 5 * 86400
            os.utime(p, (t, t))


def test_clean_user_temp(tmp_path, monkeypatch):
    temp = tmp_path / "Temp"
    fill(temp)
    monkeypatch.setenv("TEMP", str(temp))
    rep = cleaner.clean([cleaner.TARGETS_BY_ID["user_temp"]], log=lambda m: None)
    assert rep.files == 3 and rep.bytes == 3072
    assert temp.is_dir() and not list(temp.iterdir())


def test_clean_refuses_hijacked_temp_system32(tmp_path, monkeypatch):
    """%TEMP% bozulup System32'yi gosterse bile temizlik reddedilir."""
    sr = os.environ.get("SystemRoot", r"C:\Windows")
    monkeypatch.setenv("TEMP", os.path.join(sr, "System32"))
    logs = []
    rep = cleaner.clean([cleaner.TARGETS_BY_ID["user_temp"]], log=logs.append)
    assert rep.files == 0 and rep.blocked
    assert any("GÜVENLİK" in m for m in logs)


@pytest.mark.parametrize("var", ["SystemRoot", "ProgramData"])
def test_clean_refuses_hijacked_temp_critical(monkeypatch, var):
    val = os.environ.get(var)
    if not val:
        pytest.skip()
    monkeypatch.setenv("TEMP", val)
    rep = cleaner.clean([cleaner.TARGETS_BY_ID["user_temp"]], log=lambda m: None)
    assert rep.files == 0 and rep.blocked


def test_pattern_target_only_matching(tmp_path, monkeypatch):
    explorer = tmp_path / "Microsoft" / "Windows" / "Explorer"
    explorer.mkdir(parents=True)
    keep = explorer / "iconcache_32.db"
    gone = explorer / "thumbcache_256.db"
    for p in (keep, gone):
        p.write_bytes(b"x")
        t = time.time() - 5 * 86400
        os.utime(p, (t, t))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    cleaner.clean([cleaner.TARGETS_BY_ID["thumb_cache"]], log=lambda m: None)
    assert keep.exists() and not gone.exists()


def test_dry_run_changes_nothing(tmp_path, monkeypatch):
    temp = tmp_path / "Temp"
    fill(temp)
    monkeypatch.setenv("TEMP", str(temp))
    rep = cleaner.clean([cleaner.TARGETS_BY_ID["user_temp"]], dry_run=True, log=lambda m: None)
    assert rep.files == 3 and len(list(temp.iterdir())) == 3


def test_recent_files_survive(tmp_path, monkeypatch):
    temp = tmp_path / "Temp"
    fill(temp, old=False)
    monkeypatch.setenv("TEMP", str(temp))
    rep = cleaner.clean([cleaner.TARGETS_BY_ID["user_temp"]], min_age_hours=24, log=lambda m: None)
    assert rep.files == 0 and len(list(temp.iterdir())) == 3


def test_scan_reports_sizes(tmp_path, monkeypatch):
    temp = tmp_path / "Temp"
    fill(temp, n=2)
    monkeypatch.setenv("TEMP", str(temp))
    (r,) = cleaner.scan([cleaner.TARGETS_BY_ID["user_temp"]])
    assert r.available and r.files == 2 and r.bytes == 2048


def test_recycle_bin_off_by_default():
    assert "recycle_bin" not in {t.id for t in cleaner.default_targets()}


def test_targets_never_include_system_caches():
    ids = {t.id for t in cleaner.TARGETS}
    paths = " ".join((t.subpath or "") for t in cleaner.TARGETS).lower()
    for forbidden in ("softwaredistribution", "prefetch", "winsxs", "system32", "installer"):
        assert forbidden not in paths
    assert "windows_update" not in ids


def test_human_size():
    assert cleaner.human_size(0) == "0 B"
    assert cleaner.human_size(1536) == "1.5 KB"
    assert cleaner.human_size(3 * 1024 ** 3) == "3.0 GB"
