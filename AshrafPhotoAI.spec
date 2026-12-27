# PyInstaller spec - build on Windows with:  build_windows.bat   (or: pyinstaller AshrafPhotoAI.spec)
# Produces dist\AshrafPhotoAI\AshrafPhotoAI.exe (a folder build: starts fast, easy to update models).
import os
import cv2
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

block_cipher = None
root = os.path.abspath(".")

datas = [
    (os.path.join(root, "models"), "models"),          # FSRCNN/ESPCN + Haar cascades (+ optional YuNet)
    (os.path.join(root, "assets"), "assets"),
]
# OpenCV's own Haar cascades (also bundled in models/cascades as a fallback)
datas += [(os.path.join(cv2.data.haarcascades, f), os.path.join("cv2", "data"))
          for f in os.listdir(cv2.data.haarcascades) if f.endswith(".xml")]
datas += collect_data_files("rawpy")

a = Analysis(
    ["main.py"],
    pathex=[root],
    binaries=collect_dynamic_libs("rawpy"),
    datas=datas,
    hiddenimports=["piexif", "rawpy._rawpy", "PIL.TiffImagePlugin", "PIL.PngImagePlugin", "PIL.JpegImagePlugin"],
    excludes=["tkinter", "matplotlib", "skimage", "scipy", "pandas", "IPython",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtPdf"],
    noarchive=False,
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="AshrafPhotoAI",
    icon=os.path.join(root, "assets", "icon.ico"),
    console=False,            # GUI app, no black console window
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="AshrafPhotoAI")
