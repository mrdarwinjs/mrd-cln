"""safety.py: system files can never be deleted."""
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
        p.write_text("data" * 100)
        if old:
            t = time.time() - 10 * 86400
            os.utime(p, (t, t))
    return root


# ------------------------------------------------------------ real system paths
@pytest.mark.skipif(not WIN, reason="Windows")
@pytest.mark.parametrize("rel", [
    r"System32\kernel32.dll", r"System32\ntdll.dll", r"System32\drivers\etc\hosts", r"System32\config\SYSTEM",
    r"SysWOW64\kernel32.dll", r"WinSxS", r"Fonts\arial.ttf", r"explorer.exe", r"Installer", r"Boot",
    r"SoftwareDistribution", r"Prefetch",
])
def test_real_system_paths_never_deletable(rel, tmp_path):
    path = os.path.join(SR, rel)
    ok, why = safety.is_deletable(path, [tmp_path])
    assert not ok, f"{path} looks deletable!"
    # Rejected even when the system folders themselves are given as cleanup roots.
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
        pytest.skip("folder not found")
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(path)


@pytest.mark.skipif(not WIN, reason="Windows")
def test_windows_temp_is_valid_root_but_windows_is_not():
    wt = os.path.join(SR, "Temp")
    if os.path.isdir(wt):
        safety.validate_clean_root(wt)
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(SR)


# ------------------------------------------------------------------- logic
def test_root_itself_never_deleted(tmp_path):
    root = make_tree(tmp_path / "temp")
    ok, _ = safety.is_deletable(root, [root])
    assert not ok
    stats = safety.safe_clean_root(root)
    assert root.is_dir(), "The cleanup root must not be deleted"
    assert stats.files == 3
    assert list(root.iterdir()) == []


def test_outside_allowed_root_rejected(tmp_path):
    root = make_tree(tmp_path / "temp")
    other = tmp_path / "documents"
    other.mkdir()
    f = other / "important.docx"
    f.write_text("x")
    ok, why = safety.is_deletable(f, [root])
    assert not ok and "Outside" in why
    stats = safety.safe_delete_tree(f, [root])
    assert f.exists() and stats.files == 0


def test_dotdot_traversal_rejected(tmp_path):
    root = make_tree(tmp_path / "temp")
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    sneaky = str(root) + os.sep + ".." + os.sep + "secret.txt"
    ok, _ = safety.is_deletable(sneaky, [root])
    assert not ok
    assert secret.exists()


@pytest.mark.skipif(not WIN, reason="Windows junction")
def test_junction_escape_not_followed(tmp_path):
    import _winapi

    root = tmp_path / "temp"
    root.mkdir()
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "data.txt").write_text("do not delete")
    t = time.time() - 10 * 86400
    os.utime(victim / "data.txt", (t, t))
    _winapi.CreateJunction(str(victim), str(root / "link"))
    stats = safety.safe_clean_root(root)
    assert (victim / "data.txt").exists(), "Junction was followed and the target deleted!"
    assert (root / "link").exists()  # the link itself isn't deleted either, it's skipped
    assert stats.files == 0


def test_symlink_escape_not_followed(tmp_path):
    root = tmp_path / "temp"
    root.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("x")
    try:
        os.symlink(victim, root / "link.txt")
    except (OSError, NotImplementedError):
        pytest.skip("no symlink privilege")
    safety.safe_clean_root(root)
    assert victim.exists()


def test_young_files_kept(tmp_path):
    root = tmp_path / "temp"
    root.mkdir()
    old, new = root / "old.tmp", root / "new.tmp"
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
            raise PermissionError("in use")
        return real_remove(p, *a, **k)

    monkeypatch.setattr(os, "remove", locked)
    stats = safety.safe_clean_root(root)
    assert (root / "a" / "b" / "z.dat").exists()
    assert stats.files == 2 and stats.skipped >= 1


def test_hijacked_env_root_rejected(tmp_path, monkeypatch):
    """A critical root like %USERPROFILE% cannot be a cleanup root (with a fake profile)."""
    profile = tmp_path / "profile"
    (profile / "Documents").mkdir(parents=True)
    (profile / "Documents" / "thesis.docx").write_text("x")
    monkeypatch.setenv("USERPROFILE", str(profile))
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(profile)
    with pytest.raises(safety.SafetyError):
        safety.validate_clean_root(profile / "Documents")
    assert (profile / "Documents" / "thesis.docx").exists()


def test_parent_of_critical_rejected(tmp_path, monkeypatch):
    profile = tmp_path / "Users" / "alice"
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
