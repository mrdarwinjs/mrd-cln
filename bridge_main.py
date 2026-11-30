"""Entry point of the Python backend of the Tauri window (see mrdcln/bridge.py).

    python bridge_main.py [--dry-run]
    python bridge_main.py --auto [--dry-run]    # automatic speed-up, run by the sign-in task
"""
import sys

from main import run_auto
from mrdcln import bridge
from mrdcln.settings import Settings

if __name__ == "__main__":
    if "--auto" in sys.argv[1:]:
        # the compiled backend registers itself in Task Scheduler (maintenance.launch_command)
        sys.exit(run_auto("--dry-run" in sys.argv[1:]))
    settings = Settings()
    if "--dry-run" in sys.argv[1:]:
        settings.session["dry_run"] = True
    sys.exit(bridge.serve(settings))
