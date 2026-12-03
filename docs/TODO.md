# 📝 mrd cleaner - To Do

### ✅ Done (v0.9.1)
- [x] Real cleanup engine (instead of a fake "sleep"), system file protection layer
- [x] Win11Debloat integration (verbatim copy + Turkish UI)
- [x] PC speed-up suggestions and automatic speed-up (with conflicting program check)
- [x] Scheduled task (Task Scheduler, at sign-in)
- [x] Log management (`%LOCALAPPDATA%\mrd-cln\logs`)
- [x] Report of total size deleted at the end of cleanup
- [x] winget timeout mechanism
- [x] Repair tab (SFC / DISM / restore point)
- [x] Saving the theme choice
- [x] Safety test suite + system integrity check as the final test

### ✅ Done (v0.9.5)
- [x] Dashboard home page (read-only gauges and "at a glance" tiles)
- [x] Startup, Disk, Services and Restore pages
- [x] Multi-language interface (12 languages, live switch)
- [x] GitHub Dark and GitHub Light themes

### 🟡 Next up
- [ ] "Undo" button that restores the previous power plan (`previous_power_scheme` is already saved)
- [ ] Mark already-applied settings in the Debloat tab (`regcheck.is_applied`)
- [ ] Browser caches (while the browser is closed)
- [ ] Translate the texts that come from outside `gui.py` (speed-up suggestions, conflict messages, cleanup log lines)

### 🔴 High priority
- [ ] Auto-updater (GitHub releases)
- [ ] Tool that automatically checks for Win11Debloat upstream updates
- [ ] Run Win11Debloat's own Pester tests in CI
