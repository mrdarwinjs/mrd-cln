@echo off
rem Starts the mrd cleaner window (Tauri/Rust). Nothing is compiled unless you say yes.
rem Arguments are passed on, e.g.  run_mrd_cln.bat --dry-run
setlocal
title mrd cleaner
set "ROOT=%~dp0.."

rem 1) built in this folder, 2) installed with the setup file
set "APP=%ROOT%\app\src-tauri\target\release\mrd-cleaner.exe"
if exist "%APP%" if exist "%ROOT%\app\src-tauri\target\release\backend\mrd-cln-backend.exe" goto RUN
set "APP=%ProgramFiles%\mrd cleaner\mrd-cleaner.exe"
if exist "%APP%" goto RUN

echo No ready-built mrd cleaner was found.
if not exist "%ROOT%\app\package.json" goto HELP
echo It can be started from the sources instead. This compiles it, needs Rust,
echo Node.js, Python and the Visual Studio C++ Build Tools, and the first time takes minutes.
set "ANSWER=n"
set /p "ANSWER=Start from the sources? [y/N] "
if /i not "%ANSWER%"=="y" goto HELP
cd /d "%ROOT%\app"
if not exist node_modules call npm install || goto FAILED
if "%~1"=="" (call npx tauri dev) else (call npx tauri dev -- -- %*)
if errorlevel 1 goto FAILED
exit /b 0

:RUN
start "" "%APP%" %*
exit /b 0

:HELP
echo.
echo Build the installer with:   python builder.py --app
echo Or use the old Python window: old_python_gui_starter.bat
pause
exit /b 1

:FAILED
echo [ERROR] Could not start. See the messages above.
pause
exit /b 1
