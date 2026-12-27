@echo off
chcp 65001 >nul
REM ============================================================
REM  Ashraf Photo AI - build AshrafPhotoAI.exe on Windows 11
REM  Requirements: Python 3.10-3.13 (64-bit) from python.org,
REM  with "Add python.exe to PATH" ticked during installation.
REM ============================================================
cd /d "%~dp0"

echo [1/4] Creating virtual environment .venv ...
if not exist .venv (
    python -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat || goto :error

echo [2/4] Installing libraries (needs internet only this once) ...
python -m pip install --timeout 120 --retries 10 --disable-pip-version-check -r requirements.txt pyinstaller || python -m pip install --timeout 120 --retries 10 --disable-pip-version-check -r requirements.txt pyinstaller || goto :error

echo [3/4] Quick self-check ...
python -c "import cv2, rawpy, PySide6, numpy, PIL; print('OpenCV', cv2.__version__); assert cv2.__version__.startswith('4'), 'OpenCV 4.x required'" || goto :error

echo [4/4] Building the program (a few minutes) ...
pyinstaller --noconfirm --clean AshrafPhotoAI.spec || goto :error

echo.
echo ============================================================
echo  DONE.  The program is in:  dist\AshrafPhotoAI\AshrafPhotoAI.exe
echo  Copy the whole folder dist\AshrafPhotoAI anywhere you like.
echo ============================================================
pause
exit /b 0

:error
echo.
echo *** Build failed. See the messages above. ***
pause
exit /b 1
