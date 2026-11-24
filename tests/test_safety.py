"""safety.py: sistem dosyalari asla silinemez."""
import os
import time

import pytest

from mrdcln import safety

SR = os.environ.get("SystemRoot", r"C:\Windows")
WIN = os.name == "nt"


def make_tree(root, old=True):
    (root / "a" / "b").mkdir(parents=True)
    for rel in ("x.tmp", "a/y.log", "a/b/z.dat"):
        p = root / rel
        p.write_text("veri" * 100)
        if old:
            t = time.time() - 10 * 86400
            os.utime(p, (t, t))
    return root


# ------------------------------------------------------------ gercek sistem yollari
@pytest.mark.skipif(not WIN, reason="Windows")
@pytest.mark.parametrize("rel", [
    r"System32\kernel32.dll", r"System32\ntdll.dll", r"System32\drivers\etc\hosts", r"System32\config\SYSTEM",
    r"SysWOW64\kernel32.dll", r"WinSxS", r"Fonts\arial.ttf", r"explorer.exe", r"Installer", r"Boot",
    r"SoftwareDistribution", r"Prefetch",
])
def test_real_system_paths_never_deletable(rel, tmp_path):
    path = os.path.join(SR, rel)
    ok, why = safety.is_deletable(path, [tmp_path])
    assert not ok, f"{path} silinebilir görünüyor!"
    # Sistem klasorlerinin kendisi bile temizlik koku olarak verilse reddedilir.
    ok, _ = safety.is_deletable(path, [os.path.join(SR, "System32"), SR])
    assert not ok


@pytest.mark.skipif(not WIN, reason="Windows")
def test_system_files_are_hard_protected():
    for rel in (r"System32\kernel32.dll", r"SysWOW64", r"WinSxS\x", r"Fonts"):
        assert safety.is_hard_protected(os.path.join(SR, rel))
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    assert safety.is_hard_protected(os.path.join(pf, "x", "y.exe"))


@pytest.mark.skipif(not WIN, reason="Windows")
@pytest.mark.parametrize("root", [
    "SystemDrive", "SystemRoot", "System32", "ProgramFiles", "ProgramData", "USERPROFILE", "Documents", "Users",
])
def test_critical_folders_rejected_as_clean_root(root):
    mapping = {
        "SystemDrive": safety.system_drive(), "SystemRoot": SR, "System32": os.path.join(SR, "System32"),
        "ProgramFiles": os.environ.get("ProgramFiles", r"C:\Program Files"),
        "ProgramData": os.environ.get("ProgramData", r"C:\ProgramData"),
        "USERPROFILE": os.environ.get("USERPROFILE"),
        "Documents": os.path.join(os.environ.get("USERPROFILE", ""), "Documents"),
        "Users": os.path.join(safety.system_drive(), "Users"),
    }
    path = mapping[root]
    if not path or not os.path.isdir(path):
        pytest.skip("klasör yok")
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(path)


@pytest.mark.skipif(not WIN, reason="Windows")
def test_windows_temp_is_valid_root_but_windows_is_not():
    wt = os.path.join(SR, "Temp")
    if os.path.isdir(wt):
        safety.validate_clean_root(wt)
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(SR)


# ------------------------------------------------------------------- mantik
def test_root_itself_never_deleted(tmp_path):
    root = make_tree(tmp_path / "temp")
    ok, _ = safety.is_deletable(root, [root])
    assert not ok
    stats = safety.safe_clean_root(root)
    assert root.is_dir(), "Temizlik kökü silinmemeli"
    assert stats.files == 3
    assert list(root.iterdir()) == []


def test_outside_allowed_root_rejected(tmp_path):
    root = make_tree(tmp_path / "temp")
    other = tmp_path / "belgeler"
    other.mkdir()
    f = other / "onemli.docx"
    f.write_text("x")
    ok, why = safety.is_deletable(f, [root])
    assert not ok and "dışında" in why
    stats = safety.safe_delete_tree(f, [root])
    assert f.exists() and stats.files == 0


def test_dotdot_traversal_rejected(tmp_path):
    root = make_tree(tmp_path / "temp")
    secret = tmp_path / "gizli.txt"
    secret.write_text("x")
    sneaky = str(root) + os.sep + ".." + os.sep + "gizli.txt"
    ok, _ = safety.is_deletable(sneaky, [root])
    assert not ok
    assert secret.exists()


@pytest.mark.skipif(not WIN, reason="Windows junction")
def test_junction_escape_not_followed(tmp_path):
    import _winapi

    root = tmp_path / "temp"
    root.mkdir()
    victim = tmp_path / "kurban"
    victim.mkdir()
    (victim / "veri.txt").write_text("silinmemeli")
    t = time.time() - 10 * 86400
    os.utime(victim / "veri.txt", (t, t))
    _winapi.CreateJunction(str(victim), str(root / "link"))
    stats = safety.safe_clean_root(root)
    assert (victim / "veri.txt").exists(), "Junction takip edilip hedef silindi!"
    assert (root / "link").exists()  # link de silinmez, atlanir
    assert stats.files == 0


def test_symlink_escape_not_followed(tmp_path):
    root = tmp_path / "temp"
    root.mkdir()
    victim = tmp_path / "kurban.txt"
    victim.write_text("x")
    try:
        os.symlink(victim, root / "link.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlink yetkisi yok")
    safety.safe_clean_root(root)
    assert victim.exists()


def test_young_files_kept(tmp_path):
    root = tmp_path / "temp"
    root.mkdir()
    old, new = root / "eski.tmp", root / "yeni.tmp"
    old.write_text("x")
    new.write_text("y")
    t = time.time() - 3 * 86400
    os.utime(old, (t, t))
    stats = safety.safe_clean_root(root, min_age_seconds=24 * 3600)
    assert not old.exists() and new.exists()
    assert stats.files == 1 and stats.skipped == 1


def test_dry_run_deletes_nothing(tmp_path):
    root = make_tree(tmp_path / "temp")
    before = sorted(p for p in root.rglob("*"))
    stats = safety.safe_clean_root(root, dry_run=True)
    assert stats.files == 3 and stats.bytes > 0
    assert sorted(p for p in root.rglob("*")) == before


def test_locked_file_skipped(tmp_path, monkeypatch):
    root = make_tree(tmp_path / "temp")
    real_remove = os.remove

    def locked(p, *a, **k):
        if str(p).endswith("z.dat"):
            raise PermissionError("kullanımda")
        return real_remove(p, *a, **k)

    monkeypatch.setattr(os, "remove", locked)
    stats = safety.safe_clean_root(root)
    assert (root / "a" / "b" / "z.dat").exists()
    assert stats.files == 2 and stats.skipped >= 1


def test_hijacked_env_root_rejected(tmp_path, monkeypatch):
    """%USERPROFILE% gibi kritik bir kok temizlik koku olamaz (sahte profil ile)."""
    profile = tmp_path / "profil"
    (profile / "Documents").mkdir(parents=True)
    (profile / "Documents" / "tez.docx").write_text("x")
    monkeypatch.setenv("USERPROFILE", str(profile))
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(profile)
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(profile / "Documents")
    assert (profile / "Documents" / "tez.docx").exists()


def test_parent_of_critical_rejected(tmp_path, monkeypatch):
    profile = tmp_path / "Users" / "ali"
    profile.mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(profile))
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(tmp_path / "Users")


def test_drive_root_rejected():
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(safety.system_drive())


def test_measure_counts_without_following_links(tmp_path):
    root = make_tree(tmp_path / "temp")
    n, size = safety.measure(root)
    assert n == 3 and size == 3 * 400
