"""mrd cleaner - entry point.

    python main.py            # GUI (default)
    python main.py --gui      # GUI
    python main.py --cli      # command-line menu
    python main.py --auto     # automatic speed-up (for Task Scheduler, no GUI)
    python main.py --dry-run  # dry run: nothing is changed
"""
import argparse
import subprocess
import sys
from datetime import datetime


def _is_compiled() -> bool:
    return "__compiled__" in globals() or bool(getattr(sys, "frozen", False))


def _ensure_customtkinter() -> None:
    if _is_compiled():
        return  # the package is bundled in the EXE; sys.executable is the program itself, not pip
    try:
        import customtkinter  # noqa: F401
    except ImportError:
        print("customtkinter not found, installing...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "customtkinter"])


def run_auto(dry_run: bool) -> int:
    from mrdcln import optimizer, paths
    from mrdcln.settings import Settings

    settings = Settings()
    if dry_run:
        settings.data["dry_run"] = True
    log_file = paths.logs_dir() / "auto.log"
    with open(log_file, "a", encoding="utf-8") as fh:
        def log(msg: str) -> None:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
            fh.flush()
        res = optimizer.auto_optimize(settings, log=log)
        log(f"Result: {res.reason} Applied: {res.applied}")
    return 0 if (res.ran or not res.conflicts) else 3


def _ensure_console() -> None:
    """Opens a console window for --cli in an EXE built without a console."""
    if sys.stdin is not None and sys.stdout is not None:
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    if not k32.AttachConsole(-1):   # attach to cmd if launched from it
        k32.AllocConsole()          # otherwise open a new console
    sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stderr = sys.stdout


def run_cli(dry_run: bool) -> int:
    _ensure_console()
    from mrdcln import cleaner, conflicts, optimizer, system
    from mrdcln.settings import Settings

    settings = Settings()
    if dry_run:
        settings.data["dry_run"] = True
    print("=== mrd cleaner (CLI) ===", "[DRY RUN]" if settings["dry_run"] else "")
    if not system.is_admin():
        print("Note: not running as administrator; some operations will be skipped.")
    while True:
        print("\n1) Scan  2) Clean  3) Speed-up suggestions  4) Auto speed-up  "
              "5) Conflicting programs  0) Exit")
        choice = input("> ").strip()
        if choice == "1":
            for r in cleaner.scan(cleaner.default_targets(settings["clean_targets"])):
                print(f"  {r.target.name:<36} {cleaner.human_size(r.bytes):>10}  {r.reason}")
        elif choice == "2":
            cleaner.clean(cleaner.default_targets(settings["clean_targets"]), dry_run=settings["dry_run"],
                          min_age_hours=settings["min_file_age_hours"])
        elif choice == "3":
            for s in optimizer.suggest(optimizer.collect_snapshot(settings)):
                print(f"  [{s.impact}] {s.title}: {s.detail}")
        elif choice == "4":
            res = optimizer.auto_optimize(settings, force=True)
            print(res.reason)
        elif choice == "5":
            found = conflicts.detect()
            print("\n".join(f"  {c}" for c in found) or "  No conflicting programs.")
        elif choice == "0":
            return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mrd-cln", description="Windows cleanup and speed-up tool")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gui", action="store_true", help="GUI (default)")
    mode.add_argument("--cli", action="store_true", help="command-line menu")
    mode.add_argument("--auto", action="store_true", help="automatic speed-up (no GUI)")
    parser.add_argument("--dry-run", action="store_true", help="dry run: change nothing")
    args = parser.parse_args(argv)

    if args.auto:
        return run_auto(args.dry_run)
    if args.cli:
        return run_cli(args.dry_run)

    _ensure_customtkinter()
    from mrdcln.gui import run_gui
    return run_gui(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
