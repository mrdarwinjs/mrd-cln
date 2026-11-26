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
rem Bat zaten proje klasorunun icindeyse (..\main.py), yeni klon indirme: yereldekini calistir
if exist "%~dp0..\main.py" if exist "%~dp0..\mrdcln" (
    echo [+] Proje klasoru icinden calisiyor, yerel kopya kullaniliyor.
    cd /d "%~dp0.."
    goto START
)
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

:START
set "PY=python"
python --version >nul 2>nul || set "PY=py"
%PY% --version >nul 2>nul || (echo [HATA] Python bulunamadi. 'Add to PATH' secili mi? & pause & exit /b 1)
%PY% -m pip install -q -r requirements.txt
%PY% main.py
echo.
echo Islem tamamlandi.
pause
