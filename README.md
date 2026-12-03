# mrd cleaner

A small cleanup and speed-up tool I wrote for Windows 10/11. It clears out temp files, looks at your system and suggests what could be improved, and it ships with [Win11Debloat](https://github.com/Raphire/Win11Debloat) built in. The thing I cared about most was never touching system files, which is why the test side is a bit crowded.

Current version: **1.0.0-rc2** (rc)

## What it does

- Cleans temp folders, crash dumps, error reports and caches. Windows, Program Files and your own files are never deleted.
- Looks at RAM, disk, startup apps, the power plan and background services, then suggests changes. The safe ones can be applied with one click.
- Has an auto speed-up mode (turn it on in Settings). If another optimizer like CCleaner or Razer Cortex is installed, it refuses to run so the two don't fight each other.
- Gives you Win11Debloat's 98 settings and 162 apps in its own interface. You can still open the original Win11Debloat window if you prefer.
- Creates a restore point before changing anything on the system, and won't start at all if it can't. Dry-run mode shows what would change first.
- The Repair tab has SFC, DISM and system restore.
- Updates installed apps through winget, with the download size of each app and a progress bar.
- Has a Dashboard as the home page: memory, CPU and disk gauges, uptime, and what you did last (cleanup, speed analysis, update check). It is read-only.
- Shows and switches the apps that start with Windows (only the "enabled" flag Task Manager uses; nothing is deleted).
- Shows where your disk space goes, read-only.
- Lists background services with plain explanations of the well-known ones. It only shows them; a button opens the Windows Services console if you want to change something.
- Lists system restore points and can create one. It never deletes restore points.
- The Difference tab shows what was added to your PC compared with a clean Windows 11.
- Comes with 7 themes (including GitHub Dark and GitHub Light) and remembers the one you pick.
- Speaks 12 languages (Turkish, English, German, French, Spanish, Portuguese, Italian, Russian, Polish, Japanese, Chinese, Korean). Pick one in Settings and it changes right away.

## The 1.0 window

1.0 has a new window written with Tauri (Rust, with the screens in TypeScript). The work itself is still done by the same Python code, so the safety rules are the same. The Python window is still there (`python main.py`). The glass effect is not in the new window yet.

```bash
cd app
npm install
npx tauri dev              # run it from the sources (needs Rust and the Visual Studio C++ Build Tools)
cd ..
python builder.py --app    # tests, then a single installer with the Python backend inside
```

The installer ends up in `app/src-tauri/target/release/bundle/nsis/`.

## Setup

You need Python 3.12 or newer (I test on 3.15). Debloat and Repair need administrator rights, and updates need winget.

```bash
git clone https://github.com/mrdarwinjs/mrd-cln.git
cd mrd-cln
pip install -r requirements.txt
python main.py              # GUI
python main.py --cli        # command line, same features as the window
python main.py --dry-run    # dry run, nothing gets changed
```

On Windows, `Windows\run_mrd_cln.bat` opens the new 1.0 window if it is already built or installed (it asks before compiling anything). `Windows\old_python_gui_starter.bat` starts the Python window. In the EXE build, `main.exe --cli` opens its own console.

## Branches

- `stable`: the tested version that works. Download this one if you just want to use it.
- `rc`: the next version I'm working on. New stuff lands here first, so things may be broken now and then.

Versions look like `1.0.0-rc1`: release candidates live on `rc` and are tagged `v1.0.0-rc1`, `v1.0.0-rc2`, ... Once a candidate has been tested, the same code goes to `stable` as `1.0.0` (tag `v1.0.0`).

## Tests

```bash
python -m pytest -v
```

The tests don't touch the real system: starting processes, deleting files and writing to the registry are all blocked while they run. The last test takes a snapshot of the system before and after the run and compares the two. It checks SHA-256 hashes of critical Windows files, about 230 registry values, the power plan, and a canary file dropped into the real `%TEMP%`. If anything changed, the test fails. More details in [docs/doc.md](docs/doc.md).

## Building the EXE

```bash
python builder.py
```

It runs the whole test suite before building and refuses to build if even one test fails. If there's a `.venv` in the project folder it builds with that; pass `--no-venv` if you don't want it to.

## License

GNU GPL v3.0, see [LICENSE](LICENSE). The program comes as is, with no warranty.

The interface font is [Figtree](https://github.com/erikdkennedy/figtree), under the SIL Open Font License ([fonts/OFL.txt](fonts/OFL.txt)).

Win11Debloat is Raphire's project and is MIT licensed ([vendor/Win11Debloat/LICENSE](vendor/Win11Debloat/LICENSE)). It sits unmodified under `vendor/Win11Debloat`.
