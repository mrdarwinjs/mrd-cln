"""Disk page: the read-only scanner (diskscan) and the page that shows its result."""
import os
import threading
import time
from types import SimpleNamespace

import pytest

from mrdcln import diskscan


# ----------------------------------------------------------------------------- scanner
def _tree(root):
    root = root / "scan"            # tmp_path itself also holds the guard's LocalAppData folder
    root.mkdir()
    (root / "a").mkdir()
    (root / "a" / "x.bin").write_bytes(b"x" * 100)
    (root / "a" / "y.bin").write_bytes(b"y" * 200)
    (root / "b" / "c").mkdir(parents=True)
    (root / "b" / "c" / "z.bin").write_bytes(b"z" * 50)
    (root / "loose.txt").write_bytes(b"l" * 10)
    (root / "empty").mkdir()
    return root


def test_scan_sizes_children_loose_files_and_top_files(tmp_path):
    res = diskscan.scan_folder(str(_tree(tmp_path)))
    assert res.total == 360 and res.files == 4 and res.errors == 0 and not res.cancelled
    assert [(c.name, c.size, c.files) for c in res.dirs] == [("a", 300, 2), ("b", 50, 1), ("empty", 0, 0)]
    assert (res.loose_size, res.loose_files) == (10, 1)
    assert [s for s, _ in res.top_files] == [200, 100, 50, 10]
    assert os.path.basename(res.top_files[0][1]) == "y.bin"


def test_scan_keeps_only_the_biggest_ten_files(tmp_path):
    tmp_path = tmp_path / "many"
    tmp_path.mkdir()
    for i in range(25):
        (tmp_path / f"f{i:02}.dat").write_bytes(b"1" * (i + 1))
    res = diskscan.scan_folder(str(tmp_path), top_n=10)
    assert [s for s, _ in res.top_files] == list(range(25, 15, -1))
    assert res.loose_files == 25


def test_scan_can_be_cancelled(tmp_path):
    root = _tree(tmp_path)
    stop = threading.Event()
    stop.set()
    res = diskscan.scan_folder(str(root), cancel=stop)
    assert res.cancelled and res.dirs == []


def test_scan_reports_progress(tmp_path):
    root = _tree(tmp_path)
    seen = []
    diskscan.scan_folder(str(root), progress=lambda n, b: seen.append((n, b)), tick=0)
    assert seen and seen[-1] == (4, 360)


class _Entry:
    def __init__(self, path, kind="file", size=0, attrs=0, symlink=False):
        self.path, self.name = path, os.path.basename(path)
        self._kind, self._size, self._attrs, self._symlink = kind, size, attrs, symlink

    def is_symlink(self):
        return self._symlink

    def is_dir(self, follow_symlinks=True):
        return self._kind == "dir"

    def is_file(self, follow_symlinks=True):
        return self._kind == "file"

    def stat(self, follow_symlinks=True):
        return SimpleNamespace(st_size=self._size, st_file_attributes=self._attrs)


class _FakeDisk:
    """scandir replacement over a dict {folder: [entries]}; a folder mapped to None raises OSError."""

    def __init__(self, tree):
        self.tree, self.visited = tree, []

    def __call__(self, path):
        self.visited.append(path)
        entries = self.tree.get(path)
        if entries is None:
            raise PermissionError(path)
        return _Listing(entries)


class _Listing(list):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_scan_never_follows_links_junctions_or_unreadable_folders():
    disk = _FakeDisk({
        "R": [_Entry("R\\real", "dir"), _Entry("R\\link", "dir", symlink=True),
              _Entry("R\\junction", "dir", attrs=diskscan.REPARSE_POINT), _Entry("R\\locked", "dir")],
        "R\\real": [_Entry("R\\real\\f", size=7), _Entry("R\\real\\filelink", size=999, symlink=True)],
        "R\\link": [_Entry("R\\link\\big", size=10 ** 9)],
        "R\\junction": [_Entry("R\\junction\\big", size=10 ** 9)],
        "R\\locked": None,
    })
    res = diskscan.scan_folder("R", scandir=disk)
    assert res.total == 7 and res.errors == 1
    assert [c.name for c in res.dirs] == ["real", "locked"]
    assert "R\\link" not in disk.visited and "R\\junction" not in disk.visited


def test_scan_of_an_unreadable_root_counts_an_error():
    res = diskscan.scan_folder("R", scandir=_FakeDisk({"R": None}))
    assert res.errors == 1 and res.dirs == [] and res.total == 0


# ----------------------------------------------------------------------------- helpers
def test_bar_and_parent_within():
    assert diskscan.bar(0.5, 4) == "██░░" and diskscan.bar(0, 4) == "░░░░" and diskscan.bar(1, 4) == "████"
    assert diskscan.bar(0.001, 4) == "█░░░" and diskscan.bar(float("nan"), 4) == "░░░░" and diskscan.bar(7, 2) == "██"
    assert diskscan.parent_within("C:\\a\\b", "C:\\") == "C:\\a"
    assert diskscan.parent_within("C:\\a", "C:\\") == "C:\\"
    assert diskscan.parent_within("C:\\", "C:\\") is None
    assert diskscan.parent_within("D:\\x", "C:\\") is None


def test_system_drive_and_open_in_explorer(tmp_path, monkeypatch):
    monkeypatch.setenv("SystemDrive", "C:")
    assert diskscan.system_drive(["D:\\", "C:\\"]) == "C:\\" and diskscan.system_drive(["D:\\"]) == "D:\\"
    assert diskscan.system_drive([]) == ""
    opened = []
    assert diskscan.open_in_explorer(str(tmp_path), opened.append) is True and opened == [str(tmp_path)]
    assert diskscan.open_in_explorer(str(tmp_path / "missing"), opened.append) is False and len(opened) == 1


def test_fixed_drives_and_usage_do_not_crash():
    drives = diskscan.fixed_drives()
    assert isinstance(drives, list)
    if drives:
        total, used, free = diskscan.drive_usage(drives[0])
        assert total >= used >= 0 and free >= 0
    assert diskscan.drive_usage("Z:\\definitely\\missing") is None


# ----------------------------------------------------------------------------- the page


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
    yield a
    a.destroy()


def _wait_idle(app, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.update()
        if not app.busy and app._ui_queue.empty():
            app.update()
            return
        time.sleep(0.02)
    raise TimeoutError("background job did not finish")


def _fake_result(path):
    return diskscan.ScanResult(
        path=path, total=3000, files=30,
        dirs=[diskscan.Child("Big", os.path.join(path, "Big"), 2000, 20),
              diskscan.Child("Small", os.path.join(path, "Small"), 10, 2)],
        loose_size=990, loose_files=8, errors=2,
        top_files=[(900, os.path.join(path, "Big", "a.iso")), (90, os.path.join(path, "b.log"))])


@pytest.mark.gui
def test_disk_tab_exists_with_drive_summary(app):
    assert "Disk" in app.frames and "Disk" in app.nav
    page = app._disk_page
    app.switch_tab("Disk")
    app.update()
    assert page.root == (diskscan.system_drive(page.drives) if page.drives else "")
    if page.drives:
        assert "free" in page.sub.cget("text") and page.menu.get() == page.root
        assert str(page.btn_scan.cget("state")) == "normal"
    assert str(page.btn_up.cget("state")) == "disabled"                 # at the root there is no 'up'


@pytest.mark.gui
def test_scan_shows_folders_with_sizes_bars_and_largest_files(app, monkeypatch):
    calls = []
    monkeypatch.setattr(diskscan, "scan_folder", lambda p, cancel=None, progress=None, **k: calls.append(p) or _fake_result(p))
    page = app._disk_page
    page.drives, page.root, page.cur = ["X:\\"], "X:\\", "X:\\"
    page.scan()
    _wait_idle(app)
    assert calls == ["X:\\"]
    items = page.list.items
    dirs = [i for i in items if i.key.startswith("d:")]
    assert [i.text for i in dirs] == ["Big", "Small"]
    assert dirs[0].right == "2.0 KB" and dirs[0].action == "Open" and "67%" in dirs[0].sub and "█" in dirs[0].sub
    assert "<1%" in dirs[1].sub                                           # 10 of 3000 bytes
    assert any(i.key == "loose" and i.right == "990 B" for i in items)
    files = [i for i in items if i.key.startswith("f:")]
    assert [i.text for i in files] == ["a.iso", "b.log"] and files[0].right == "900 B"
    assert "Folders (2)" in [i.text for i in items] and "Largest files (2)" in [i.text for i in items]
    assert page.title.cget("text").startswith("2.9 KB in X:") and "2 items could not be read" in page.sub.cget("text")


@pytest.mark.gui
def test_open_drills_down_and_up_goes_back(app, monkeypatch):
    calls = []
    monkeypatch.setattr(diskscan, "scan_folder", lambda p, cancel=None, progress=None, **k: calls.append(p) or _fake_result(p))
    page = app._disk_page
    page.drives, page.root, page.cur = ["X:\\"], "X:\\", "X:\\"
    page.scan()
    _wait_idle(app)
    big = page.list.get("d:X:\\Big")
    big.callback(big)                                                     # the row's «Open» button
    _wait_idle(app)
    assert calls == ["X:\\", "X:\\Big"] and page.cur == "X:\\Big"
    assert page.path.cget("text") == "X:\\Big" and str(page.btn_up.cget("state")) == "normal"
    page.up()
    _wait_idle(app)
    assert calls[-1] == "X:\\" and str(page.btn_up.cget("state")) == "disabled"


@pytest.mark.gui
def test_cancel_stops_the_scan_and_keeps_the_previous_list(app, monkeypatch):
    started = threading.Event()

    def slow_scan(path, cancel=None, progress=None, **k):
        started.set()
        cancel.wait(5)
        return diskscan.ScanResult(path=path, cancelled=cancel.is_set())
    monkeypatch.setattr(diskscan, "scan_folder", slow_scan)
    page = app._disk_page
    page.drives, page.root, page.cur = ["X:\\"], "X:\\", "X:\\"
    before = list(page.list.items)
    page.scan()
    for _ in range(100):
        app.update()
        if started.is_set():
            break
        time.sleep(0.01)
    assert page.scanning and str(page.btn_scan.cget("state")) == "disabled" and page.btn_cancel.winfo_manager()
    page.cancel_scan()
    _wait_idle(app)
    assert page.title.cget("text") == "Scan cancelled" and not page.scanning
    assert page.list.items == before and not page.btn_cancel.winfo_manager()


@pytest.mark.gui
def test_open_in_explorer_uses_the_system_helper_and_warns_for_missing(app, monkeypatch, tmp_path):
    from mrdcln import system
    opened, warned = [], []
    monkeypatch.setattr(system, "open_target", lambda p: opened.append(p))
    monkeypatch.setattr(app, "warn", warned.append)
    page = app._disk_page
    page.cur = str(tmp_path)
    page.open_explorer()
    assert opened == [str(tmp_path)] and warned == []
    page.cur = str(tmp_path / "gone")
    page.open_explorer()
    assert len(opened) == 1 and "Folder not found" in warned[0]
