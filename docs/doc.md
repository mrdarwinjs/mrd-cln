# mrd cleaner — Technical Documentation

> Version 1.0.0-rc2 · Python 3.12+ · Windows 10/11 · GPL-3.0
> Win11Debloat integration: [Raphire/Win11Debloat](https://github.com/Raphire/Win11Debloat) (MIT)

This document explains **how the project works**, **how it protects system files** and **how it is tested**. For a user-facing introduction see [README.md](../README.md).

---

## 1. Overview

mrd cleaner brings its jobs together in one interface:

| Tab | What it does | Effect on the system |
|---|---|---|
| **Dashboard** | Home page: memory, CPU and system-drive gauges, uptime, last cleanup, speed score, pending updates, startup count, quick actions | None (read-only) |
| **Cleanup** | Scans and deletes temporary files | Only allowlisted temp folders |
| **Speed up** | Analyzes the system, offers suggestions, applies them in one click | Depends on the suggestion (below) |
| **Startup** | Apps that start with Windows, each with its icon and its on/off state; a button opens Task Manager to change them | None (read-only) |
| **Disk** | Where the disk space goes: biggest folders of a drive, drill-down | None (strictly read-only) |
| **Debloat** | All Win11Debloat settings and app removal | Registry + apps (with backup) |
| **Services** | Background services with plain-language explanations of the well-known ones; a button opens the Windows Services console to change them | None (read-only) |
| **Repair** | SFC, DISM, restore point | Windows' own repair tools |
| **Restore** | Lists system restore points, creates a new one | Creates only; the app never deletes restore points |
| **Updates** | `winget upgrade` | App updates |
| **Difference** | What was added to this PC compared with a clean Windows 11 (folders, PATH, context menu, programs, with icons) | None (read-only) |
| **Theme** | 7 themes (Dark, Light, GitHub Dark, GitHub Light, Purple, Cyber, Ocean) and the glass effect | Appearance only |
| **Settings** | Language, automatic speed-up, dry run mode, safety preferences | — |

Run modes:

```bash
python main.py             # GUI (default)
python main.py --cli       # command-line interface (see below)
python main.py --auto      # automatic speed-up without a GUI (called by Task Scheduler)
python main.py --dry-run   # dry run: no files deleted, no settings changed
```

### Command line (`mrdcln/cli.py`)

Text menus (English) for everything the window does except themes and language: Dashboard, Cleanup, Speed up, Startup apps, Disk usage, Win11Debloat, Services, Repair, Restore points, App updates, Difference and Settings. It calls the same backend modules as the GUI, so the safety rules are the same. Anything that changes the system says what it will do and asks first; `--dry-run` applies to that run only and is never saved. Ctrl+C goes back one menu (it is ignored while repair, Debloat or an update is running). The EXE always opens its own console window for it, unless input and output are redirected.

### Tauri window (`app/`)

```
app/src (TypeScript)  --invoke-->  app/src-tauri/src/main.rs  --JSON lines-->  mrdcln/bridge.py
```

- `main.rs` only starts the backend, writes one JSON request per line to its stdin and forwards every line it prints to the window. It also relaunches the app as administrator.
- `mrdcln/bridge.py` has a fixed list of methods. Parameters are checked against what the backend knows (cleanup target ids, offered setting values, apps from the last update check). Changing methods run one at a time and check administrator rights and dry run. Closing the window never cuts a running repair or removal in half.
- Confirmations are shown by the window; text from the system (app names, paths) is always inserted as text, never as HTML, and the content security policy only allows local files.
- A release build runs only the packaged backend (`backend/mrd-cln-backend.exe` next to the app, installed per machine). Only development builds run `python bridge_main.py`.
- `python builder.py --app` builds the backend with Nuitka, checks it, and builds the NSIS installer. The sign-in task of the installed app runs `mrd-cln-backend.exe --auto`.
- Themes and translations are the Python ones; tests keep the theme colors equal and check every window text has a catalog entry.
- Not in the new window yet: the glass effect.

---

## 2. Folder layout

```
mrd-cln/
├── main.py                     Entry point (--gui / --cli / --auto / --dry-run)
├── app/                        Tauri window (src/ TypeScript, src-tauri/ Rust)
├── bridge_main.py              Entry point of the Tauri window's Python backend
├── builder.py                  Runs the tests, then builds the EXE with Nuitka
├── mrdcln/
│   ├── safety.py               ★ System file protection layer (all deletions go through here)
│   ├── cleaner.py              Temporary file cleanup
│   ├── optimizer.py            System analysis, suggestions, automatic speed-up
│   ├── conflicts.py            Detection of conflicting optimizer programs
│   ├── debloat.py              Win11Debloat bridge (+ restore point)
│   ├── regcheck.py             Compares Win11Debloat .reg files read-only
│   ├── sysinfo.py              Read-only system facts for the Dashboard (memory, CPU, drive, uptime, startup count)
│   ├── startup_apps.py         Startup entries + their on/off state (read-only)
│   ├── services_mgr.py         Service list (read-only)
│   ├── diskscan.py             Read-only folder size scan
│   ├── restore_points.py       List/create system restore points
│   ├── difference.py           Comparison with a stock Windows 11 install
│   ├── icons.py                Program/folder icons via the Windows API (no Pillow)
│   ├── i18n.py                 t()/N_(), language list, catalogs
│   ├── locales/                One catalog per language (tr de fr es pt it ru pl ja zh ko) + _template.json
│   ├── pages/                  One module per extra page (dashboard, startup, diskusage, services, restore)
│   ├── maintenance.py          SFC/DISM, winget, Task Scheduler
│   ├── settings.py             Persistent settings
│   ├── system.py               Single process launch point (no shell, empty stdin)
│   ├── paths.py                App/data folders
│   ├── cli.py                  Command-line interface
│   ├── bridge.py               JSON backend of the Tauri window
│   ├── fonts.py                Loads the bundled font
│   ├── gui.py                  customtkinter GUI (sidebar + pages)
│   ├── widgets.py              CanvasList: a smooth-scrolling list drawn on a single canvas
│   └── glass.py                Windows 11 glass (acrylic) background
├── vendor/
│   ├── Win11Debloat/           BYTE-IDENTICAL copy of upstream (491 files)
│   └── Win11Debloat.manifest.json   SHA-256 of every file + upstream commit
├── tools/
│   ├── vendor_manifest.py      Writes/verifies the manifest
│   ├── make_icon.py            Draws appicon/favicon.ico
│   ├── extract_strings.py      Collects every translatable text into locales/_template.json
│   └── check_backend.py        Smoke test of the compiled bridge backend
├── Windows/
│   ├── run_mrd_cln.bat         Opens the Tauri window (built, installed or from the sources)
│   └── old_python_gui_starter.bat   Opens the customtkinter window from this folder
├── appicon/favicon.ico         App icon (Python window and EXE)
├── fonts/                      Bundled interface font (Figtree, OFL)
├── docs/                       This document, TODO.md and loose notes
├── tests/                      pytest safety and functional tests
└── .gitattributes              Turns off line-ending conversion for vendor/**
```

User data lives under `%LOCALAPPDATA%\mrd-cln\`:
`settings.json`, `logs\`, `Win11Debloat\` (working copy).

---

## 3. System file protection (`mrdcln/safety.py`)

**Every file deletion** in the app goes through this module. A static test (`tests/test_static_safety.py`) fails if it finds `os.remove`, `shutil.rmtree` etc. in any other module.

### 3.1 Rules

1. **Allowlist.** Only items *inside* explicitly defined cleanup roots can be deleted. The root itself is never deleted.
2. **Blocklist (hard-protected).** Nothing inside the following can be deleted, even if it is allowlisted:
   - `Windows\System32`, `SysWOW64`, `WinSxS`, `servicing`, `Boot`, `Fonts`, `Installer`, `assembly`, `Microsoft.NET`, `SystemApps`, `INF`, `SoftwareDistribution`, `Prefetch` and other critical Windows subfolders
   - `Program Files`, `Program Files (x86)`, `System Volume Information`, `Recovery`, `EFI`
   - User data: `Documents`, `Desktop`, `Pictures`, `Videos`, `Music`, `Downloads`, `OneDrive`, `AppData\Roaming`
3. **Root validation.** A cleanup root cannot be a critical path such as a drive root, `Windows`, `Users`, `%USERPROFILE%`, `%ProgramData%` or `%LOCALAPPDATA%`, and cannot contain one. For example, if the `%TEMP%` variable gets corrupted and points to `C:\Windows\System32`, cleanup is **rejected**.
4. **Links/junctions are not followed.** If the real path (`realpath`) leaves the allowed root, the deletion is rejected. The junction itself is not deleted either; it is skipped.
5. **Age limit.** By default, files changed in the last 24 hours are not deleted (they may be in use).
6. **Files in use** are skipped silently.
7. **Fail-closed.** Any path that can't be accessed or verified is treated as "not deletable".

### 3.2 Cleanup targets (`cleaner.py`)

| Id | Location | Default | Administrator |
|---|---|---|---|
| `user_temp` | `%TEMP%` | ✔ | |
| `windows_temp` | `%SystemRoot%\Temp` | ✔ | ✔ |
| `crash_dumps` | `%LOCALAPPDATA%\CrashDumps` | ✔ | |
| `wer_archive` / `wer_queue` | `%ProgramData%\Microsoft\Windows\WER\...` | ✔ | ✔ |
| `d3d_cache` | `%LOCALAPPDATA%\D3DSCache` | ✔ | |
| `thumb_cache` | `...\Explorer\thumbcache_*.db` | ✔ | |
| `recycle_bin` | Windows API (`SHEmptyRecycleBinW`) | ✘ (asks for confirmation) | |

**Deliberately left alone:** the Windows Update cache (could break an update in progress), Prefetch (deleting it slows down startup), registry "cleaning" (no gain, high risk), browser data.

---

## 4. PC speed-up (`mrdcln/optimizer.py`)

### 4.1 Analysis (read-only)

`collect_snapshot()` reads the following and changes none of it:
RAM usage, free space on the system drive, size of cleanable files, number of startup apps (Run keys + Startup folders), uptime, active power plan, presence of a battery, and whether Win11Debloat settings are applied (`regcheck.py` compares Win11Debloat's own `.reg` files against the registry).

### 4.2 Suggestions

`suggest(snapshot)` is a pure function (no side effects, testable):

| Suggestion | Condition | Action | Automatic? |
|---|---|---|---|
| Clean up junk files | ≥ 200 MB | Cleanup | ✔ |
| Disk almost full | Free space < 15% | Opens Storage Sense | ✘ |
| Power saver is on | Power plan = Power saver | Switch to Balanced | ✔ |
| High performance | Desktop (no battery) + Balanced | High performance plan | ✘ |
| Too many startup apps | > 8 | Opens startup settings | ✘ |
| Restart your PC | Uptime > 72 hours | Info | ✘ |
| High memory usage | RAM ≥ 85% | Task Manager | ✘ |
| Reduce background load | Some performance preset settings not applied | Win11Debloat | ✔ |
| Reduce visual effects | RAM ≤ 8 GB + effects on | Win11Debloat | ✘ |

**Performance preset** (`debloat.PERFORMANCE_PRESET`): telemetry, suggestions, Bing search, lock screen tips, Edge ads, Copilot, Recall, Click to Do, AI service auto-start, startup delay, game recording (DVR), Delivery Optimization. A test verifies that **every** setting in this list has an undo (`Undo`) `.reg` file in Win11Debloat. Settings that can't be undone (e.g. `DisableWidgets`, `DisableStoreSearchSuggestions`) are left out for that reason.

### 4.3 Automatic speed-up

When Settings → **Automatic PC speed-up** is turned on:

1. **Conflict check** (below). If a conflicting program is present, the switch **does not turn on** and a warning is shown.
2. It runs every time the app starts (or at sign-in via the Task Scheduler task with `--auto`):
   - Conflicts are checked again; if any are found, **nothing is done** and automatic mode is turned off.
   - If the chosen interval (default 24 hours) hasn't passed since the last run, it doesn't run.
   - Only `auto_safe` suggestions are applied.
   - Without administrator rights, only user-level cleanup is done.
   - A restore point is created before the Win11Debloat step.
3. Task Scheduler task: `mrd-cln\AutoOptimize`, 5 minutes after sign-in, with highest privileges. Turned on and off from Settings.

---

## 5. Conflicting programs (`mrdcln/conflicts.py`)

Two optimizers overwrite each other's settings (power plan, services, registry). So automatic speed-up is not allowed if one of these programs is **installed** (Programs and Features) or **running** (`tasklist`):

CCleaner · IObit Advanced SystemCare · Wise Care 365 · Wise Game Booster · Razer Cortex · Glary Utilities · AVG TuneUp · Avast Cleanup · Ashampoo WinOptimizer · Auslogics BoostSpeed · Iolo System Mechanic · Advanced System Optimizer · Norton Utilities · Smart Game Booster · Microsoft PC Manager · Process Lasso · BleachBit · O&O ShutUp10 · Optimizer (hellzerg)

For manual actions (applying a single suggestion, Debloat), a **warning** is shown in the confirmation dialog if there is a conflict; the decision is left to the user. To add a program to the list, add a `KnownOptimizer` to the `KNOWN_OPTIMIZERS` tuple.

---

## 6. Win11Debloat integration (`mrdcln/debloat.py`)

### 6.1 Verbatim copy

`vendor/Win11Debloat/` is an **unmodified** copy of the upstream repository (`3d8feef…`, version 2026.10.30): PowerShell scripts, translations in 13 languages, `Regfiles` (+ `Undo`), WPF UI schemas, Pester tests, MIT license.

- `vendor/Win11Debloat.manifest.json` stores the SHA-256 of every file.
- `.gitattributes` (`vendor/** -text`) stops Git from changing line endings.
- Both a regular test and the final integrity test verify the copy is byte-identical.

**Updating:**

```bash
git clone --depth 1 https://github.com/Raphire/Win11Debloat.git /tmp/w11d
rm -rf vendor/Win11Debloat && cp -r /tmp/w11d vendor/Win11Debloat && rm -rf vendor/Win11Debloat/.git
python tools/vendor_manifest.py write <commit-sha>
python -m pytest
```

### 6.2 How it runs

1. GUI features are built by reading `Config/Features.json`, the categories, mutually exclusive option groups (`UiGroups`) and the English labels (`Config/Languages/en-US/*.json`).
2. Selections are validated: only real `[switch]` parameters from the `param()` block of `Win11Debloat.ps1` are accepted, app ids must exist in `Apps.json`, and two options from the same group can't be selected together.
3. **Parameters that are never sent:** `-ForceRemoveEdge`, `-Sysprep`, `-User`, `-SkipRegistryBackup`, `-ReplaceStart*`, `-Config`, `-AppRemovalTarget`.
4. Administrator rights are checked.
5. **The restore point is created FIRST, by mrd-cln.** In silent mode Win11Debloat carries on if it can't create one; mrd-cln **stops** instead (exit code 6). A restore point created in the last 24 hours is accepted (a Windows limit).
6. The script runs from the working copy in `%LOCALAPPDATA%\mrd-cln\Win11Debloat\` as `powershell.exe -File Win11Debloat.ps1 -Silent -LogPath … -<Settings> [-RemoveApps -Apps …]`. stdin is connected to nothing: if an unexpected prompt appears, the answer is "no" and the process doesn't hang.
7. Win11Debloat takes its own registry backup (`%LOCALAPPDATA%\Win11Debloat\Backups`). To undo, use **Original Win11Debloat GUI → Restore from backup**.

**Settings marked as risky** (⚠, never used in automatic mode): BitLocker auto-encryption, driver updates, Find My Device, Storage Sense, the Start menu for all users, Modern Standby networking, installing Sandbox/WSL.

---

## 7. Tests

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest -v
```

### 7.1 Test safety net (`tests/conftest.py`)

Tests **can't do anything to the real system**:

| Protection | How |
|---|---|
| Starting processes | `mrdcln.system._popen` and `os.startfile` are blocked; tests that need them use a fake command runner |
| Deleting files | `os.remove/unlink/rmdir` and `shutil.rmtree` are blocked outside the pytest temp folder |
| Registry | `winreg.SetValue*/CreateKey*/DeleteKey*/DeleteValue` are blocked |
| Recycle Bin | Emptying it is blocked |
| User data | `%LOCALAPPDATA%` is redirected to a temp folder |

Every blocked attempt is recorded and fails the test. `tests/test_guard.py` verifies that this blocking actually works.

### 7.2 Final test: system integrity

A **read-only** snapshot is taken at the start of the session; `tests/test_zz_final_system_integrity.py` (`@pytest.mark.final`) **always runs last** and compares:

- 13 critical Windows files (size + modification time; SHA-256 for `ntdll.dll`, `kernel32.dll`, `cmd.exe`, `hosts`)
- File counts in the `System32\drivers`, `WindowsPowerShell` and `Fonts` folders
- **All** registry values Win11Debloat could change (~230 values) + the HKCU/HKLM `Run` keys
- The active power plan and whether the `mrd-cln\AutoOptimize` task exists
- A 90-day-old **canary file** placed in the real `%TEMP%` (a real cleanup run would delete it)
- That `vendor/Win11Debloat` is byte-identical

A single difference fails the test. Note: the `System32\config\SYSTEM` and `SOFTWARE` registry hives can't be read without administrator rights; when running as a standard user they are only compared as "inaccessible".

### 7.3 Test files

| File | Coverage |
|---|---|
| `test_safety.py` | Real system paths can't be deleted, `..` escapes, junction/symlink escapes, hijacked environment variables, age limit, dry run |
| `test_cleaner.py` | Real cleanup flow, the `%TEMP%=System32` attack, pattern targets |
| `test_debloat.py` | Verbatim copy, MIT license, parameter injection, blocked parameters, stopping without a restore point, command order |
| `test_optimizer.py` | Suggestion rules, conflict detection (no false positives), blocking of automatic mode, interval, non-administrator mode, settings |
| `test_static_safety.py` | No `shell=True`, `bcdedit`, `takeown`, `reg delete`, `vssadmin`, `Remove-Item`… in the source; deletion only in `safety.py` |
| `test_dashboard.py` | sysinfo readers (CPU deltas, uptime, Run keys), gauges, tiles, the 2 s loop starting/stopping, language rebuild, hooks from the other pages |
| `test_i18n.py`, `test_pages_i18n.py` | `t()` fallback and placeholders, live language switch, every page text translated into all 11 languages |
| `test_github_themes.py`, `test_icons.py` | GitHub themes; icon extraction and PNG/alpha helpers |
| `test_ui_lazy.py` | Lazy page building: on demand, idle completion, theme and language changes with pages still pending |
| `test_ui_fonts.py` | Bundled font per language, font and icon files, builder embeds them |
| `test_cli.py` | Command-line menus with scripted input: confirmations, dry run, administrator checks, only the chosen items are applied |
| `test_bridge.py` | The window's backend: refused methods and values, administrator and dry-run checks, theme and translation parity |
| `test_app_packaging.py` | Installer build steps and the backend's `--auto` |
| `test_gui.py` | All tabs/themes, list interaction with real click events, radio group exclusivity, app search, scrolling to a category, the auto switch staying off on conflict, plain upper-case list headers |
| `test_guard.py` | The test safety net itself |
| `test_zz_final_system_integrity.py` | **Final test:** the system didn't change |

`builder.py` runs all tests and the vendor verification before building; if even one fails, no EXE is produced.

---

## 8. Building

```bash
python builder.py
```

Nuitka `--onefile` produces `derlenmis_program\main.exe`. `vendor/`, `appicon/` and `fonts/` are embedded in the EXE, and the EXE asks for administrator rights (`--windows-uac-admin`). Because the onefile temp folder is deleted when the program exits, Win11Debloat is copied to `%LOCALAPPDATA%\mrd-cln\Win11Debloat\` and run from there (the copy is stamped with the manifest hash).

---

## 9. Interface

- **Layout:** navigation bar on the left (Segoe Fluent icons), page on the right. Pages are laid out so they don't need scrolling; list and log areas fill the remaining height.
- **Fonts:** the bundled *Figtree* (`fonts/`, registered for this process only, nothing is installed), *Cascadia Mono* for logs. Russian, Japanese, Chinese and Korean use Windows 11's *Segoe UI Variable* because Figtree lacks those letters; it is also the fallback if the font can't be loaded.
- **Icon:** `appicon/favicon.ico` is drawn by `tools/make_icon.py`. The window opens DPI-aware (no blurry text).
- **Scrolling:** customtkinter's scrollable frame creates a separate native window for every row; with hundreds of rows, text slides and overlaps while scrolling. So all long lists (`widgets.CanvasList`) are **drawn on a single tk.Canvas**: checkboxes, radios, switches and "Apply" buttons are canvas items. Scrolling is a single paint, and text stays sharp in every frame.
- **Glass effect (`glass.py`):** on Windows 11 22H2+, in dark themes. The whole window uses the DWM acrylic accent (`SetWindowCompositionAttribute`, `ACCENT_ENABLE_ACRYLICBLURBEHIND`) tinted with the theme's background color, macOS-vibrancy style. DWM composites Tk's GDI pixels additively over the blur, so the window ground is pure black (clear glass) and `gui.glass_palette()` dims the surface colors: cards and the sidebar show up as lighter translucent layers while text stays crisp. Nothing is click-through. The title bar can't be glass (an extended frame turns the accent black), so it gets a matching solid tint. It can be turned off on the Theme page; light themes and older Windows use a solid color.
- **Speed:** only the visible page is built at startup; the others are built one at a time once the window is up (`App._idle_build`), or on first visit. A tab switch repaints only the two sidebar rows that changed, and a theme change unmaps the background pages so they are not redrawn.
- **Pages (`mrdcln/pages`):** the newer tabs are one module each. A page module exposes `NAME` (English tab name, marked with `N_()`), `GLYPH`, `build(app, frame)` and `STRINGS` (its own translations, `{english: {code: text}}`). `pages/__init__.py` decides where each tab sits in the sidebar. A broken page module is skipped instead of stopping the app.
- **Dashboard (`pages/dashboard.py`):** read-only. Gauges (RAM via `GlobalMemoryStatusEx`, CPU load from `GetSystemTimes` deltas, system drive via `shutil.disk_usage`) refresh every 2 s **only while the Dashboard is the active tab**; the loop ends by itself on another tab, when the window is destroyed or when the UI is rebuilt. Tiles show what other pages remembered in `settings.json` (`last_clean`, `last_speed`, `last_update_check`; a dry-run cleanup is not recorded) plus the number of HKCU/HKLM `Run` entries. Tiles and quick actions only switch tabs.
- **Sidebar:** 13 tabs in compact rows; checked at the minimum window size (1020x700) in all 12 languages so no label is clipped and the status block always stays visible.
- **Languages (`i18n.py`):** Turkish, English, German, French, Spanish, Portuguese, Italian, Russian, Polish, Japanese, Chinese (Simplified) and Korean. Every user-visible text goes through `t()`; a missing or broken translation falls back to English. Picking a language on the Settings page rebuilds the sidebar and pages at once (the open tab is kept); while a task is running the choice is only saved. Run `python tools/extract_strings.py` after adding or changing a text.
- **Themes:** 7 themes; GitHub Dark/Light use GitHub's own colors. Light themes use a solid background (no glass).
- **Threads:** long operations run in the background; UI updates go through a queue on the main thread (Tkinter isn't thread-safe).

---

## 10. License

- mrd cleaner: **GPL-3.0** ([LICENSE](../LICENSE))
- Figtree font: **SIL OFL 1.1**, © The Figtree Project Authors ([fonts/OFL.txt](../fonts/OFL.txt))
- Win11Debloat: **MIT**, © Raphire ([vendor/Win11Debloat/LICENSE](../vendor/Win11Debloat/LICENSE)). MIT is compatible with GPL-3.0; the copyright and license notices are preserved.
