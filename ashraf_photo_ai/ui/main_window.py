"""Main window: sidebar navigation + stacked pages."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QStackedWidget, QStatusBar, QVBoxLayout, QWidget)

from ..core.config import APP_NAME, APP_VERSION
from .pages import (BatchPage, BeautyPage, ComparePage, DashboardPage, EditPage, ExportPage,
                    HistoryPage, ImportPage, UpscalePage)
from .state import AppState

STYLE = """
* { font-family: "Segoe UI", "Tahoma", "Noto Sans Arabic", sans-serif; font-size: 13px; }
QMainWindow, QWidget { background: #1b1b1f; color: #e8e6e3; }
QLabel, QCheckBox, QRadioButton { background: transparent; }
#card QWidget, #infoBox { background: transparent; }
#sidebar { background: #121215; border: none; outline: 0; }
#sidebar::item:focus { outline: none; border: none; }
#sidebar::item { padding: 11px 14px; margin: 2px 8px; border-radius: 8px; color: #c9c7c3; }
#sidebar::item:selected { background: #2a2620; color: #e9c98a; }
#sidebar::item:hover:!selected { background: #1f1f24; }
#brand { color: #e9c98a; font-size: 17px; font-weight: 700; padding: 18px 14px 2px 14px; }
#brandSub { color: #8d8d96; padding: 0 14px 14px 14px; font-size: 11px; }
#pageTitle { font-size: 21px; font-weight: 700; color: #f2efe9; }
#section { font-size: 13px; font-weight: 700; color: #e9c98a; padding-top: 10px; }
#muted { color: #9a9aa3; }
#infoBox { background: #222227; border: 1px solid #2f2f36; border-radius: 10px; padding: 12px; color: #cfcdc8; }
#card { background: #232328; border: 1px solid #2f2f36; border-radius: 12px; }
#cardTitle { color: #9a9aa3; font-size: 12px; }
#cardValue { color: #f2efe9; font-size: 20px; font-weight: 700; }
#dropZone { border: 2px dashed #3a3a42; border-radius: 12px; color: #8d8d96; }
QPushButton { background: #2a2a30; border: 1px solid #3a3a42; border-radius: 8px; padding: 7px 14px; color: #e8e6e3; }
QPushButton:hover { background: #33333a; }
QPushButton:checked { background: #3a3326; border-color: #C9A35B; color: #f0d9a8; }
QPushButton:disabled { color: #6b6b72; background: #222226; }
QPushButton#primary { background: #C9A35B; color: #1b1b1f; border: none; font-weight: 700; }
QPushButton#primary:hover { background: #d8b46d; }
QPushButton#primary:disabled { background: #5e5340; color: #2a2a2a; }
QComboBox, QLineEdit, QSpinBox, QPlainTextEdit { background: #25252a; border: 1px solid #3a3a42; border-radius: 6px; padding: 5px; }
QComboBox QAbstractItemView { background: #25252a; selection-background-color: #3a3326; }
QSlider::groove:horizontal { height: 4px; background: #3a3a42; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #8a7444; border-radius: 2px; }
QSlider::handle:horizontal { background: #e9c98a; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; }
QProgressBar { background: #25252a; border: 1px solid #3a3a42; border-radius: 6px; text-align: center; height: 18px; }
QProgressBar::chunk { background: #C9A35B; border-radius: 5px; }
QGroupBox { border: 1px solid #2f2f36; border-radius: 10px; margin-top: 10px; padding: 10px; }
QListWidget { background: #18181b; border: 1px solid #2a2a30; border-radius: 8px; }
QTableWidget { background: #18181b; gridline-color: #2a2a30; border: 1px solid #2a2a30; }
QHeaderView::section { background: #232328; color: #c9c7c3; border: none; padding: 6px; }
QScrollArea { border: none; }
QStatusBar { background: #121215; color: #9a9aa3; }
QCheckBox, QRadioButton { spacing: 8px; }
QSplitter::handle { background: #222226; }
QToolTip { background: #2a2a30; color: #e8e6e3; border: 1px solid #3a3a42; }
"""

NAV = [
    ("home", "🏠  الرئيسية"),
    ("import", "📥  استيراد الصور"),
    ("edit", "🖼  تعديل صورة"),
    ("batch", "⚙  معالجة جماعية"),
    ("beauty", "✨  التجميل والوجوه"),
    ("upscale", "🔍  تكبير الصور"),
    ("export", "💾  إعدادات التصدير"),
    ("history", "🕘  سجل المعالجة"),
    ("compare", "◐  قبل / بعد"),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} – Professional Photography Enhancer  v{APP_VERSION}")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        self.state = AppState()
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebarWrap")
        side.setFixedWidth(230)
        side.setStyleSheet("background:#121215;")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        brand = QLabel("ASHRAF PHOTO AI")
        brand.setObjectName("brand")
        sub = QLabel("Professional Photography Enhancer")
        sub.setObjectName("brandSub")
        sl.addWidget(brand)
        sl.addWidget(sub)
        self.nav = QListWidget()
        self.nav.setObjectName("sidebar")
        self.nav.setIconSize(QSize(18, 18))
        for key, text in NAV:
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, key)
            self.nav.addItem(it)
        sl.addWidget(self.nav, 1)
        ver = QLabel(f"v{APP_VERSION} · CPU · Offline")
        ver.setObjectName("brandSub")
        sl.addWidget(ver)
        root.addWidget(side)

        self.stack = QStackedWidget()
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(22, 18, 22, 12)
        wl.addWidget(self.stack)
        root.addWidget(wrap, 1)

        s = self.state
        self.pages = {
            "home": DashboardPage(s, self.navigate),
            "import": ImportPage(s),
            "edit": EditPage(s),
            "batch": BatchPage(s),
            "beauty": BeautyPage(s),
            "upscale": UpscalePage(s),
            "export": ExportPage(s),
            "history": HistoryPage(s),
            "compare": ComparePage(s),
        }
        for key, _ in NAV:
            self.stack.addWidget(self.pages[key])
        self.setStatusBar(QStatusBar())
        s.status.connect(lambda m: self.statusBar().showMessage(m, 8000))
        self.nav.currentRowChanged.connect(self._page_changed)
        self._current_key = None
        self.nav.setCurrentRow(0)

        for seq, fn in (("Ctrl+O", lambda: self.pages["import"].add_files()),
                        ("Ctrl+Shift+O", lambda: self.pages["import"].add_folder()),
                        ("Ctrl+S", lambda: self.pages["edit"].export())):
            a = QAction(self)
            a.setShortcut(QKeySequence(seq))
            a.triggered.connect(fn)
            self.addAction(a)

    def navigate(self, key: str, action: str | None = None):
        keys = [k for k, _ in NAV]
        self.nav.setCurrentRow(keys.index(key))
        if key == "import" and action == "folder":
            self.pages["import"].add_folder()

    def _page_changed(self, row: int):
        key = NAV[row][0]
        if self._current_key and self._current_key != key:
            self.pages[self._current_key].on_hide()
        self._current_key = key
        self.stack.setCurrentIndex(row)
        self.pages[key].on_show()

    def closeEvent(self, e):
        batch = self.pages["batch"]
        if batch.thread is not None and batch.thread.isRunning():
            batch.thread.proc.cancel()
            batch.thread.wait(30000)
        self.state.save_settings()
        self.state.pool.waitForDone(5000)
        super().closeEvent(e)
