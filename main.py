"""Ashraf Photo AI – Professional Photography Enhancer.  Start with:  python main.py"""
import os
import sys
import traceback


def selftest() -> int:
    """`AshrafPhotoAI.exe --selftest` : checks that all engines load (no window)."""
    import numpy as np
    from ashraf_photo_ai.core import faces, upscale
    from ashraf_photo_ai.core.config import EditParams, models_dir
    from ashraf_photo_ai.core.pipeline import full_process
    ok = True
    img = np.full((240, 320, 3), 0.5, np.float32)
    clf = faces._cascade("haarcascade_frontalface_default.xml")
    print("models folder :", models_dir())
    print("face detector :", "YuNet" if faces.yunet_available() else ("Haar OK" if not clf.empty() else "MISSING"))
    ok &= not clf.empty()
    for s in (2, 4):
        print(f"AI upscale x{s}:", upscale.sr_model_available(s) or "not available (Lanczos only)")
    r = full_process(img, EditParams(), [], export_factor=2)
    print("pipeline      :", r.image.shape)
    ok &= r.image.shape[:2] == (480, 640)
    print("SELFTEST", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if sys.platform == "win32":
        try:   # own taskbar icon + crisp text on high-DPI screens
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AshrafPhotoAI.Enhancer.1")
        except Exception:
            pass
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
    import cv2
    cv2.setNumThreads(max(1, (os.cpu_count() or 4)))
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    from ashraf_photo_ai.ui.main_window import STYLE, MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Ashraf Photo AI")
    app.setOrganizationName("AshrafPhotoAI")
    app.setLayoutDirection(Qt.RightToLeft)      # Arabic interface
    app.setStyleSheet(STYLE)
    from PySide6.QtGui import QIcon
    from ashraf_photo_ai.core.config import resource_dir
    icon = resource_dir() / "assets" / "icon.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))

    def excepthook(t, v, tb):
        msg = "".join(traceback.format_exception(t, v, tb))
        sys.stderr.write(msg)
        try:
            QMessageBox.critical(None, "خطأ غير متوقع", msg[-3000:])
        except Exception:
            pass
    sys.excepthook = excepthook

    w = MainWindow()
    if len(sys.argv) > 1:
        w.state.add_paths(sys.argv[1:])
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
