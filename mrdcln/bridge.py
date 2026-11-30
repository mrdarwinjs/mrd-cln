"""JSON bridge between the Tauri window (app/) and the Python backend.

One JSON object per line on stdin/stdout:

    -> {"id": 1, "method": "clean.scan", "params": {}}
    <- {"id": 1, "event": "log", "data": "..."}          (zero or more)
    <- {"id": 1, "ok": true, "result": ...}  or  {"id": 1, "ok": false, "error": "..."}

Only the methods registered with @method exist; there is no generic "run this" call.
Parameters are checked here against what the backend itself knows (target ids, the
last update check, ...), and every change goes through the same modules and safety
rules as the other interfaces. Methods that change the system run one at a time.
"""
from __future__ import annotations

import base64
import io
import json
import sys
import threading
import time
from dataclasses import asdict
from typing import Callable, Optional

from . import (APP_NAME, VERSION, cleaner, conflicts, debloat, difference, diskscan, i18n, icons, maintenance,
               optimizer, paths, restore_points, services_mgr, startup_apps, sysinfo, system)
from .i18n import N_
from .settings import DEFAULTS, Settings

# Texts only the Tauri window shows (app/src): marked here so they are part of the catalogs.
WINDOW_TEXTS = (N_("Yes"), N_("No"), N_("Continue?"), N_("Close anyway?"), N_("Search…"), N_("Recommended"),
                N_("Performance"))

# Settings the window may write directly (auto mode has its own method with a conflict check).
WRITABLE = {"theme", "language", "glass", "dry_run", "create_restore_point", "auto_include_debloat",
            "auto_interval_hours", "min_file_age_hours", "clean_targets"}
OPEN_TARGETS = {"taskmgr": "taskmgr.exe", "services": "services.msc", "rstrui": "rstrui.exe",
                "protection": "SystemPropertiesProtection.exe", "storage": "ms-settings:storagesense",
                "startup": "ms-settings:startupapps"}
CHOICES = {"auto_interval_hours": (6, 12, 24, 72, 168), "min_file_age_hours": (1, 6, 24, 72, 168),
           "theme": ("Dark", "Light", "GitHub Dark", "GitHub Light", "Purple", "Cyber", "Ocean"),
           "language": tuple(i18n.CODES)}
REPAIRS = {"dism_fix": maintenance.DISM_RESTORE_CMD, "sfc": maintenance.SFC_CMD,
           "dism_scan": maintenance.DISM_CHECK_CMD}

_METHODS: dict[str, tuple[Callable, bool]] = {}


def method(name: str, exclusive: bool = False):
    """Registers a callable method. exclusive: changes the system, so only one at a time."""
    def wrap(fn):
        _METHODS[name] = (fn, exclusive)
        return fn
    return wrap


class Bridge:
    def __init__(self, settings: Settings, send: Callable[[dict], None]):
        self.settings = settings
        self._send = send
        self._busy = threading.Lock()
        self._bridge: Optional[debloat.Win11Debloat] = None
        self._suggestions: list = []
        self._updates: dict = {}
        self._cpu = sysinfo.CpuMeter()
        self._disk_cancel = threading.Event()

    @property
    def win11(self) -> debloat.Win11Debloat:
        if self._bridge is None:
            self._bridge = debloat.Win11Debloat()
        return self._bridge

    def emit(self, req_id, event: str, data) -> None:
        self._send({"id": req_id, "event": event, "data": data})

    def handle(self, request: dict) -> None:
        """Runs one request and always answers it."""
        req_id = request.get("id") if isinstance(request, dict) else None
        try:
            name, params = request["method"], request.get("params") or {}
            if name not in _METHODS:
                raise ValueError(f"Unknown method: {name}")
            fn, exclusive = _METHODS[name]
            if exclusive and not self._busy.acquire(blocking=False):
                raise RuntimeError("Another task is still running, please wait.")
            try:
                result = fn(self, Call(self, req_id), **params)
            finally:
                if exclusive:
                    self._busy.release()
            self._send({"id": req_id, "ok": True, "result": result})
        except Exception as exc:
            self._send({"id": req_id, "ok": False, "error": str(exc) or type(exc).__name__})


class Call:
    """Per-request context: lets a method stream log lines and progress to the window."""

    def __init__(self, bridge: Bridge, req_id):
        self.bridge, self.id = bridge, req_id

    def log(self, msg: str) -> None:
        if msg is not None:
            self.bridge.emit(self.id, "log", str(msg))

    def progress(self, data: dict) -> None:
        self.bridge.emit(self.id, "progress", data)


def _icon(png: Optional[bytes]) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii") if png else ""


def _require_admin() -> None:
    if not system.is_admin():
        raise PermissionError("This operation requires administrator rights.")


# ---------------------------------------------------------------- general
@method("hello")
def hello(b: Bridge, call: Call):
    version, build = sysinfo.windows_name()
    try:
        w11 = b.win11.version
    except Exception:
        w11 = ""
    return {"app": APP_NAME, "version": VERSION, "admin": system.is_admin(), "windows": version, "build": build,
            "win11debloat": w11, "settings": {k: b.settings[k] for k in DEFAULTS},
            "languages": [{"code": c, "name": i18n.lang_name(c)} for c in i18n.CODES], "data_dir": str(paths.data_dir())}


@method("i18n")
def catalog(b: Bridge, call: Call, code: str):
    i18n.set_language(code)
    return {"code": i18n.current(), "strings": i18n._load(i18n.current())}


@method("settings.set")
def settings_set(b: Bridge, call: Call, key: str, value):
    if key not in WRITABLE:
        raise ValueError(f"This setting can't be written: {key}")
    default = DEFAULTS[key]
    if key == "clean_targets":
        value = [t for t in value if t in cleaner.TARGETS_BY_ID]
    elif isinstance(default, bool):
        value = bool(value)
    elif value not in CHOICES[key]:
        raise ValueError(f"Not an allowed value for {key}: {value!r}")
    b.settings[key] = value
    return value


@method("open")
def open_target(b: Bridge, call: Call, target: str):
    if target == "data":
        system.open_target(str(paths.data_dir()))
    else:
        system.open_target(OPEN_TARGETS[target])
    return True


@method("conflicts")
def conflict_list(b: Bridge, call: Call):
    return [{"program": c.program, "how": c.how, "detail": c.detail} for c in conflicts.detect()]


@method("dashboard")
def dashboard(b: Bridge, call: Call):
    mem = sysinfo.memory_status()
    usage = sysinfo.drive_usage()
    up = sysinfo.uptime_seconds()
    return {"memory": {"used": mem.used, "total": mem.total, "percent": mem.percent} if mem else None,
            "cpu": b._cpu.sample(),
            "drive": {"label": sysinfo.drive_label(), "used": usage[0], "total": usage[1]} if usage else None,
            "uptime": sysinfo.split_uptime(up) if up is not None else None,
            "startup": sysinfo.startup_count(),
            "last_clean": b.settings["last_clean"], "last_speed": b.settings["last_speed"],
            "last_update_check": b.settings["last_update_check"]}


# ---------------------------------------------------------------- cleanup
def _scan_rows(b: Bridge):
    selected = {t.id for t in cleaner.default_targets(b.settings["clean_targets"])}
    return [{"id": r.target.id, "name": r.target.name, "description": r.target.description,
             "admin": r.target.needs_admin, "selected": r.target.id in selected, "files": r.files, "bytes": r.bytes,
             "available": r.available, "reason": r.reason} for r in cleaner.scan(cleaner.TARGETS)]


@method("clean.targets")
def clean_targets(b: Bridge, call: Call):
    selected = {t.id for t in cleaner.default_targets(b.settings["clean_targets"])}
    return [{"id": t.id, "name": t.name, "description": t.description, "admin": t.needs_admin,
             "selected": t.id in selected} for t in cleaner.TARGETS]


@method("clean.scan")
def clean_scan(b: Bridge, call: Call):
    return _scan_rows(b)


@method("clean.run", exclusive=True)
def clean_run(b: Bridge, call: Call, ids: list):
    targets = [t for t in cleaner.TARGETS if t.id in set(ids)]
    if not targets:
        raise ValueError("No area is selected.")
    report = cleaner.clean(targets, dry_run=b.settings["dry_run"], min_age_hours=b.settings["min_file_age_hours"],
                           log=call.log)
    if not report.dry_run:
        b.settings["last_clean"] = {"time": time.time(), "bytes": int(report.bytes), "files": int(report.files)}
    return {"files": report.files, "bytes": report.bytes, "skipped": report.skipped, "dry_run": report.dry_run,
            "rows": _scan_rows(b)}


# ---------------------------------------------------------------- speed up
@method("speed.analyze")
def speed_analyze(b: Bridge, call: Call):
    snap = optimizer.collect_snapshot(b.settings)
    b._suggestions = optimizer.suggest(snap)
    score = optimizer.score(b._suggestions)
    b.settings["last_speed"] = {"time": time.time(), "score": score}
    return {"score": score,
            "ram": snap.ram_used_pct, "disk_free": snap.disk_free_pct, "junk": snap.junk_bytes,
            "startup": snap.startup_count, "uptime_hours": snap.uptime_hours,
            "suggestions": [{"index": i, "title": s.title, "detail": s.detail, "impact": s.impact,
                             "action": s.action, "auto_safe": s.auto_safe} for i, s in enumerate(b._suggestions)]}


@method("speed.apply", exclusive=True)
def speed_apply(b: Bridge, call: Call, indices: list):
    results = {}
    for i in indices:
        if not isinstance(i, int) or not 0 <= i < len(b._suggestions):
            raise ValueError("Analyze again: the suggestion list has changed.")
        s = b._suggestions[i]
        if s.action in ("debloat", "power_balanced", "power_high") and not b.settings["dry_run"]:
            _require_admin()
        call.log(f"» {s.title}")
        results[str(i)] = bool(optimizer.apply_suggestion(s, settings=b.settings, log=call.log,
                                                          bridge=b.win11 if s.action == "debloat" else None))
    return {"results": results, "dry_run": b.settings["dry_run"]}


# ---------------------------------------------------------------- startup, services, difference
@method("startup.list")
def startup_list(b: Bridge, call: Call):
    items = startup_apps.scan()
    startup_apps.fill_publishers(items)
    return [{"key": i.key, "name": i.name, "publisher": i.publisher, "command": i.command, "location": i.location,
             "enabled": i.enabled, "icon": _icon(icons.png_for(i.exe)) if i.exe else ""} for i in items]


@method("services.list")
def services_list(b: Bridge, call: Call):
    from .pages.services import EXPLAIN
    return [{"name": s.name, "display": s.display, "description": s.description, "start": s.start_id,
             "state": s.state, "third_party": s.third_party, "explain": EXPLAIN.get(s.name, ""),
             "known": s.name in services_mgr.KNOWN} for s in services_mgr.list_services()]


@method("difference.scan")
def difference_scan(b: Bridge, call: Call):
    result = difference.scan()
    out = []
    for cat in difference.CATEGORIES:
        entries = []
        for e in result.get(cat, []):
            png = None
            if cat == difference.PROGRAMS and e.icon:
                png = icons.png_for(e.icon)
            elif cat == difference.FOLDERS:
                exe = difference.folder_exe(e.path)
                png = (icons.png_for(exe) if exe else None) or icons.folder_png()
            entries.append({"name": e.name, "detail": e.detail, "icon": _icon(png)})
        out.append({"id": cat, "title": difference.CATEGORY_TITLES[cat], "entries": entries})
    return out


# ---------------------------------------------------------------- disk (read-only)
@method("disk.drives")
def disk_drives(b: Bridge, call: Call):
    out = []
    for root in diskscan.fixed_drives():
        usage = diskscan.drive_usage(root)
        out.append({"root": root, "total": usage[0] if usage else 0, "free": usage[2] if usage else 0})
    return out


@method("disk.scan")
def disk_scan(b: Bridge, call: Call, path: str):
    import os
    if not any(os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(d))
               for d in diskscan.fixed_drives()):
        raise ValueError("Only folders on a local drive can be scanned.")
    b._disk_cancel.set()                      # a newer scan replaces the running one
    b._disk_cancel = cancel = threading.Event()
    res = diskscan.scan_folder(path, cancel=cancel,
                               progress=lambda files, size: call.progress({"files": files, "bytes": size}))
    return {"path": path, "total": res.total, "files": res.files, "errors": res.errors, "cancelled": res.cancelled,
            "seconds": res.seconds, "loose_size": res.loose_size, "loose_files": res.loose_files,
            "dirs": [asdict(c) for c in res.dirs],
            "top_files": [{"size": size, "path": name} for size, name in res.top_files]}


@method("disk.cancel")
def disk_cancel(b: Bridge, call: Call):
    b._disk_cancel.set()
    return True


@method("disk.open")
def disk_open(b: Bridge, call: Call, path: str):
    return diskscan.open_in_explorer(path)


# ---------------------------------------------------------------- debloat
@method("debloat.catalog")
def debloat_catalog(b: Bridge, call: Call):
    w, build = b.win11, system.windows_build()
    applied = w.applied_states()
    features = [{"id": f.id, "category": f.category_id, "label": f.label, "group": f.group_id, "risky": f.risky,
                 "warning": debloat.RISKY_FEATURES.get(f.id, ""), "reboot": f.requires_reboot,
                 "applied": bool(applied.get(f.id))} for f in w.features.values() if f.supported_on(build)]
    ids = {f["id"] for f in features}
    return {"version": w.version,
            "categories": [{"id": cid, "label": label} for cid, label in w.categories],
            "features": features,
            "groups": [{"id": g.id, "category": g.category_id, "label": g.label,
                        "options": [{"id": fid, "label": label} for fid, label in g.options if fid in ids]}
                       for g in w.groups.values()],
            "apps": [{"id": a.id, "name": a.name, "description": a.description, "recommendation": a.recommendation,
                      "default": a.selected_by_default} for a in w.apps.values()],
            "defaults": [x for x in w.defaults if x in ids],
            "performance": [x for x in w.performance_preset() if x in ids]}


@method("debloat.apply", exclusive=True)
def debloat_apply(b: Bridge, call: Call, features: list, apps: list):
    feats, app_list = b.win11.validate(features, apps)
    if not feats and not app_list:
        raise ValueError("No changes selected.")
    dry = b.settings["dry_run"]
    if not dry:
        _require_admin()
    rc = debloat.run(b.win11, feats, app_list, restore_point=b.settings["create_restore_point"], dry_run=dry,
                     log=call.log)
    return {"rc": rc, "rc_text": maintenance.rc_text(rc), "dry_run": dry}


@method("debloat.original")
def debloat_original(b: Bridge, call: Call):
    import subprocess
    _require_admin()
    system._popen(b.win11.gui_command(b.win11.runtime_copy()), stdin=subprocess.DEVNULL)
    return True


# ---------------------------------------------------------------- repair and restore points
@method("repair.run", exclusive=True)
def repair_run(b: Bridge, call: Call, tool: str):
    cmd = REPAIRS[tool]
    _require_admin()
    if b.settings["dry_run"]:
        call.log("[DRY RUN] " + " ".join(cmd))
        return {"rc": 0, "rc_text": "0", "dry_run": True}
    rc = maintenance.run_repair(cmd, call.log)
    return {"rc": rc, "rc_text": maintenance.rc_text(rc), "dry_run": False}


@method("restore.list")
def restore_list(b: Bridge, call: Call):
    res = restore_points.list_restore_points()
    return {"status": res.status, "message": res.message,
            "points": [{"description": p.description, "type": restore_points.TYPE_NAMES.get(p.type_code, ""),
                        "time": p.created.timestamp() if p.created else None} for p in res.points]}


@method("restore.create", exclusive=True)
def restore_create(b: Bridge, call: Call, name: str = ""):
    if b.settings["dry_run"]:
        return {"status": "dry_run", "message": "", "minutes": 0}
    _require_admin()
    return asdict(restore_points.create_restore_point(name or restore_points.DEFAULT_NAME))


# ---------------------------------------------------------------- updates
@method("updates.check")
def updates_check(b: Bridge, call: Call):
    res = maintenance.check_updates()
    if res.ok:
        b._updates = {u.id: u for u in res.updates if not u.truncated}
        b.settings["last_update_check"] = {"time": time.time(), "count": len(res.updates)}
    return {"ok": res.ok, "message": res.message,
            "updates": [{"id": u.id, "name": u.name, "current": u.current, "available": u.available,
                         "source": u.source, "truncated": u.truncated} for u in res.updates]}


@method("updates.size")
def updates_size(b: Bridge, call: Call, id: str):
    u = b._updates.get(id)
    if u and u.size is None:
        u.size = maintenance.installer_size(u.id, u.available)
    return u.size if u else None


@method("updates.apply", exclusive=True)
def updates_apply(b: Bridge, call: Call, ids: list):
    unknown = [i for i in ids if i not in b._updates]       # only apps from the last check
    if unknown or not ids:
        raise ValueError("Check for updates again, then select the apps.")
    dry = b.settings["dry_run"]
    results = {}
    for n, pid in enumerate(ids):
        u = b._updates[pid]
        call.progress({"id": pid, "index": n, "count": len(ids), "fraction": None})
        call.log(f"» {u.name or u.id} ({u.id})")
        if dry:
            call.log("[DRY RUN] would be updated")
            results[pid] = 0
            continue
        results[pid] = maintenance.upgrade_one(
            u.id, call.log, lambda p, pid=pid, n=n: call.progress(
                {"id": pid, "index": n, "count": len(ids), "fraction": p.fraction}),
            size=u.size, version=u.available)
    return {"results": results, "codes": {k: maintenance.rc_text(v) for k, v in results.items()}, "dry_run": dry}


# ---------------------------------------------------------------- automatic mode
@method("auto.set")
def auto_set(b: Bridge, call: Call, enabled: bool):
    if enabled:
        found = conflicts.detect()
        if found:
            return {"enabled": False, "blocked": conflicts.blocking_message(found)}
    b.settings["auto_optimize"] = bool(enabled)
    return {"enabled": bool(enabled), "blocked": ""}


def _auto_result(res) -> dict:
    return {"ran": res.ran, "reason": res.reason, "applied": res.applied,
            "blocked": conflicts.blocking_message(res.conflicts) if res.conflicts else ""}


@method("auto.now", exclusive=True)
def auto_now(b: Bridge, call: Call):
    return _auto_result(optimizer.auto_optimize(b.settings, log=call.log, force=True))


@method("auto.startup", exclusive=True)
def auto_startup(b: Bridge, call: Call):
    """At app start: only when auto mode is on and due. A conflicting program switches it off."""
    res = optimizer.auto_optimize(b.settings, log=call.log)
    if res.conflicts:
        b.settings["auto_optimize"] = False
    return _auto_result(res)


@method("task.get")
def task_get(b: Bridge, call: Call):
    return maintenance.task_exists()


@method("task.set", exclusive=True)
def task_set(b: Bridge, call: Call, enabled: bool):
    _require_admin()
    if enabled and not b.settings["auto_optimize"]:
        raise ValueError("Turn on «Automatic PC speed-up» first.")
    if b.settings["dry_run"]:
        return maintenance.task_exists()
    return bool(enabled) if maintenance.set_autorun(bool(enabled), call.log) else maintenance.task_exists()


# ---------------------------------------------------------------- the process
def serve(settings: Settings, stdin=None, stdout=None) -> int:
    """Reads requests until stdin closes. Each request runs on its own thread."""
    stdin = stdin or io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    stdout = stdout or io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
    lock = threading.Lock()

    def send(message: dict) -> None:
        with lock:
            try:
                stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
                stdout.flush()
            except (OSError, ValueError):
                pass        # the window is gone: a running repair or removal must still finish

    bridge = Bridge(settings, send)
    real_stdout, sys.stdout = sys.stdout, sys.stderr        # a stray print() must not break the protocol
    threads: list[threading.Thread] = []
    try:
        for line in stdin:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
            except ValueError:
                send({"id": None, "ok": False, "error": "Invalid JSON."})
                continue
            thread = threading.Thread(target=bridge.handle, args=(request,))
            thread.start()
            threads = [t for t in threads if t.is_alive()] + [thread]
    finally:
        bridge._disk_cancel.set()
        for thread in threads:          # never cut a running repair or removal in half
            thread.join()
        sys.stdout = real_stdout
    return 0
