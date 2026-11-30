@echo off
setlocal
title mrd-cln Loader
color 0B
echo ======================================================
echo           mrd-cln SYSTEM OPTIMIZER LOADER
echo ======================================================
echo.

where git >nul 2>nul || (echo [ERROR] Git not found. & pause & exit /b 1)

cd /d "%~dp0"
rem If the bat is already inside the project folder (..\main.py), don't clone again: run the local copy
if exist "%~dp0..\main.py" if exist "%~dp0..\mrdcln" (
    echo [+] Running from inside the project folder, using the local copy.
    cd /d "%~dp0.."
    goto START
)
if exist "mrd-cln\main.py" goto UPDATE
if exist "mrd-cln" (
    echo [!] Folder looks broken, downloading again...
    rd /s /q "mrd-cln"
)
echo [+] Downloading from GitHub...
git clone https://github.com/mrdarwinjs/mrd-cln.git || (echo [ERROR] Could not download the repo. & pause & exit /b 1)
goto RUN

:UPDATE
echo [+] Checking for updates...
git -C "mrd-cln" pull --ff-only

:RUN
cd /d "%~dp0mrd-cln"

:START
set "PY=python"
python --version >nul 2>nul || set "PY=py"
%PY% --version >nul 2>nul || (echo [ERROR] Python not found. Was 'Add to PATH' checked? & pause & exit /b 1)
%PY% -m pip install -q -r requirements.txt
%PY% main.py
echo.
echo Done.
pause
