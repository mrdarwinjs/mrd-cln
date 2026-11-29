"""Command-line interface: the same features as the window, as text menus.

    python main.py --cli [--dry-run]

Every change goes through the same backend modules (and the same safety layer) as the
GUI, shows what it is about to do and asks first. `input` and `print` are injected so
the tests can drive the menus.

Ctrl+C goes back one menu (and exits from the main menu); closing the input exits.
"""
from __future__ import annotations

import contextlib
import signal
import sys
import threading
import time
from datetime import datetime
from typing import Callable, Optional, Sequence

from . import (APP_NAME, VERSION, cleaner, conflicts, debloat, difference, diskscan, maintenance, optimizer, paths,
               restore_points, services_mgr, startup_apps, sysinfo, system)
from .settings import Settings

PAGE = 30           # lines shown before "Enter for more"
GB = 1024 ** 3


class _Back(Exception):
    """Leaves the current menu."""


def parse_selection(text: str, count: int) -> Optional[list[int]]:
    """'1 3 5-8', '1,2', 'all' -> zero-based indexes; None if anything is not a valid choice."""
    text = text.strip().lower()
    if text in ("all", "*"):
        return list(range(count))
    out: list[int] = []
    for part in text.replace(",", " ").split():
        first, dash, last = part.partition("-")
        if not first.isdigit() or (dash and not last.isdigit()):
            return None
        a, b = int(first), int(last) if dash else int(first)
        if not 1 <= a <= b <= count:
            return None
        out.extend(range(a - 1, b))
    return list(dict.fromkeys(out)) or None


def _clip(text: str, width: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


@contextlib.contextmanager
def _uninterruptible(out: Callable[[str], None]):
    """Ignores Ctrl+C while a tool that must not be cut off halfway is running."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    out("(Please wait; Ctrl+C is ignored until this finishes.)")
    previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


class Cli:
    def __init__(self, settings: Settings, ask: Callable[[str], str] = input,
                 out: Callable[..., None] = print):
        self.settings = settings
        self._ask = ask
        self.out = out
        self._bridge: Optional[debloat.Win11Debloat] = None

    # ================================================================= helpers
    @property
    def dry(self) -> bool:
        return bool(self.settings["dry_run"])

    @property
    def bridge(self) -> debloat.Win11Debloat:
        if self._bridge is None:
            self._bridge = debloat.Win11Debloat()
        return self._bridge

    def log(self, msg: str = "") -> None:
        self.out(msg)

    def prompt(self, text: str = "> ") -> str:
        return self._ask(text).strip()

    def confirm(self, question: str) -> bool:
        return self.prompt(f"{question} [y/N] ").lower() in ("y", "yes")

    def title(self, text: str) -> None:
        self.log()
        self.log(f"=== {text} " + "=" * max(3, 60 - len(text)))
        if self.dry:
            self.log("DRY RUN: nothing will be changed.")

    def paged(self, lines: Sequence[str]) -> None:
        for i, line in enumerate(lines):
            if i and i % PAGE == 0 and self.prompt(f"-- {i}/{len(lines)}, Enter for more, q to stop -- ").lower() == "q":
                return
            self.log(line)

    def menu(self, title: str, options: list[tuple[str, str, Callable[[], None]]],
             header: Optional[Callable[[], None]] = None) -> None:
        """options: (key, label, action). Returns on 0, b or Ctrl+C."""
        while True:
            self.title(title)
            if header:
                header()
            for key, label, _ in options:
                self.log(f"  {key:>2}) {label}")
            self.log("   0) Back")
            try:
                choice = self.prompt().lower()
            except KeyboardInterrupt:
                self.log()
                return
            if choice in ("0", "b", "q"):
                return
            action = next((a for key, _, a in options if key == choice), None)
            if action is None:
                self.log("Unknown choice.")
                continue
            self.run_action(action)

    def run_action(self, action: Callable[[], None]) -> None:
        """One failing or cancelled action never takes the whole program down."""
        try:
            action()
        except _Back:
            pass
        except KeyboardInterrupt:
            self.log("\nCancelled.")
        except EOFError:
            raise
        except Exception as exc:
            self.log(f"[ERROR] {type(exc).__name__}: {exc}")

    def pick(self, count: int, text: str = "Numbers (e.g. 1 3 5-7, all), Enter to go back: ") -> list[int]:
        while True:
            raw = self.prompt(text)
            if raw in ("", "0"):
                raise _Back
            chosen = parse_selection(raw, count)
            if chosen is not None:
                return chosen
            self.log(f"Enter numbers between 1 and {count}.")

    def need_admin(self, what: str) -> bool:
        if system.is_admin():
            return True
        self.log(f"{what} requires administrator rights.")
        if self.confirm("Restart as administrator (opens a new window)?") and system.relaunch_as_admin():
            raise SystemExit(0)
        return False

    def conflict_names(self) -> str:
        return ", ".join(sorted({c.program for c in conflicts.detect()}))

    # ================================================================ main menu
    def run(self) -> int:
        entries = [("1", "Dashboard", self.dashboard), ("2", "Cleanup", self.cleanup), ("3", "Speed up", self.speed),
                   ("4", "Startup apps", self.startup), ("5", "Disk usage", self.disk),
                   ("6", "Win11Debloat", self.debloat_menu), ("7", "Services", self.services),
                   ("8", "Repair", self.repair), ("9", "Restore points", self.restore),
                   ("10", "App updates", self.updates), ("11", "Difference from a clean Windows 11", self.diff),
                   ("12", "Settings", self.settings_menu)]
        try:
            while True:
                self.title(f"{APP_NAME} {VERSION} (command line)")
                if not system.is_admin():
                    self.log("Standard user: some features need administrator rights (a).")
                for key, label, _ in entries:
                    self.log(f"  {key:>2}) {label}")
                if not system.is_admin():
                    self.log("   a) Restart as administrator")
                self.log("   0) Exit")
                choice = self.prompt().lower()
                if choice in ("0", "q", "exit"):
                    return 0
                if choice == "a" and not system.is_admin():
                    self.run_action(lambda: self.need_admin("This"))
                    continue
                action = next((a for key, _, a in entries if key == choice), None)
                if action is None:
                    self.log("Unknown choice.")
                    continue
                self.run_action(action)
        except (EOFError, KeyboardInterrupt):
            self.log()
            return 0

    # ================================================================ dashboard
    def dashboard(self) -> None:
        self.title("Dashboard")
        version, build = sysinfo.windows_name()
        if version:
            self.log(f"  Windows {version} (build {build})")
        self.log(f"  Privileges : {'administrator' if system.is_admin() else 'standard user'}")
        up = sysinfo.uptime_seconds()
        if up is not None:
            d, h, m = sysinfo.split_uptime(up)
            self.log(f"  Uptime     : {d} d {h} h {m} min")
        mem = sysinfo.memory_status()
        if mem:
            self.log(f"  Memory     : {diskscan.bar(mem.percent / 100)} {mem.percent:.0f}% in use")
        usage = sysinfo.drive_usage()
        if usage:
            used, total = usage
            self.log(f"  Drive {sysinfo.drive_label():<5}: {diskscan.bar(used / total)} "
                     f"{cleaner.human_size(total - used)} free of {cleaner.human_size(total)}")
        count = sysinfo.startup_count()
        if count is not None:
            self.log(f"  Run entries: {count}")

        def when(rec):
            return f"{datetime.fromtimestamp(rec['time']):%Y-%m-%d %H:%M}" if rec else "never"

        for key, label, extra in (("last_clean", "Last cleanup", lambda r: f", {cleaner.human_size(r['bytes'])} freed"),
                                  ("last_speed", "Last analysis", lambda r: f", score {r['score']}/100"),
                                  ("last_update_check", "Last update check", lambda r: f", {r['count']} updates")):
            rec = self.settings[key]
            self.log(f"  {label:<18}: {when(rec)}{extra(rec) if rec else ''}")

    # ================================================================== cleanup
    def _clean_selection(self) -> set[str]:
        return {t.id for t in cleaner.default_targets(self.settings["clean_targets"])}

    def _clean_table(self) -> None:
        selected = self._clean_selection()
        self.log("Scanning…")
        total = 0
        for i, r in enumerate(cleaner.scan(cleaner.TARGETS), 1):
            mark = "x" if r.target.id in selected else " "
            if r.target.id in selected:
                total += r.bytes
            note = "" if r.available else f"  ({_clip(r.reason, 60)})"
            admin = "  [admin]" if r.target.needs_admin else ""
            self.log(f"  {i:>2}) [{mark}] {r.target.name:<26} {cleaner.human_size(r.bytes):>10}{admin}{note}")
        self.log(f"Selected areas: about {cleaner.human_size(total)} can be freed.")

    def cleanup(self) -> None:
        self.menu("Cleanup", [("1", "Scan again", lambda: None),      # the header scans
                              ("2", "Choose areas", self._clean_choose), ("3", "Clean selected areas", self._clean_run)],
                  header=self._clean_table)

    def _clean_choose(self) -> None:
        chosen = self._clean_selection()
        for i in self.pick(len(cleaner.TARGETS), "Areas to switch on/off: "):
            chosen ^= {cleaner.TARGETS[i].id}
        self.settings["clean_targets"] = [t.id for t in cleaner.TARGETS if t.id in chosen]

    def _clean_run(self) -> None:
        targets = cleaner.default_targets(self.settings["clean_targets"])
        if not targets:
            self.log("No area is selected.")
            return
        if not self.dry:
            self.log("These areas will be cleaned: " + ", ".join(t.name for t in targets))
            if any(t.id == "recycle_bin" for t in targets):
                self.log("The Recycle Bin will be emptied PERMANENTLY.")
            if not self.confirm("Delete these files?"):
                return
        report = cleaner.clean(targets, dry_run=self.dry, min_age_hours=self.settings["min_file_age_hours"],
                               log=self.log)
        if not report.dry_run:
            self.settings["last_clean"] = {"time": time.time(), "bytes": int(report.bytes), "files": int(report.files)}

    # ================================================================= speed up
    def speed(self) -> None:
        self.title("Speed up")
        self.log("Analyzing the system (read-only)…")
        snap = optimizer.collect_snapshot(self.settings)
        suggestions = optimizer.suggest(snap)
        score = optimizer.score(suggestions)
        self.settings["last_speed"] = {"time": time.time(), "score": score}
        self.log(f"Score: {score}/100")
        self.log(f"RAM {snap.ram_used_pct:.0f}% used · disk {snap.disk_free_pct:.0f}% free · junk "
                 f"{cleaner.human_size(snap.junk_bytes)} · {snap.startup_count} startup apps · "
                 f"up {snap.uptime_hours:.0f} h")
        found = self.conflict_names()
        if found:
            self.log(f"Warning: {found} may change the same settings.")
        if not suggestions:
            self.log("Your system is in good shape, nothing to suggest.")
            return
        while True:
            self.log()
            for i, s in enumerate(suggestions, 1):
                tags = ("  (safe)" if s.auto_safe else "") + ("" if s.action else "  (information only)")
                self.log(f"  {i:>2}) [{s.impact}] {s.title}{tags}")
                self.log(f"      {s.detail}")
            raw = self.prompt("Apply which? numbers, 'safe' for all safe ones, Enter to go back: ").lower()
            if raw in ("", "0"):
                return
            if raw == "safe":
                chosen = [s for s in suggestions if s.auto_safe]
            else:
                numbers = parse_selection(raw, len(suggestions))
                if numbers is None:
                    self.log(f"Enter numbers between 1 and {len(suggestions)}.")
                    continue
                chosen = [suggestions[i] for i in numbers]
            done = self._apply(chosen)
            suggestions = [s for s in suggestions if s not in done]
            if not suggestions:
                return

    def _apply(self, chosen: list) -> list:
        """Applies suggestions after a confirmation; returns the ones that are finished."""
        changing = [s for s in chosen if s.action and not s.action.startswith("open")]
        if changing and not self.dry:
            if any(s.action in ("debloat", "power_balanced", "power_high") for s in changing) \
                    and not self.need_admin("This improvement"):
                return []
            self.log("Will apply: " + ", ".join(s.title for s in changing))
            if not self.confirm("Continue?"):
                return []
        done = []
        for s in chosen:
            self.log(f"» {s.title}")
            with _uninterruptible(self.log) if s.action == "debloat" else contextlib.nullcontext():
                ok = optimizer.apply_suggestion(s, settings=self.settings, log=self.log,
                                                bridge=self.bridge if s.action == "debloat" else None)
            if not ok:
                self.log("  failed")
            elif s in changing and not self.dry:
                done.append(s)
        return done

    # =================================================================== startup
    def startup(self) -> None:
        self.title("Startup apps")
        items = startup_apps.scan()
        startup_apps.fill_publishers(items)
        if not items:
            self.log("No startup entries found.")
        lines = [f"  [{'on ' if i.enabled else 'off'}] {_clip(i.name, 34):<34} {_clip(i.publisher, 24):<24} "
                 f"{'all users' if i.scope == 'machine' else 'this user'}" for i in items]
        self.paged(lines)
        self.log(f"{sum(i.enabled for i in items)} of {len(items)} are on. This list is read-only.")
        if self.confirm("Open Task Manager to change them?"):
            system.open_target("taskmgr.exe")

    # ====================================================================== disk
    def disk(self) -> None:
        self.title("Disk usage (read-only)")
        drives = diskscan.fixed_drives()
        if not drives:
            self.log("No local drive found.")
            return
        for i, d in enumerate(drives, 1):
            usage = diskscan.drive_usage(d)
            info = f"{cleaner.human_size(usage[2])} free of {cleaner.human_size(usage[0])}" if usage else ""
            self.log(f"  {i}) {d}  {info}")
        root = path = drives[0] if len(drives) == 1 else drives[self.pick(len(drives), "Which drive? ")[0]]
        cache: dict = {}
        while True:
            result = cache.get(path)
            if result is None:
                self.log(f"Scanning {path} … (Ctrl+C cancels)")
                result = cache[path] = diskscan.scan_folder(path)
            self.log()
            self.log(f"{path}: {cleaner.human_size(result.total)} in {result.files} files"
                     + (f", {result.errors} entries unreadable" if result.errors else ""))
            shown = result.dirs[:20]
            for i, child in enumerate(shown, 1):
                share = child.size / result.total if result.total else 0
                self.log(f"  {i:>2}) {cleaner.human_size(child.size):>10} {diskscan.bar(share)} {child.name}")
            if result.loose_files:
                self.log(f"      {cleaner.human_size(result.loose_size):>10}  files directly here ({result.loose_files})")
            raw = self.prompt("Number to open, u = up, f = largest files, o = open in Explorer, Enter = back: ").lower()
            if raw in ("", "0"):
                return
            if raw == "u":
                path = diskscan.parent_within(path, root) or path
            elif raw == "f":
                for size, name in result.top_files:
                    self.log(f"  {cleaner.human_size(size):>10}  {name}")
            elif raw == "o":
                diskscan.open_in_explorer(path)
            elif raw.isdigit() and 1 <= int(raw) <= len(shown):
                path = shown[int(raw) - 1].path
            else:
                self.log("Unknown choice.")

    # =================================================================== debloat
    def debloat_menu(self) -> None:
        bridge = self.bridge
        build = system.windows_build()
        features: set[str] = set()
        apps: set[str] = set()

        def header():
            self.log(f"Win11Debloat {bridge.version} · selected: {len(features)} settings, {len(apps)} apps")

        def preset(ids):
            features.clear()
            features.update(i for i in ids if i in bridge.features and bridge.features[i].supported_on(build))
            self.log(f"{len(features)} settings selected.")

        def recommended_apps():
            apps.clear()
            apps.update(a for a, app in bridge.apps.items() if app.selected_by_default and app.recommendation == "safe")
            self.log(f"{len(apps)} apps selected.")

        def clear():
            features.clear()
            apps.clear()

        def review():
            if not features and not apps:
                self.log("Nothing is selected.")
            for fid in sorted(features):
                self.log(f"  • {bridge.features[fid].label if fid in bridge.features else fid}")
            for aid in sorted(apps):
                self.log(f"  - remove app: {bridge.apps[aid].name}")

        def original():
            if self.need_admin("The Win11Debloat interface"):
                import subprocess
                system._popen(bridge.gui_command(bridge.runtime_copy()), stdin=subprocess.DEVNULL)
                self.log("Opening the original Win11Debloat window…")

        self.menu("Win11Debloat", [
            ("1", "Settings by category", lambda: self._debloat_category(features, build)),
            ("2", "Apps to remove", lambda: self._debloat_apps(apps)),
            ("3", "Select recommended settings", lambda: preset(bridge.defaults)),
            ("4", "Select performance preset", lambda: preset(bridge.performance_preset())),
            ("5", "Select recommended apps", recommended_apps),
            ("6", "Show selection", review),
            ("7", "Clear selection", clear),
            ("8", "Apply selection", lambda: self._debloat_apply(features, apps)),
            ("9", "Open the original Win11Debloat", original),
        ], header=header)

    def _debloat_category(self, selected: set, build: int) -> None:
        bridge = self.bridge
        cats = [(cid, label) for cid, label in bridge.categories
                if bridge.features_in(cid, build) or any(g.category_id == cid for g in bridge.groups.values())]
        for i, (_, label) in enumerate(cats, 1):
            self.log(f"  {i:>2}) {label}")
        cid = cats[self.pick(len(cats), "Category: ")[0]][0]
        applied = bridge.applied_states(f.id for f in bridge.features_in(cid, build))
        feats = bridge.features_in(cid, build)
        while True:
            self.log()
            for i, f in enumerate(feats, 1):
                tags = [t for t, on in (("applied", applied.get(f.id)), ("RISKY", f.risky),
                                        ("restart", f.requires_reboot)) if on]
                group = bridge.groups.get(f.group_id) if f.group_id else None
                label = f"{group.label}: {dict(group.options).get(f.id, f.label)}" if group else f.label
                self.log(f"  {i:>3}) [{'x' if f.id in selected else ' '}] {label}"
                         + (f"  ({', '.join(tags)})" if tags else ""))
            for i in self.pick(len(feats), "Switch which on/off? (Enter = done): "):
                f = feats[i]
                if f.id in selected:
                    selected.discard(f.id)
                    continue
                if f.group_id:      # options of one group exclude each other
                    selected.difference_update(fid for fid, _ in bridge.groups[f.group_id].options)
                selected.add(f.id)

    def _debloat_apps(self, selected: set) -> None:
        query = self.prompt("Search apps (Enter = all): ").lower()
        order = {"safe": 0, "optional": 1, "unsafe": 2}
        found = [a for a in sorted(self.bridge.apps.values(),
                                   key=lambda x: (order.get(x.recommendation, 3), x.name.lower()))
                 if not query or query in a.name.lower() or query in a.id.lower()]
        if not found:
            self.log("No app matches.")
            return
        names = {"safe": "safe", "optional": "optional", "unsafe": "RISKY"}
        while True:
            self.log()
            self.paged([f"  {i:>3}) [{'x' if a.id in selected else ' '}] {_clip(a.name, 44):<44} "
                        f"{names.get(a.recommendation, '')}" for i, a in enumerate(found, 1)])
            for i in self.pick(len(found), "Switch which on/off? (Enter = done): "):
                selected ^= {found[i].id}

    def _debloat_apply(self, features: set, apps: set) -> None:
        bridge = self.bridge
        if not features and not apps:
            self.log("Nothing is selected.")
            return
        feats, app_list = sorted(features), sorted(apps)
        bridge.validate(feats, app_list)
        if not self.dry:
            if not self.need_admin("Win11Debloat"):
                return
            self.log(f"{len(feats)} settings and {len(app_list)} app removals will be applied.")
            for x in feats:
                if x in bridge.features and bridge.features[x].risky:
                    self.log(f"  WARNING, affects security: {bridge.features[x].label}")
            for a in app_list:
                if bridge.apps[a].recommendation == "unsafe":
                    self.log(f"  WARNING, risky app removal: {bridge.apps[a].name}")
            found = self.conflict_names()
            if found:
                self.log(f"  WARNING, conflicting program: {found}")
            self.log("A restore point is created first." if self.settings["create_restore_point"]
                     else "WARNING: the restore point is turned OFF in Settings.")
            if not self.confirm("Continue?"):
                return
        with _uninterruptible(self.log):
            rc = debloat.run(bridge, feats, app_list, restore_point=self.settings["create_restore_point"],
                             dry_run=self.dry, log=self.log)
        self.log(f"Exit code: {maintenance.rc_text(rc)}")
        if rc == 0 and not self.dry:
            features.clear()
            apps.clear()

    # ================================================================== services
    def services(self) -> None:
        self.title("Services (read-only)")
        self.log("Reading services…")
        all_services = services_mgr.list_services()
        kinds = {"auto": "automatic", "auto_delayed": "delayed", "demand": "manual", "disabled": "disabled"}

        def show(items):
            self.paged([f"  {_clip(s.display, 46):<46} {kinds.get(s.start_id, s.start_id):<10} "
                        f"{s.state.lower():<8} {_clip(s.name, 26)}" for s in items])
            self.log(f"{len(items)} services.")

        def search():
            q = self.prompt("Search: ").lower()
            found = [s for s in all_services if q in s.name.lower() or q in s.display.lower()]
            show(found)
            if len(found) == 1:
                self.log(found[0].description)

        self.menu("Services", [
            ("1", "Running services", lambda: show([s for s in all_services if s.state == "RUNNING"])),
            ("2", "Added by other software", lambda: show([s for s in all_services if s.third_party])),
            ("3", "Well-known optional services",
             lambda: show([s for s in all_services if s.name in services_mgr.KNOWN])),
            ("4", "Search by name", search),
            ("5", "All services", lambda: show(all_services)),
            ("6", "Open the Windows Services console", lambda: system.open_target("services.msc")),
        ])

    # ==================================================================== repair
    def repair(self) -> None:
        def tool(cmd):
            if not self.need_admin("Repair"):
                return
            if self.dry:
                self.log("DRY RUN: would run " + " ".join(cmd))
                return
            if not self.confirm(f"Run '{' '.join(cmd)}'? It can take a long time."):
                return
            with _uninterruptible(self.log):
                rc = maintenance.run_repair(cmd, self.log)
            self.log(f"Exit code: {maintenance.rc_text(rc)}")

        self.menu("Repair", [("1", "DISM repair (15-30 min, run before SFC)", lambda: tool(maintenance.DISM_RESTORE_CMD)),
                             ("2", "SFC scan (10-20 min)", lambda: tool(maintenance.SFC_CMD)),
                             ("3", "DISM health scan (5-10 min)", lambda: tool(maintenance.DISM_CHECK_CMD)),
                             ("4", "Open System Restore", lambda: system.open_target("rstrui.exe"))])

    # ============================================================ restore points
    def restore(self) -> None:
        def show():
            if not self.need_admin("Listing restore points"):
                return
            self.log("Reading restore points…")
            result = restore_points.list_restore_points()
            if result.status != "ok":
                self.log(f"[ERROR] {result.message}")
                return
            if not result.points:
                self.log("There are no restore points.")
            self.paged([f"  {p.created:%Y-%m-%d %H:%M}  {p.description}" if p.created else f"  {p.description}"
                        for p in result.points])

        def create():
            if not self.need_admin("Creating a restore point"):
                return
            name = self.prompt(f"Name (Enter = {restore_points.DEFAULT_NAME}): ") or restore_points.DEFAULT_NAME
            if self.dry:
                self.log(f"DRY RUN: a restore point '{restore_points.safe_description(name)}' would be created.")
                return
            self.log("Creating…")
            with _uninterruptible(self.log):
                result = restore_points.create_restore_point(name)
            if result.status == "created":
                self.log("Restore point created.")
            elif result.status == "recent":
                self.log(f"A restore point from {result.minutes} minutes ago already exists "
                         "(Windows allows one per 24 hours).")
            else:
                self.log(f"[ERROR] {result.message}")

        self.menu("Restore points", [("1", "List", show), ("2", "Create", create),
                                     ("3", "Open System Protection", restore_points.open_system_protection)])

    # =================================================================== updates
    def updates(self) -> None:
        self.title("App updates (winget)")
        self.log("Checking for updates…")
        result = maintenance.check_updates()
        if not result.ok:
            self.log(f"[ERROR] {result.message}")
            return
        self.settings["last_update_check"] = {"time": time.time(), "count": len(result.updates)}
        ups = result.updates
        if not ups:
            self.log("All your apps are up to date.")
            return
        for i, u in enumerate(ups, 1):
            note = "  (id cut off by winget, can't be updated from here)" if u.truncated else ""
            self.log(f"  {i:>2}) {_clip(u.name or u.id, 36):<36} {u.current} → {u.available}{note}")
        chosen = [ups[i] for i in self.pick(len(ups), "Update which? numbers or all, Enter to go back: ")]
        chosen = [u for u in chosen if not u.truncated]
        if not chosen:
            return
        names = ", ".join(u.name or u.id for u in chosen)
        if self.dry:
            self.log(f"DRY RUN: would update {names}")
            return
        if not self.confirm(f"Update {names}? Programs being updated may close."):
            return
        ok = 0
        with _uninterruptible(self.log):
            for n, u in enumerate(chosen, 1):
                self.log(f"[{n}/{len(chosen)}] {u.name or u.id} …")
                rc = maintenance.upgrade_one(u.id, self.log, version=u.available)
                ok += rc == 0
                self.log("  done" if rc == 0 else f"  failed ({maintenance.rc_text(rc)})")
        self.log(f"{ok}/{len(chosen)} apps updated.")

    # ================================================================ difference
    def diff(self) -> None:
        self.title("Difference from a clean Windows 11 (read-only)")
        self.log("Scanning…")
        result = difference.scan()
        lines = []
        for cat in difference.CATEGORIES:
            entries = result.get(cat, [])
            lines.append(f"\n{difference.CATEGORY_TITLES[cat]} ({len(entries)})")
            lines += [f"  {_clip(e.name, 40):<40} {_clip(e.detail, 70)}" for e in entries] or ["  Nothing extra found."]
        self.paged(lines)

    # ================================================================== settings
    TOGGLES = (("dry_run", "Dry run mode"), ("create_restore_point", "Restore point before system changes"),
               ("auto_include_debloat", "Auto mode includes Win11Debloat performance settings"))
    CHOICES = {"auto_interval_hours": ("Auto mode: hours between runs", (6, 12, 24, 72, 168)),
               "min_file_age_hours": ("Cleanup keeps files newer than (hours)", (1, 6, 24, 72, 168))}

    def settings_menu(self) -> None:
        s = self.settings

        def header():
            def on(v):
                return "on" if v else "off"
            for key, label in self.TOGGLES:
                self.log(f"  {label:<54}: {on(s[key])}")
            for key, (label, _) in self.CHOICES.items():
                self.log(f"  {label:<54}: {s[key]}")
            self.log(f"  {'Automatic PC speed-up':<54}: {on(s['auto_optimize'])}")
            self.log(f"  Settings and logs: {paths.data_dir()}")

        def toggle(key):
            s[key] = not s[key]

        def choose(key):
            label, values = self.CHOICES[key]
            for i, v in enumerate(values, 1):
                self.log(f"  {i}) {v}")
            s[key] = values[self.pick(len(values), f"{label}: ")[0]]

        def auto():
            if s["auto_optimize"]:
                s["auto_optimize"] = False
                self.log("Automatic speed-up is off.")
                return
            found = conflicts.detect()
            if found:
                self.log(conflicts.blocking_message(found))
                return
            s["auto_optimize"] = True
            self.log("Automatic speed-up is on.")

        def task():
            if not self.need_admin("Task Scheduler"):
                return
            exists = maintenance.task_exists()
            if not exists and not s["auto_optimize"]:
                self.log("Turn on automatic PC speed-up first.")
                return
            self.log(f"The sign-in task is {'installed' if exists else 'not installed'}.")
            if self.dry:
                self.log("DRY RUN: nothing changed.")
            elif self.confirm("Remove it?" if exists else "Install it?"):
                maintenance.set_autorun(not exists, self.log)

        def auto_now():
            if not self.dry and not self.confirm("Apply all safe improvements now?"):
                return
            with _uninterruptible(self.log):
                result = optimizer.auto_optimize(s, log=self.log, force=True)
            self.log(f"{result.reason} Applied: {', '.join(result.applied) or 'none'}")

        def check_conflicts():
            found = conflicts.detect()
            self.log("\n".join(f"  • {c}" for c in found) or "No conflicting programs.")

        self.menu("Settings", [
            ("1", "Switch dry run mode", lambda: toggle("dry_run")),
            ("2", "Switch restore point", lambda: toggle("create_restore_point")),
            ("3", "Switch Win11Debloat in auto mode", lambda: toggle("auto_include_debloat")),
            ("4", "Change auto interval", lambda: choose("auto_interval_hours")),
            ("5", "Change file age limit", lambda: choose("min_file_age_hours")),
            ("6", "Switch automatic PC speed-up", auto),
            ("7", "Run in the background at sign-in", task),
            ("8", "Apply safe improvements now", auto_now),
            ("9", "Check for conflicting programs", check_conflicts),
            ("10", "Open the settings and log folder", lambda: system.open_target(str(paths.data_dir()))),
        ], header=header)


def run(settings: Settings) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")      # a symbol the console can't show must not crash
        except (AttributeError, ValueError):
            pass
    return Cli(settings).run()
