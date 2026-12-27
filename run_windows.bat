@echo off
chcp 65001 >nul
REM ============================================================
REM  Ashraf Photo AI - run from source (installs libraries the first time)
REM  A log of the installation is written to install_log.txt
REM ============================================================
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
set "PYW=.venv\Scripts\pythonw.exe"

REM 1) virtual environment (re-created if it is broken / half made)
if exist "%PY%" goto :have_venv
if exist .venv rmdir /s /q .venv
echo [1/3] Creating Python environment ...
python -m venv .venv
if errorlevel 1 goto :no_python
:have_venv

REM 2) libraries - only marked done after a COMPLETE install
if exist ".venv\install_ok.txt" goto :launch
echo [2/3] Installing libraries (first time only, about 200 MB, needs internet) ...
echo       Slow internet is OK: downloads resume and retry automatically.
set /a TRY=0
:pip_retry
set /a TRY+=1
echo       Attempt %TRY% of 5 ...
"%PY%" -m pip install --timeout 120 --retries 10 --disable-pip-version-check -r requirements.txt >> install_log.txt 2>&1
if not errorlevel 1 goto :pip_ok
if %TRY% GEQ 5 goto :install_failed
echo       Connection problem - retrying in 10 seconds ...
timeout /t 10 /nobreak >nul
goto :pip_retry
:pip_ok
"%PY%" main.py --selftest >> install_log.txt 2>&1
if errorlevel 1 goto :install_failed
echo ok> ".venv\install_ok.txt"
echo Installation complete.

:launch
echo [3/3] Starting Ashraf Photo AI ...
start "" "%PYW%" main.py %*
exit /b 0

:no_python
echo.
echo *** Python was not found. Install Python 3.12 (64-bit) from python.org
echo *** and tick "Add python.exe to PATH" during installation.
pause
exit /b 1

:install_failed
echo.
echo *** Installation failed. Details are in install_log.txt (last lines below):
powershell -NoProfile -Command "Get-Content install_log.txt -Tail 15"
echo.
echo Run this file again to retry (check your internet connection).
pause
exit /b 1
