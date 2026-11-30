"""mrd-cln EXE builder (Nuitka).

    python builder.py            # runs the tests, builds if they pass
    python builder.py --no-test  # build without tests (not recommended)
    python builder.py --no-venv  # use the current Python instead of .venv
    python builder.py --verbose  # stream command output live (old look)
    python builder.py --no-cache # keep no cache (deletes the Nuitka build folder at the end)
    python builder.py --app      # the Tauri window + compiled backend as one installer

The first build takes a few minutes; later builds reuse the
derlenmis_program/main.build cache and are much faster.

All command output is written to derlenmis_program/build.log.
"""
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = "derlenmis_program"
MAIN_FILE = "main.py"
EXE_NAME = "main.exe"
LOG_FILE = os.path.join(DIST_DIR, "build.log")
BUILD_CACHE = os.path.join(DIST_DIR, "main.build")
NUITKA_REQ = "nuitka>=4.3,<5"
# --app: the Tauri window (app/) and its Python backend
APP_DIR = os.path.join(ROOT, "app")
BACKEND_NAME = "mrd-cln-backend.exe"
BACKEND_BUILD = os.path.join(DIST_DIR, "backend_build")
BACKEND_DIST = os.path.join(BACKEND_BUILD, "bridge_main.dist")
BACKEND_TARGET = os.path.join(APP_DIR, "src-tauri", "backend")        # bundled by tauri.bundle.conf.json
INSTALLER_DIR = os.path.join(APP_DIR, "src-tauri", "target", "release", "bundle", "nsis")
# customtkinter imports PIL optionally; the app does not use CTkImage.
NOFOLLOW = ["PIL"]

# Readable descriptions for the long stages where Nuitka prints nothing
NUITKA_STAGES = [
    ("Starting Python compilation", "analyzing Python code"),
    ("Completed Python level", "Python level done"),
    ("Generating source code", "generating C source"),
    ("data composer", "preparing constants"),
    ("Running C compilation", "compiling C (longest stage)"),
    ("Backend C linking", "linking (no progress info, please wait)"),
    ("Creating single file", "packing single file"),
    ("payload compression", "compressing"),
    ("Onefile C linking", "linking bootstrap"),
    ("Successfully created", "done"),
]


# --------------------------------------------------------------------------- #
# Terminal
# --------------------------------------------------------------------------- #
def _enable_ansi() -> bool:
    if not sys.stdout.isatty():
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not k32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(k32.SetConsoleMode(handle, mode.value | 0x0004))  # VT processing
    except Exception:
        return False


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
TTY = _enable_ansi()


def _c(code):
    return (lambda s: f"\x1b[{code}m{s}\x1b[0m") if TTY else (lambda s: s)


bold, dim, red, green, yellow, cyan = _c("1"), _c("2"), _c("31"), _c("32"), _c("33"), _c("36")
OK, FAIL, WARN = green("✔"), red("✖"), yellow("!")
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def width() -> int:
    return max(40, min(shutil.get_terminal_size((100, 20)).columns, 110))


def fmt_time(sec: float) -> str:
    return f"{sec:4.1f}s" if sec < 60 else f"{int(sec // 60)}m {int(sec % 60):02d}s"


def fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024


def shorten(text: str, n: int) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", text).strip().replace("\t", " ")
    return text if len(text) <= n else text[: max(0, n - 1)] + "…"


def banner(version: str) -> None:
    w = min(width(), 64)
    venv = ".venv" if ".venv" in sys.executable else "system Python"
    lines = [bold(f"mrd cleaner · EXE builder  v{version}"),
             dim(f"Python {sys.version.split()[0]} ({venv})  ·  Nuitka onefile")]
    print()
    print(cyan("╭" + "─" * (w - 2) + "╮"))
    for ln in lines:
        pad = w - 4 - len(re.sub(r"\x1b\[[0-9;]*m", "", ln))
        print(cyan("│ ") + ln + " " * max(0, pad) + cyan(" │"))
    print(cyan("╰" + "─" * (w - 2) + "╯"))
    print()


# --------------------------------------------------------------------------- #
# Step runner
# --------------------------------------------------------------------------- #
class StepFailed(Exception):
    pass


class Builder:
    def __init__(self, total: int, verbose: bool):
        self.total, self.verbose, self.index = total, verbose, 0
        self.started = time.monotonic()
        self.results = []          # (title, duration, detail)
        os.makedirs(DIST_DIR, exist_ok=True)
        self.log = open(LOG_FILE, "w", encoding="utf-8")

    def close(self):
        self.log.close()

    def _prefix(self) -> str:
        return dim(f"[{self.index}/{self.total}]")

    def run(self, title: str, cmd: list, summarize=None, stages=None, cwd=ROOT) -> list:
        """Runs the command, showing a single live line. Raises StepFailed on failure."""
        self.index += 1
        self.log.write(f"\n===== [{self.index}/{self.total}] {title}\n> {' '.join(cmd)}\n")
        self.log.flush()
        tail = deque(maxlen=40)
        last = [""]
        t0 = time.monotonic()

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", cwd=cwd,
                                env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"})

        def reader():
            for line in proc.stdout:
                self.log.write(line)
                line = line.rstrip("\r\n")
                tail.append(line)
                if stages:
                    for key, text in stages:
                        if key in line:
                            last[0] = text
                            break
                elif line.strip():
                    last[0] = line
                if self.verbose:
                    print("    " + dim(line))

        th = threading.Thread(target=reader, daemon=True)
        th.start()

        if self.verbose or not TTY:
            print(f"  {self._prefix()} {title}…")
        frame = 0
        try:
            while th.is_alive():
                if TTY and not self.verbose:
                    el = fmt_time(time.monotonic() - t0)
                    head = f"  {cyan(SPINNER[frame % len(SPINNER)])} {self._prefix()} {title}"
                    room = width() - len(title) - len(el) - 16
                    info = dim(shorten(last[0], room)) if room > 10 and last[0] else ""
                    sys.stdout.write(f"\r\x1b[2K{head}  {info}" + f"\x1b[{width()}G\x1b[{len(el)}D{dim(el)}")
                    sys.stdout.flush()
                    frame += 1
                th.join(0.1)
            rc = proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            self._line(FAIL, title, time.monotonic() - t0, yellow("cancelled"))
            raise
        dur = time.monotonic() - t0
        self.log.flush()

        if rc != 0:
            self._line(FAIL, title, dur, red(f"exit code {rc}"))
            lines = [ln for ln in tail if ln.strip()][-20:]
            if lines and not self.verbose:
                print()
                for ln in lines:
                    print("    " + dim("│ ") + shorten(ln, width() - 8))
            raise StepFailed(title)

        detail = summarize(list(tail)) if summarize else ""
        self._line(OK, title, dur, detail)
        self.results.append((title, dur, detail))
        return list(tail)

    def skip(self, title: str, why: str):
        self.index += 1
        print(f"  {dim('–')} {self._prefix()} {dim(title)}  {yellow(why)}")

    def _line(self, mark, title, dur, detail=""):
        el = fmt_time(dur)
        text = f"  {mark} {self._prefix()} {title}" + (f"  {dim('·')} {detail}" if detail else "")
        if TTY:
            sys.stdout.write("\r\x1b[2K" + text + f"\x1b[{width()}G\x1b[{len(el)}D{dim(el)}\n")
        else:
            print(f"{text}  ({el})")
        sys.stdout.flush()


# --------------------------------------------------------------------------- #
# Summarizers
# --------------------------------------------------------------------------- #
def sum_pytest(lines):
    for ln in reversed(lines):
        m = re.search(r"(\d+ passed.*?) in [\d.]+s", ln)
        if m:
            return green(m.group(1).strip("= "))
    return ""


def sum_vendor(lines):
    return dim("identical to upstream")


def nuitka_version() -> str:
    try:
        out = subprocess.run([sys.executable, "-m", "nuitka", "--version"], capture_output=True, text=True,
                             timeout=60, cwd=ROOT).stdout
        return out.splitlines()[0].strip() if out else ""
    except Exception:
        return ""


def nuitka_cmd(keep_cache: bool = True) -> list:
    cmd = [
        sys.executable, "-m", "nuitka", "--onefile",
        "--windows-console-mode=disable", "--enable-plugin=tk-inter",
        "--windows-uac-admin",
        "--lto=no",                       # makes the link stage much faster
        *(f"--nofollow-import-to={m}" for m in NOFOLLOW),
        "--include-package=mrdcln",
        "--include-raw-dir=vendor=vendor",       # data-dir would drop .bin files (start2.bin)
        "--include-data-dir=appicon=appicon",
        "--include-data-dir=fonts=fonts",
        f"--output-dir={DIST_DIR}", "--assume-yes-for-downloads",   # main.build stays as a cache
    ]
    if not keep_cache:
        cmd.append("--remove-output")
    icon = os.path.join("appicon", "favicon.ico")
    if os.path.exists(icon):
        cmd.append(f"--windows-icon-from-ico={icon}")
    return cmd + [MAIN_FILE]


def read_version() -> str:
    try:
        with open(os.path.join(ROOT, "mrdcln", "__init__.py"), encoding="utf-8") as fh:
            m = re.search(r'VERSION\s*=\s*"([^"]+)"', fh.read())
        return m.group(1) if m else "?"
    except OSError:
        return "?"


# --------------------------------------------------------------------------- #
# Tauri app: compiled backend + installer
# --------------------------------------------------------------------------- #
def backend_cmd() -> list:
    return [
        sys.executable, "-m", "nuitka", "--standalone",
        "--windows-console-mode=disable",        # talks over pipes; the sign-in task shows no window
        "--enable-plugin=tk-inter",              # the page translations live next to customtkinter widgets
        "--lto=no",
        *(f"--nofollow-import-to={m}" for m in NOFOLLOW),
        "--include-package=mrdcln",
        "--include-raw-dir=vendor=vendor",       # data-dir would drop .bin files (start2.bin)
        f"--output-filename={BACKEND_NAME}",
        f"--output-dir={BACKEND_BUILD}", "--assume-yes-for-downloads",
        "bridge_main.py",
    ]


def copy_backend() -> None:
    """Replaces app/src-tauri/backend with the freshly compiled folder."""
    if os.path.basename(BACKEND_TARGET) != "backend":
        raise RuntimeError(f"Unexpected target folder: {BACKEND_TARGET}")
    if os.path.isdir(BACKEND_TARGET):
        # safety-reviewed: only our own generated build folder (app/src-tauri/backend)
        shutil.rmtree(BACKEND_TARGET)
    shutil.copytree(BACKEND_DIST, BACKEND_TARGET)


def folder_size(path: str) -> int:
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(path) for f in files)


def installers() -> list:
    if not os.path.isdir(INSTALLER_DIR):
        return []
    found = [os.path.join(INSTALLER_DIR, f) for f in os.listdir(INSTALLER_DIR) if f.endswith("-setup.exe")]
    return sorted(found, key=os.path.getmtime)


def build_app(skip_tests=False, verbose=False) -> int:
    banner(read_version())
    cargo_bin = os.path.join(os.path.expanduser("~"), ".cargo", "bin")
    if not shutil.which("cargo") and os.path.isdir(cargo_bin):
        os.environ["PATH"] += os.pathsep + cargo_bin
    npm, npx = shutil.which("npm"), shutil.which("npx")
    missing = [n for n, found in (("cargo", shutil.which("cargo")), ("npm", npm), ("npx", npx)) if not found]
    if missing:
        print(f"  {FAIL} Not found: {', '.join(missing)}. Install Rust (rustup) and Node.js first.\n")
        return 1

    b = Builder(total=7, verbose=verbose)
    try:
        b.run("Dependencies", [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                                "-r", "requirements.txt", NUITKA_REQ])
        if skip_tests:
            b.skip("Safety tests", "skipped with --no-test")
        else:
            b.run("Safety tests", [sys.executable, "-m", "pytest", "-q", "--color=no"], summarize=sum_pytest)
        b.run("Win11Debloat verification", [sys.executable, os.path.join("tools", "vendor_manifest.py"), "check"],
              summarize=sum_vendor)
        b.run("Backend build", backend_cmd(), stages=NUITKA_STAGES)
        copy_backend()
        b.run("Backend check", [sys.executable, os.path.join("tools", "check_backend.py"), BACKEND_TARGET],
              summarize=lambda _: dim(fmt_size(folder_size(BACKEND_TARGET))))
        b.run("Window dependencies", [npm, "install", "--no-audit", "--no-fund"], cwd=APP_DIR)
        b.run("Installer", [npx, "tauri", "build", "--config", "src-tauri/tauri.bundle.conf.json"], cwd=APP_DIR,
              summarize=lambda _: dim(fmt_size(os.path.getsize(installers()[-1]))) if installers() else "")
    except StepFailed as exc:
        print()
        print(f"  {FAIL} {bold(red(str(exc) + ' failed'))}, build stopped.")
        print(f"    {dim('Full output:')} {os.path.abspath(LOG_FILE)}")
        return 1
    except KeyboardInterrupt:
        print(f"\n  {WARN} Cancelled by user.\n")
        return 130
    finally:
        b.close()

    print()
    print(f"  {bold(green('Build complete'))}  {dim('·')} {fmt_time(time.monotonic() - b.started)}")
    for path in installers()[-1:]:
        print(f"    {dim('Installer:')} {bold(path)}")
    print()
    return 0


# --------------------------------------------------------------------------- #
def build(skip_tests=False, verbose=False, keep_cache=True) -> int:
    banner(read_version())
    if not os.path.isdir(BUILD_CACHE):
        print(f"  {dim('First build: may take a few minutes, later builds are faster thanks to the cache.')}")
        print()
    if "WindowsApps" in sys.executable:
        print(f"  {WARN} {yellow('Microsoft Store Python may give “Access Denied” with Nuitka; use the python.org build.')}\n")

    b = Builder(total=4, verbose=verbose)
    exe = os.path.join(DIST_DIR, EXE_NAME)
    try:
        b.run("Dependencies", [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                                "-r", "requirements.txt", NUITKA_REQ],
              summarize=lambda _: dim(f"Nuitka {nuitka_version()}".strip()))
        if skip_tests:
            b.skip("Safety tests", "skipped with --no-test")
        else:
            b.run("Safety tests", [sys.executable, "-m", "pytest", "-q", "--color=no"], summarize=sum_pytest)
        b.run("Win11Debloat verification", [sys.executable, os.path.join("tools", "vendor_manifest.py"), "check"],
              summarize=sum_vendor)
        b.run("Nuitka build", nuitka_cmd(keep_cache), stages=NUITKA_STAGES,
              summarize=lambda _: dim(fmt_size(os.path.getsize(exe))) if os.path.exists(exe) else "")
    except StepFailed as exc:
        print()
        print(f"  {FAIL} {bold(red(str(exc) + ' failed'))}, build stopped.")
        print(f"    {dim('Full output:')} {os.path.abspath(LOG_FILE)}")
        print()
        return 1
    except KeyboardInterrupt:
        print(f"\n  {WARN} Cancelled by user.\n")
        return 130
    finally:
        b.close()

    total = fmt_time(time.monotonic() - b.started)
    print()
    print(f"  {bold(green('Build complete'))}  {dim('·')} {total}")
    print(f"    {dim('EXE:')} {bold(os.path.abspath(exe))}")
    print(f"    {dim('Log:')} {os.path.abspath(LOG_FILE)}")
    print()
    return 0


def _reexec_in_venv():
    """If the project has a .venv, builds with its Python (installs nothing into the global Python)."""
    venv_py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    if os.path.exists(venv_py) and os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(venv_py):
        sys.exit(subprocess.call([venv_py, os.path.abspath(__file__)] + sys.argv[1:]))


if __name__ == "__main__":
    os.chdir(ROOT)
    if {"-h", "--help"} & set(sys.argv):
        print(__doc__.strip())
        sys.exit(0)
    unknown = [a for a in sys.argv[1:] if a not in ("--no-test", "--no-venv", "--verbose", "--no-cache", "--app")]
    if unknown:
        print(f"Unknown option: {' '.join(unknown)}\n\n{__doc__.strip()}")
        sys.exit(2)
    if "--no-venv" not in sys.argv:
        _reexec_in_venv()
    if "--app" in sys.argv:
        sys.exit(build_app(skip_tests="--no-test" in sys.argv, verbose="--verbose" in sys.argv))
    sys.exit(build(skip_tests="--no-test" in sys.argv, verbose="--verbose" in sys.argv,
                   keep_cache="--no-cache" not in sys.argv))
