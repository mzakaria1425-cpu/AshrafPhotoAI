@echo off
chcp 65001 >nul
REM Run Ashraf Photo AI from source (installs the libraries the first time).
cd /d "%~dp0"
if not exist .venv (
    echo First run: installing libraries, please wait ...
    python -m venv .venv || goto :error
    call .venv\Scripts\activate.bat
    python -m pip install --upgrade pip
    pip install -r requirements.txt || goto :error
) else (
    call .venv\Scripts\activate.bat
)
start "" pythonw main.py %*
exit /b 0
:error
echo *** Installation failed. Make sure Python 3.10-3.13 64-bit is installed and in PATH. ***
pause
exit /b 1
