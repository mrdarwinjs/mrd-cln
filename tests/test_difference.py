"""Unit tests for the Difference scan: baseline filtering with fake folders and fake registry readers."""
from pathlib import Path

from mrdcln import difference
from mrdcln.difference import Entry


class FakeReg:
    """Stands in for WinRegReader: {(hive, path): [subkeys]} and {(hive, path, name): value}."""

    def __init__(self, keys=None, values=None):
        self.keys = keys or {}
        self.values = values or {}

    def list_subkeys(self, hive, path):
        if (hive, path) not in self.keys:
            raise FileNotFoundError(path)
        return list(self.keys[(hive, path)])

    def read_value(self, hive, path, name):
        try:
            return self.values[(hive, path, name)]
        except KeyError:
            raise FileNotFoundError(name)


HKLM = "HKEY_LOCAL_MACHINE"
HKCU = "HKEY_CURRENT_USER"
HKCR = "HKEY_CLASSES_ROOT"
SYS_ENV = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
UNINSTALL_WOW = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
UNINSTALL_HKCU = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
ENV = {"SystemRoot": r"C:\Windows", "USERPROFILE": r"C:\Users\tester", "ProgramFiles": r"C:\Program Files"}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def test_expand_env_is_case_insensitive_and_keeps_unknown():
    assert difference.expand_env(r"%systemroot%\system32", ENV) == r"C:\Windows\system32"
    assert difference.expand_env(r"%NoSuchVar%\x", ENV) == r"%NoSuchVar%\x"


def test_format_size_kb():
    assert difference.format_size_kb(None) == ""
    assert difference.format_size_kb(0) == ""
    assert difference.format_size_kb(512) == "512 KB"
    assert difference.format_size_kb(2048) == "2.0 MB"
    assert difference.format_size_kb(3 * 1024 * 1024) == "3.00 GB"


# --------------------------------------------------------------------------- #
# Folders
# --------------------------------------------------------------------------- #
def test_folders_keep_only_non_stock(tmp_path: Path):
    pf = tmp_path / "pf"
    for name in ("COMMON FILES", "Microsoft Edge", "Git", "Steam"):
        (pf / name).mkdir(parents=True)
    (pf / "readme.txt").write_text("not a folder")

    found = difference.scan_folders({"ProgramFiles": str(pf)})

    assert sorted(e.name for e in found) == ["Git", "Steam"]
    assert all(e.category == difference.FOLDERS for e in found)
    assert all(e.detail == "Program Files" for e in found)


def test_folders_missing_root_gives_empty(tmp_path: Path):
    assert difference.scan_folders({"ProgramData": str(tmp_path / "nope")}) == []
    assert difference.scan_folders({"AppData": ""}) == []
    assert difference.scan_folders({}) == []


def test_folders_same_folder_twice_is_counted_once(tmp_path: Path):
    appdata = tmp_path / "roaming"
    (appdata / "Discord").mkdir(parents=True)
    found = difference.scan_folders({"AppData": str(appdata), "LocalAppData": str(appdata)})
    assert [e.name for e in found] == ["Discord"]


def test_folders_stock_names_are_per_root(tmp_path: Path):
    local = tmp_path / "local"
    (local / "Microsoft").mkdir(parents=True)
    (local / "Packages").mkdir()
    (local / "Programs").mkdir()
    found = difference.scan_folders({"LocalAppData": str(local)})
    assert [e.name for e in found] == ["Programs"]


# --------------------------------------------------------------------------- #
# PATH
# --------------------------------------------------------------------------- #
def test_path_filters_stock_and_counts_executables(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "tool.exe").write_bytes(b"")
    (bin_dir / "run.BAT").write_text("@echo off")
    (bin_dir / "notes.txt").write_text("not an executable")
    system_path = ";".join([r"%SystemRoot%\system32", r"%SystemRoot%", str(bin_dir)])
    user_path = ";".join([r"%USERPROFILE%\AppData\Local\Microsoft\WindowsApps", r"D:\gone"])
    reader = FakeReg(values={
        (HKLM, SYS_ENV, "Path"): system_path,
        (HKCU, "Environment", "Path"): user_path,
    })

    found = difference.scan_path(reader, ENV)

    assert [e.name for e in found] == [str(bin_dir), r"D:\gone"]
    tool = found[0]
    assert tool.category == difference.PATH
    assert tool.path == str(bin_dir)
    assert tool.detail.startswith("system PATH · 2 executables")
    assert "run.BAT" in tool.detail and "tool.exe" in tool.detail
    assert found[1].detail == "user PATH · folder not found"


def test_path_duplicate_entries_are_listed_once(tmp_path: Path):
    same = str(tmp_path)
    reader = FakeReg(values={(HKLM, SYS_ENV, "Path"): same, (HKCU, "Environment", "Path"): same + ";"})
    assert len(difference.scan_path(reader, ENV)) == 1


def test_path_missing_keys_give_empty():
    assert difference.scan_path(FakeReg(), ENV) == []


# --------------------------------------------------------------------------- #
# Context menu
# --------------------------------------------------------------------------- #
def test_shell_filters_stock_and_resolves_names():
    guid = "{11111111-2222-3333-4444-555555555555}"
    reader = FakeReg(
        keys={
            (HKCR, r"*\shell"): ["pintohome", "7-Zip", "VSCode"],
            (HKCR, r"Directory\shellex\ContextMenuHandlers"): [guid, "EPP"],
        },
        values={
            (HKCR, r"*\shell\VSCode", "MUIVerb"): "Open with Code",
            (HKCR, rf"Directory\shellex\ContextMenuHandlers\{guid}", ""): "",
            (HKCR, f"CLSID\\{guid}", ""): "Some Shell Handler",
        },
    )

    found = difference.scan_shell(reader)

    by_detail = {e.detail: e for e in found}
    assert set(by_detail) == {"All files · 7-Zip", "All files · VSCode", f"Folders (handlers) · {guid}"}
    assert by_detail["All files · VSCode"].name == "Open with Code"
    assert by_detail["All files · 7-Zip"].name == "7-Zip"
    assert by_detail[f"Folders (handlers) · {guid}"].name == "Some Shell Handler"
    assert by_detail["All files · VSCode"].path == r"HKCR\*\shell\VSCode"
    assert all(e.category == difference.SHELL for e in found)


def test_shell_missing_keys_give_empty():
    assert difference.scan_shell(FakeReg()) == []


# --------------------------------------------------------------------------- #
# Programs
# --------------------------------------------------------------------------- #
def test_programs_filter_stock_and_components():
    reader = FakeReg(
        keys={
            (HKLM, UNINSTALL): ["A", "B", "C", "D", "E"],
            (HKLM, UNINSTALL_WOW): ["G"],
            (HKCU, UNINSTALL_HKCU): ["F"],
        },
        values={
            (HKLM, f"{UNINSTALL}\\A", "DisplayName"): "Git",
            (HKLM, f"{UNINSTALL}\\A", "Publisher"): "The Git Development Community",
            (HKLM, f"{UNINSTALL}\\A", "EstimatedSize"): 150000,
            (HKLM, f"{UNINSTALL}\\B", "DisplayName"): "Microsoft Edge",
            (HKLM, f"{UNINSTALL}\\C", "DisplayName"): "Hidden Component",
            (HKLM, f"{UNINSTALL}\\C", "SystemComponent"): 1,
            (HKLM, f"{UNINSTALL}\\D", "Publisher"): "No Name Inc",
            (HKLM, f"{UNINSTALL}\\E", "DisplayName"): "Git",
            (HKCU, f"{UNINSTALL_HKCU}\\F", "DisplayName"): "Microsoft OneDrive",
            (HKLM, f"{UNINSTALL_WOW}\\G", "DisplayName"): "Microsoft Visual C++ 2015 Redistributable (x64)",
            (HKLM, f"{UNINSTALL_WOW}\\G", "Publisher"): "Microsoft Corporation",
            (HKLM, f"{UNINSTALL_WOW}\\G", "EstimatedSize"): 20000,
        },
    )

    found = difference.scan_programs(reader)

    assert [e.name for e in found] == ["Git", "Microsoft Visual C++ 2015 Redistributable (x64)"]
    git, vcredist = found
    assert git.detail == "The Git Development Community · 146.5 MB"
    assert git.path == f"{HKLM}\\{UNINSTALL}\\A"
    assert vcredist.detail == "Microsoft Corporation · 19.5 MB"
    assert all(e.category == difference.PROGRAMS for e in found)


def test_programs_without_publisher_or_size():
    reader = FakeReg(keys={(HKCU, UNINSTALL_HKCU): ["X"]},
                     values={(HKCU, f"{UNINSTALL_HKCU}\\X", "DisplayName"): "Plain Tool"})
    found = difference.scan_programs(reader)
    assert found == [Entry(difference.PROGRAMS, "Plain Tool", "no publisher info",
                           f"{HKCU}\\{UNINSTALL_HKCU}\\X")]


# --------------------------------------------------------------------------- #
# Entry point and safety
# --------------------------------------------------------------------------- #
def test_scan_with_nothing_available_returns_empty_lists():
    result = difference.scan(reader=FakeReg(), folder_roots={}, env={})
    assert result == {difference.FOLDERS: [], difference.PATH: [], difference.SHELL: [],
                      difference.PROGRAMS: []}


def test_scan_survives_a_broken_reader():
    class Broken:
        def list_subkeys(self, hive, path):
            raise RuntimeError("boom")

        def read_value(self, hive, path, name):
            raise RuntimeError("boom")

    result = difference.scan(reader=Broken(), folder_roots={}, env={})
    assert set(result) == set(difference.CATEGORIES)
    assert all(v == [] for v in result.values())


def test_scan_real_machine_returns_all_categories():
    # Read-only: safe to run on any machine, including non-Windows.
    result = difference.scan()
    assert set(result) == set(difference.CATEGORIES)
    assert all(isinstance(v, list) for v in result.values())


def test_difference_module_has_no_write_api():
    src = (Path(difference.__file__)).read_text(encoding="utf-8")
    for banned in ("SetValue", "CreateKey", "DeleteKey", "DeleteValue", "subprocess", "os.remove",
                   "shutil", "startfile", "os.system"):
        assert banned not in src, banned


def test_folder_exe_prefers_app_named_like_folder_and_skips_uninstallers(tmp_path):
    app = tmp_path / "Cool App"
    app.mkdir()
    for n in ("unins000.exe", "setup.exe", "zzhelper.exe", "CoolApp.exe", "other.exe"):
        (app / n).write_bytes(b"MZ")
    assert difference.folder_exe(str(app)).endswith("CoolApp.exe")


def test_folder_exe_looks_one_level_down_and_none_without_exe(tmp_path):
    d = tmp_path / "Tool"
    (d / "bin").mkdir(parents=True)
    (d / "bin" / "tool.exe").write_bytes(b"MZ")
    assert difference.folder_exe(str(d)).endswith("tool.exe")
    empty = tmp_path / "Data"
    empty.mkdir()
    (empty / "notes.txt").write_text("x")
    (tmp_path / "OnlyUninstall").mkdir()
    (tmp_path / "OnlyUninstall" / "uninstall.exe").write_bytes(b"MZ")
    assert difference.folder_exe(str(empty)) is None
    assert difference.folder_exe(str(tmp_path / "OnlyUninstall")) is None
