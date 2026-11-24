@echo off
setlocal
title mrd-cln Loader
color 0B
echo ======================================================
echo           mrd-cln SYSTEM OPTIMIZER LOADER
echo ======================================================
echo.

where git >nul 2>nul || (echo [HATA] Git bulunamadi. & pause & exit /b 1)

cd /d "%~dp0"
if exist "mrd-cln\main.py" goto UPDATE
if exist "mrd-cln" (
    echo [!] Klasor hatali gorunuyor, yeniden indiriliyor...
    rd /s /q "mrd-cln"
)
echo [+] Github'dan indiriliyor...
git clone https://github.com/mrdarwinjs/mrd-cln.git || (echo [HATA] Repo indirilemedi. & pause & exit /b 1)
goto RUN

:UPDATE
echo [+] Guncellemeler denetleniyor...
git -C "mrd-cln" pull --ff-only

:RUN
cd /d "%~dp0mrd-cln"
set "PY=python"
python --version >nul 2>nul || set "PY=py"
%PY% --version >nul 2>nul || (echo [HATA] Python bulunamadi. 'Add to PATH' secili mi? & pause & exit /b 1)
%PY% -m pip install -q -r requirements.txt
%PY% main.py
echo.
echo Islem tamamlandi.
pause
