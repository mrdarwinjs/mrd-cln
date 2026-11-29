"""mrd cleaner - entry point.

    python main.py            # GUI (default)
    python main.py --gui      # GUI
    python main.py --cli      # command-line interface (text menus)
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
        settings.session["dry_run"] = True
    log_file = paths.logs_dir() / "auto.log"
    with open(log_file, "a", encoding="utf-8") as fh:
        def log(msg: str) -> None:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
            fh.flush()
        res = optimizer.auto_optimize(settings, log=log)
        log(f"Result: {res.reason} Applied: {res.applied}")
    return 0 if (res.ran or not res.conflicts) else 3


def _ensure_console() -> None:
    """Gives --cli a console in an EXE built without one.

    It is always a NEW window: cmd doesn't wait for a windowed program, so attaching to the
    caller's console would leave cmd and the menu reading the same keyboard. Redirected
    input/output (stdin and stdout both usable) is left as it is.
    """
    if sys.stdin is not None and sys.stdout is not None:
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.FreeConsole()
    k32.AllocConsole()
    k32.SetConsoleCP(65001)
    k32.SetConsoleOutputCP(65001)
    k32.SetConsoleTitleW("mrd cleaner")
    sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stderr = sys.stdout


def run_cli(dry_run: bool) -> int:
    _ensure_console()
    from mrdcln import cli
    from mrdcln.settings import Settings

    settings = Settings()
    if dry_run:
        settings.session["dry_run"] = True      # for this run only, never saved
    return cli.run(settings)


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
