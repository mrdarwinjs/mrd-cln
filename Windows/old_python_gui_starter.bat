@echo off
rem Starts the old Python (customtkinter) window.
rem Inside the project folder it runs that copy; on its own it downloads the project next to itself.
rem Arguments are passed on, e.g.  old_python_gui_starter.bat --dry-run
setlocal
title mrd-cln (Python window)
echo ======================================================
echo           mrd-cln - Python window starter
echo ======================================================
echo.

set "ROOT=%~dp0.."
if exist "%ROOT%\main.py" if exist "%ROOT%\mrdcln\gui.py" goto FOUND

rem --- standalone: download or update a copy next to this file (needs Git) ---
set "ROOT=%~dp0mrd-cln"
where git >nul 2>nul || (echo [ERROR] Git not found. Install Git or run this from the project folder. & goto FAILED)
if exist "%ROOT%\main.py" (
    echo [+] Checking for updates...
    git -C "%ROOT%" pull --ff-only || echo [!] Update failed, using the copy that is already here.
) else (
    if exist "%ROOT%" (
        echo [!] Folder looks broken, downloading again...
        rd /s /q "%ROOT%"
    )
    echo [+] Downloading from GitHub...
    git clone https://github.com/mrdarwinjs/mrd-cln.git "%ROOT%" || (echo [ERROR] Could not download the repo. & goto FAILED)
)

:FOUND
cd /d "%ROOT%" || goto FAILED
echo [+] Project folder: %CD%

rem --- Python: the project's .venv first, then python, then the py launcher ---
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY (echo [ERROR] Python not found. Was 'Add to PATH' checked? & goto FAILED)
echo [+] Python: %PY%

%PY% -c "import customtkinter" >nul 2>nul
if errorlevel 1 (
    echo [+] Installing customtkinter...
    %PY% -m pip install -q "customtkinter>=5.2,<7" || (echo [ERROR] Could not install customtkinter. & goto FAILED)
)

echo [+] Starting the window...
%PY% -X faulthandler main.py %*
if errorlevel 1 (echo [ERROR] The window stopped with error code %errorlevel%. & goto FAILED)
exit /b 0

:FAILED
echo.
echo Something went wrong, see the messages above.
pause
exit /b 1
