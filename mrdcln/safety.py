"""System file protection layer.

EVERY file deletion in the app goes through the `safe_delete_*`
functions in this module. Rules:

1. Allowlist: only items INSIDE explicitly allowed cleanup roots (such as
   TEMP) can be deleted. The root itself is never deleted.
2. Blocklist: critical folders such as Windows, System32, WinSxS, Program
   Files and user documents are never deleted, even if allowlisted.
3. Root validation: a cleanup root that points somewhere critical (e.g. a
   corrupted %TEMP% variable pointing to C:\\Windows\\System32) is
   rejected.
4. Links/junctions are not followed. If the real path (realpath) leaves
   the allowed root, the deletion is rejected.
5. Files in use or newer than the age limit are skipped.
"""
from __future__ import annotations

import os
import stat
import time
from dataclasses import dataclass, field
from typing import Iterable, Optional

FILE_ATTRIBUTE_REPARSE_POINT = 0x400


class SafetyError(Exception):
    """An attempt to touch a protected path."""


# --------------------------------------------------------------------------- #
# Path helpers
# --------------------------------------------------------------------------- #
def norm(path) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(str(path))))


def real(path) -> str:
    return norm(os.path.realpath(str(path)))


def is_within(child, parent, strict: bool = True) -> bool:
    c, p = norm(child), norm(parent)
    if c == p:
        return not strict
    return c.startswith(p.rstrip("\\/") + os.sep)


def _env_path(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.environ.get(name) or default
    return value if value else None


def system_drive() -> str:
    return (os.environ.get("SystemDrive") or "C:").rstrip("\\/") + os.sep


def system_root() -> str:
    return _env_path("SystemRoot") or _env_path("windir") or os.path.join(system_drive(), "Windows")


def user_profile() -> Optional[str]:
    return _env_path("USERPROFILE")


# --------------------------------------------------------------------------- #
# Protected folders
# --------------------------------------------------------------------------- #
_WINDOWS_CRITICAL_SUBDIRS = (
    "System32", "SysWOW64", "SysArm32", "WinSxS", "servicing", "Boot", "Fonts",
    "assembly", "Microsoft.NET", "Installer", "SystemApps", "SystemResources",
    "INF", "Panther", "Containers", "ImmersiveControlPanel", "PolicyDefinitions",
    "Resources", "security", "ShellExperiences", "SoftwareDistribution",
    "Prefetch", "WaaS", "Speech", "apppatch", "bcastdvr", "diagnostics",
)

_USER_DATA_SUBDIRS = (
    "Documents", "Desktop", "Pictures", "Videos", "Music", "Downloads",
    "OneDrive", "Favorites", "Contacts", "Saved Games", "Links", "Searches",
    os.path.join("AppData", "Roaming"),
)


def hard_protected_dirs() -> list[str]:
    """Folders inside which NOTHING may be deleted."""
    sr = system_root()
    drive = system_drive()
    dirs = [os.path.join(sr, d) for d in _WINDOWS_CRITICAL_SUBDIRS]
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles",
                "CommonProgramFiles(x86)", "APPDATA", "OneDrive"):
        v = _env_path(var)
        if v:
            dirs.append(v)
    dirs += [os.path.join(drive, "Program Files"), os.path.join(drive, "Program Files (x86)"),
             os.path.join(drive, "System Volume Information"), os.path.join(drive, "Recovery"),
             os.path.join(drive, "EFI"), os.path.join(drive, "Boot")]
    up = user_profile()
    if up:
        dirs += [os.path.join(up, d) for d in _USER_DATA_SUBDIRS]
    return sorted({norm(d) for d in dirs})


def critical_roots() -> list[str]:
    """Paths that can never be deleted themselves or be used as a cleanup root."""
    roots = [system_drive(), system_root(), os.path.join(system_drive(), "Users")]
    for var in ("USERPROFILE", "ProgramData", "ALLUSERSPROFILE", "LOCALAPPDATA", "APPDATA",
                "PUBLIC", "HOMEDRIVE"):
        v = _env_path(var)
        if v:
            roots.append(v)
    return sorted({norm(r) for r in roots} | set(hard_protected_dirs()))


def is_hard_protected(path) -> bool:
    candidates = {norm(path), real(path)}
    return any(is_within(c, hp, strict=False) for c in candidates for hp in hard_protected_dirs())


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def _is_reparse(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT) or stat.S_ISLNK(st.st_mode)


def validate_clean_root(root) -> str:
    """Verifies the cleanup root is safe; returns the normalized real path."""
    if not root:
        raise SafetyError("Empty cleanup root.")
    lexical, resolved = norm(root), real(root)
    if not os.path.isdir(lexical):
        raise SafetyError(f"Folder not found: {root}")
    for candidate in (lexical, resolved):
        if os.path.splitdrive(candidate)[1] in ("", os.sep):
            raise SafetyError(f"A drive root cannot be cleaned: {root}")
        if candidate in critical_roots():
            raise SafetyError(f"A critical system folder cannot be a cleanup root: {root}")
        if is_hard_protected(candidate):
            raise SafetyError(f"Inside a protected system folder: {root}")
        for crit in critical_roots():
            if is_within(crit, candidate, strict=True):
                raise SafetyError(f"Contains a critical folder ({crit}): {root}")
    return resolved


def check_deletable(path, allowed_roots: Iterable) -> None:
    """Raises SafetyError if the deletion is not safe."""
    lexical = norm(path)
    try:
        st = os.lstat(lexical)
    except FileNotFoundError:
        raise SafetyError(f"Path does not exist: {path}")
    except OSError as exc:  # inaccessible path: stay on the safe side (reject)
        raise SafetyError(f"Inaccessible path: {path} ({exc.__class__.__name__})")
    if _is_reparse(st):
        raise SafetyError(f"Links/junctions are not followed: {path}")
    resolved = real(lexical)

    inside = False
    for root in allowed_roots:
        root_real = validate_clean_root(root)
        root_lex = norm(root)
        if is_within(lexical, root_lex, strict=True) and is_within(resolved, root_real, strict=True):
            inside = True
            break
    if not inside:
        raise SafetyError(f"Outside the allowed cleanup area: {path}")
    if is_hard_protected(lexical) or is_hard_protected(resolved):
        raise SafetyError(f"Protected system path: {path}")
    if lexical in critical_roots() or resolved in critical_roots():
        raise SafetyError(f"Critical folder: {path}")


def is_deletable(path, allowed_roots: Iterable) -> tuple[bool, str]:
    try:
        check_deletable(path, list(allowed_roots))
        return True, ""
    except SafetyError as exc:
        return False, str(exc)


# --------------------------------------------------------------------------- #
# Deletion
# --------------------------------------------------------------------------- #
@dataclass
class DeleteStats:
    files: int = 0
    dirs: int = 0
    bytes: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)

    def merge(self, other: "DeleteStats") -> None:
        self.files += other.files
        self.dirs += other.dirs
        self.bytes += other.bytes
        self.skipped += other.skipped
        self.errors += other.errors


def _old_enough(st: os.stat_result, min_age_seconds: float, now: float) -> bool:
    return (now - st.st_mtime) >= min_age_seconds


def safe_delete_file(path, allowed_roots, *, dry_run: bool = False, min_age_seconds: float = 0,
                     now: Optional[float] = None) -> DeleteStats:
    stats = DeleteStats()
    now = time.time() if now is None else now
    roots = list(allowed_roots)
    try:
        check_deletable(path, roots)
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode):
            raise SafetyError(f"Not a regular file: {path}")
        if not _old_enough(st, min_age_seconds, now):
            stats.skipped += 1
            return stats
        if not dry_run:
            os.remove(path)
        stats.files += 1
        stats.bytes += st.st_size
    except SafetyError as exc:
        stats.skipped += 1
        stats.errors.append(str(exc))
    except OSError:
        # File in use / no access: skip silently.
        stats.skipped += 1
    return stats


def safe_delete_tree(path, allowed_roots, *, dry_run: bool = False, min_age_seconds: float = 0,
                     now: Optional[float] = None) -> DeleteStats:
    """Safely deletes a folder from the inside out. Does not follow links."""
    stats = DeleteStats()
    now = time.time() if now is None else now
    roots = list(allowed_roots)
    ok, reason = is_deletable(path, roots)
    if not ok:
        stats.skipped += 1
        stats.errors.append(reason)
        return stats

    def walk(directory: str) -> bool:
        """True: folder was emptied (in dry_run: could be emptied)."""
        empty = True
        try:
            entries = list(os.scandir(directory))
        except OSError:
            stats.skipped += 1
            return False
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                stats.skipped += 1
                empty = False
                continue
            if _is_reparse(st):
                stats.skipped += 1  # link/junction: never follow, never delete
                empty = False
            elif stat.S_ISDIR(st.st_mode):
                if walk(entry.path):
                    if not _remove_dir(entry.path):
                        empty = False
                else:
                    empty = False
            else:
                r = safe_delete_file(entry.path, roots, dry_run=dry_run, min_age_seconds=min_age_seconds, now=now)
                stats.merge(r)
                if r.files == 0:
                    empty = False
        return empty

    def _remove_dir(d: str) -> bool:
        ok_dir, why = is_deletable(d, roots)
        if not ok_dir:
            stats.skipped += 1
            stats.errors.append(why)
            return False
        if dry_run:
            stats.dirs += 1
            return True
        try:
            os.rmdir(d)
            stats.dirs += 1
            return True
        except OSError:
            stats.skipped += 1
            return False

    st = os.lstat(path)
    if stat.S_ISDIR(st.st_mode):
        if walk(norm(path)):
            _remove_dir(norm(path))
    else:
        stats.merge(safe_delete_file(path, roots, dry_run=dry_run, min_age_seconds=min_age_seconds, now=now))
    return stats


def safe_clean_root(root, *, dry_run: bool = False, min_age_seconds: float = 0,
                    pattern: Optional[str] = None) -> DeleteStats:
    """Deletes the CONTENTS of a cleanup root (the root itself stays)."""
    import fnmatch

    stats = DeleteStats()
    try:
        validate_clean_root(root)
    except SafetyError as exc:
        stats.errors.append(str(exc))
        return stats
    now = time.time()
    try:
        entries = list(os.scandir(root))
    except OSError as exc:
        stats.errors.append(f"Could not read: {root} ({exc})")
        return stats
    for entry in entries:
        if pattern and not fnmatch.fnmatch(entry.name.lower(), pattern.lower()):
            continue
        stats.merge(safe_delete_tree(entry.path, [root], dry_run=dry_run,
                                     min_age_seconds=min_age_seconds, now=now))
    return stats


def measure(root, pattern: Optional[str] = None) -> tuple[int, int]:
    """(file count, total bytes) - without following links."""
    import fnmatch

    count = total = 0
    try:
        top = list(os.scandir(root))
    except OSError:
        return 0, 0
    stack = []
    for e in top:
        if pattern and not fnmatch.fnmatch(e.name.lower(), pattern.lower()):
            continue
        stack.append(e)
    while stack:
        e = stack.pop()
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if _is_reparse(st):
            continue
        if stat.S_ISDIR(st.st_mode):
            try:
                stack.extend(os.scandir(e.path))
            except OSError:
                pass
        else:
            count += 1
            total += st.st_size
    return count, total
