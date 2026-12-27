"""The nine main pages of the application."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QScrollArea,
                               QSlider, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..core import history
from ..core.config import (ENHANCED_DIR_NAME, FACE_OFF, FACE_STANDARD, FACE_STRICT, PRESET_AR,
                           PRESETS, SLIDER_FIELDS, SUPPORTED_EXTENSIONS, EditParams, FaceOverride,
                           apply_preset)
from ..core.faces import detector_name, yunet_available
from ..core.image_io import to_uint8
from ..core.upscale import sr_model_available, upscale
from .state import AppState, BatchThread, Task, export_single, render_preview, thumbnail_qimage, to_qimage
from .widgets import Card, CompareView, SliderRow, page_header, section_title

FACE_MODES = [
    (FACE_STANDARD, "حماية قياسية (موصى بها)"),
    (FACE_STRICT, "حماية صارمة - بكسلات الوجه الأصلية كما هي"),
    (FACE_OFF, "بدون حماية (غير موصى به)"),
]

FILE_FILTER = "Photos (" + " ".join("*" + e for e in sorted(SUPPORTED_EXTENSIONS)) + \
              " " + " ".join("*" + e.upper() for e in sorted(SUPPORTED_EXTENSIONS)) + ")"


def open_folder(path: str):
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def button(text: str, primary: bool = False, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class Page(QWidget):
    def __init__(self, state: AppState):
        super().__init__()
        self.state = state

    def on_show(self):
        pass

    def on_hide(self):
        ctrl = getattr(self, "ctrl", None)
        if ctrl is not None:
            ctrl.active = False


# ---------------------------------------------------------------------------------------------
# 1. Home dashboard
# ---------------------------------------------------------------------------------------------
class DashboardPage(Page):
    def __init__(self, state, navigate):
        super().__init__(state)
        self.navigate = navigate
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("أشرف فوتو AI - استوديو تحسين الصور الاحترافي",
                                  "تحسين تلقائي لصور الأعراس والمناسبات والبورتريه مع الحفاظ التام على ملامح الوجوه. "
                                  "يعمل بدون إنترنت على المعالج (CPU)."))
        grid = QGridLayout()
        self.c_images = Card("الصور المستوردة", "0", "في الجلسة الحالية")
        self.c_done = Card("صور تمت معالجتها", "0", "من سجل المعالجة")
        self.c_faces = Card("كاشف الوجوه", detector_name(),
                            "نموذج YuNet مُثبّت ✓" if yunet_available() else
                            "Haar مدمج. لدقة أعلى ضع ملف YuNet في مجلد models")
        sr2, sr4 = sr_model_available(2), sr_model_available(4)
        self.c_ai = Card("التكبير الذكي", "متاح" if (sr2 and sr4) else "تحفظي فقط",
                         f"x2: {sr2 or '—'}  |  x4: {sr4 or '—'}")
        for i, c in enumerate([self.c_images, self.c_done, self.c_faces, self.c_ai]):
            grid.addWidget(c, 0, i)
        lay.addLayout(grid)

        lay.addWidget(section_title("ابدأ بسرعة"))
        row = QHBoxLayout()
        b1 = button("📁  استيراد مجلد صور", True)
        b1.clicked.connect(lambda: navigate("import", "folder"))
        b2 = button("🖼  تعديل صورة واحدة")
        b2.clicked.connect(lambda: navigate("edit"))
        b3 = button("⚙  معالجة دفعة كاملة")
        b3.clicked.connect(lambda: navigate("batch"))
        for b in (b1, b2, b3):
            b.setMinimumHeight(48)
            row.addWidget(b)
        lay.addLayout(row)

        lay.addWidget(section_title("مبادئ البرنامج"))
        info = QLabel(
            "• لا يتم تعديل الملفات الأصلية أبداً — تُحفظ النتائج في مجلد <b>Enhanced</b> بنفس اسم الملف.<br>"
            "• كل صورة تُحلَّل على حدة (إضاءة، توازن أبيض، تشويش، حدة) — لا تُطبَّق نفس القيم على كل الصور بشكل أعمى.<br>"
            "• الوجوه: لا يتم تغيير شكل الوجه أو العينين أو الأنف أو الشفاه أو التعابير. لا توليد ولا استبدال للوجوه.<br>"
            "• إذا لم يُكتشف أي وجه يتم إيقاف تجميل البشرة تلقائياً بدلاً من المخاطرة.<br>"
            "• التكبير لا يستطيع استعادة تفاصيل لم تلتقطها الكاميرا أصلاً — هو يحسّن الحواف ويمنع التمويه فقط.")
        info.setWordWrap(True)
        info.setObjectName("infoBox")
        lay.addWidget(info)
        lay.addStretch(1)

    def on_show(self):
        self.c_images.value.setText(str(len(self.state.images)))
        h = history.load_history()
        self.c_done.value.setText(str(sum(e.get("done", 0) for e in h)))


# ---------------------------------------------------------------------------------------------
# 2. Import
# ---------------------------------------------------------------------------------------------
class ImportPage(Page):
    def __init__(self, state):
        super().__init__(state)
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("استيراد الصور",
                                  "JPEG · PNG · TIFF · Nikon NEF وصيغ RAW الشائعة. اسحب الصور أو المجلدات وأفلتها هنا."))
        bar = QHBoxLayout()
        self.b_files = button("إضافة صور", True)
        self.b_folder = button("إضافة مجلد")
        self.b_remove = button("إزالة المحدد")
        self.b_clear = button("مسح الكل")
        self.count = QLabel("")
        self.count.setObjectName("muted")
        for b in (self.b_files, self.b_folder, self.b_remove, self.b_clear):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.count)
        lay.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(150, 110))
        self.list.setGridSize(QSize(176, 150))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setWordWrap(True)
        split.addWidget(self.list)
        right = QWidget()
        rl = QVBoxLayout(right)
        self.preview = QLabel("اسحب الصور إلى هنا\nأو استخدم زر «إضافة صور»")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(320, 240)
        self.preview.setObjectName("dropZone")
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setObjectName("muted")
        rl.addWidget(self.preview, 1)
        rl.addWidget(self.info)
        split.addWidget(right)
        split.setSizes([700, 400])
        lay.addWidget(split, 1)

        self.b_files.clicked.connect(self.add_files)
        self.b_folder.clicked.connect(self.add_folder)
        self.b_remove.clicked.connect(self.remove_selected)
        self.b_clear.clicked.connect(self.state.clear)
        self.list.currentItemChanged.connect(self._selected)
        self.list.itemDoubleClicked.connect(lambda it: self.state.set_current(it.data(Qt.UserRole)))
        state.images_changed.connect(self.refresh)
        self._items: dict[str, QListWidgetItem] = {}
        self.refresh()

    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "اختر الصور", "", FILE_FILTER)
        if files:
            self.state.add_paths(files)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "اختر مجلد الصور")
        if d:
            n = self.state.add_paths([d])
            if n == 0:
                QMessageBox.information(self, "استيراد", "لم يتم العثور على صور مدعومة في هذا المجلد.")

    def remove_selected(self):
        paths = [it.data(Qt.UserRole) for it in self.list.selectedItems()]
        if paths:
            self.state.remove_paths(paths)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        n = self.state.add_paths(paths)
        self.state.status.emit(f"تمت إضافة {n} صورة")

    def refresh(self):
        current = set(self.state.images)
        for p in list(self._items):
            if p not in current:
                row = self.list.row(self._items.pop(p))
                self.list.takeItem(row)
        for p in self.state.images:
            if p not in self._items:
                it = QListWidgetItem(Path(p).name)
                it.setData(Qt.UserRole, p)
                it.setToolTip(p)
                self.list.addItem(it)
                self._items[p] = it
                t = Task(thumbnail_qimage, p, 220)
                t.sig.done.connect(self._thumb_ready)
                self.state.pool.start(t)
        self.count.setText(f"{len(self.state.images)} صورة")

    def _thumb_ready(self, res):
        path, qimg = res
        it = self._items.get(path)
        if it is not None:
            it.setIcon(QIcon(QPixmap.fromImage(qimg)))

    def _selected(self, it, _prev=None):
        if it is None:
            return
        p = it.data(Qt.UserRole)
        self.state.set_current(p)
        icon = it.icon()
        if not icon.isNull():
            pm = icon.pixmap(QSize(220, 220))
            self.preview.setPixmap(pm.scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        st = Path(p).stat()
        self.info.setText(f"{Path(p).name}\n{Path(p).suffix.upper()[1:]} · {st.st_size / 1e6:.1f} MB\n{Path(p).parent}")


# ---------------------------------------------------------------------------------------------
# Shared adjustment panel (single edit + beauty)
# ---------------------------------------------------------------------------------------------
class AdjustPanel(QScrollArea):
    def __init__(self, state: AppState, fields: list[str] | None = None, show_presets=True):
        super().__init__()
        self.state = state
        self.setWidgetResizable(True)
        self.setMinimumWidth(330)
        inner = QWidget()
        self.setWidget(inner)
        lay = QVBoxLayout(inner)
        self.rows: dict[str, SliderRow] = {}

        if show_presets:
            lay.addWidget(section_title("الإعدادات المسبقة"))
            self.preset = QComboBox()
            for name in PRESETS:
                self.preset.addItem(PRESET_AR[name] + f"  ({name})", name)
            lay.addWidget(self.preset)
            self.preset.activated.connect(self._preset)
            self.auto = QCheckBox("تحسين تلقائي ذكي لكل صورة (موصى به)")
            lay.addWidget(self.auto)
            self.auto.toggled.connect(lambda v: self._set("auto_enhance", v))
            lay.addWidget(section_title("حماية الوجوه"))
            self.face_mode = QComboBox()
            for k, t in FACE_MODES:
                self.face_mode.addItem(t, k)
            self.face_mode.activated.connect(lambda i: self._set("face_mode", self.face_mode.itemData(i)))
            lay.addWidget(self.face_mode)

        groups = [("الإضاءة", ["exposure", "brightness", "contrast", "highlights", "shadows"]),
                  ("الألوان", ["temperature", "tint", "saturation", "vibrance"]),
                  ("جودة الصورة", ["sharpness", "noise_reduction", "clarity"]),
                  ("التجميل", ["beauty_strength", "skin_smoothing"]),
                  ("التكبير", ["upscale_strength"])]
        meta = {f[0]: f for f in SLIDER_FIELDS}
        for title, names in groups:
            names = [n for n in names if fields is None or n in fields]
            if not names:
                continue
            lay.addWidget(section_title(title))
            for n in names:
                _, ar, en, lo, hi = meta[n]
                r = SliderRow(n, ar, en, lo, hi, getattr(state.params, n))
                r.valueChanged.connect(self._slider)
                self.rows[n] = r
                lay.addWidget(r)
        if fields is None or "beauty_strength" in (fields or []):
            self.beauty_on = QCheckBox("تفعيل تجميل البشرة (على الوجوه المكتشفة فقط)")
            self.beauty_on.toggled.connect(lambda v: self._set("beauty_enabled", v))
            lay.addWidget(self.beauty_on)
        else:
            self.beauty_on = None
        self.reset = button("إعادة الضبط إلى التلقائي")
        self.reset.clicked.connect(self._reset)
        lay.addWidget(self.reset)
        lay.addStretch(1)
        state.params_changed.connect(self.sync)
        self.sync()

    def sync(self):
        p = self.state.params
        for n, r in self.rows.items():
            r.set_value(getattr(p, n))
        if hasattr(self, "auto"):
            self.auto.blockSignals(True); self.auto.setChecked(p.auto_enhance); self.auto.blockSignals(False)
            i = self.face_mode.findData(p.face_mode)
            self.face_mode.setCurrentIndex(max(0, i))
            j = self.preset.findData(self.state.preset_name)
            self.preset.setCurrentIndex(max(0, j))
        if self.beauty_on is not None:
            self.beauty_on.blockSignals(True); self.beauty_on.setChecked(p.beauty_enabled); self.beauty_on.blockSignals(False)

    def _set(self, name, value):
        self.state.set_params(self.state.params.copy(**{name: value}))

    def _slider(self, name, value):
        self._set(name, value)

    def _preset(self, i):
        name = self.preset.itemData(i)
        self.state.preset_name = name
        self.state.set_params(apply_preset(self.state.params, name))

    def _reset(self):
        p = self.state.params
        keep = dict(auto_enhance=p.auto_enhance, face_mode=p.face_mode, grade=p.grade,
                    upscale_factor=p.upscale_factor, upscale_mode=p.upscale_mode)
        self.state.set_params(apply_preset(EditParams(**keep), self.state.preset_name))


class PreviewController:
    """Debounced background preview rendering for a CompareView."""

    def __init__(self, state: AppState, view: CompareView, on_result=None):
        self.state, self.view, self.on_result = state, view, on_result
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.setInterval(220)
        self.timer.timeout.connect(self._run)
        self.job = 0
        self.running = False
        self.pending = False
        self.active = False
        self.last = None

    def request(self):
        if self.active:
            self.timer.start()

    def _run(self):
        path = self.state.current
        if not path:
            self.view.set_images(None, None)
            return
        if self.running:
            self.pending = True
            return
        self.running = True
        self.job += 1
        job = self.job
        self.view.set_busy(True)
        t = Task(render_preview, self.state, path, self.state.params)
        t.sig.done.connect(lambda r, job=job: self._done(r, job))
        t.sig.failed.connect(self._failed)
        self.state.pool.start(t)

    def _done(self, r, job):
        self.running = False
        self.view.set_busy(False)
        if r["path"] == self.state.current:
            self.last = r
            self.view.set_images(to_qimage(r["before"]), to_qimage(r["after"]))
            self.view.set_faces(r["faces"])
            if self.on_result:
                self.on_result(r)
        if self.pending or r["path"] != self.state.current:
            self.pending = False
            self.timer.start()

    def _failed(self, msg):
        self.running = False
        self.view.set_busy(False)
        self.view.set_images(None, None)
        self.view.message = "تعذّر فتح الصورة:\n" + msg.splitlines()[0]
        self.view.update()
        self.state.status.emit("خطأ: " + msg.splitlines()[0])


def view_toolbar(view: CompareView) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    group = QButtonGroup(w)
    for mode, text in (("slider", "شريط المقارنة"), ("side", "جنباً إلى جنب"), ("before", "الأصل"), ("after", "المحسّنة")):
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(mode == view.mode)
        b.clicked.connect(lambda _=False, m=mode: view.set_mode(m))
        group.addButton(b)
        lay.addWidget(b)
    lay.addStretch(1)
    zl = QLabel("ملاءمة")
    zl.setObjectName("muted")
    view.zoom_changed.connect(lambda z: zl.setText("ملاءمة" if z <= 0 else f"{z * 100:.0f}%"))
    for text, fn in (("−", view.zoom_out), ("+", view.zoom_in), ("ملاءمة", view.zoom_fit),
                     ("100%", lambda: view.set_zoom(1.0))):
        b = QPushButton(text)
        b.setFixedWidth(64 if len(text) > 1 else 36)
        b.clicked.connect(fn)
        lay.addWidget(b)
    lay.addWidget(zl)
    return w


# ---------------------------------------------------------------------------------------------
# 3. Single photo editing
# ---------------------------------------------------------------------------------------------
class EditPage(Page):
    def __init__(self, state):
        super().__init__(state)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(page_header("تعديل صورة واحدة", "القيمة 0 في كل شريط = القيمة التلقائية المحسوبة لهذه الصورة."), 1)
        self.picker = QComboBox()
        self.picker.setMinimumWidth(260)
        top.addWidget(self.picker)
        self.b_prev = button("السابقة")
        self.b_next = button("التالية")
        top.addWidget(self.b_prev)
        top.addWidget(self.b_next)
        lay.addLayout(top)
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.view = CompareView()
        ll.addWidget(view_toolbar(self.view))
        ll.addWidget(self.view, 1)
        self.analysis = QLabel("")
        self.analysis.setObjectName("muted")
        self.analysis.setWordWrap(True)
        ll.addWidget(self.analysis)
        exp = QHBoxLayout()
        self.show_faces = QCheckBox("إظهار الوجوه المكتشفة")
        self.show_faces.toggled.connect(lambda v: (setattr(self.view, "show_faces", v), self.view.update()))
        self.b_export = button("حفظ هذه الصورة في مجلد Enhanced", True)
        self.b_export.clicked.connect(self.export)
        exp.addWidget(self.show_faces)
        exp.addStretch(1)
        exp.addWidget(self.b_export)
        ll.addLayout(exp)
        split.addWidget(left)
        self.panel = AdjustPanel(state, fields=[f[0] for f in SLIDER_FIELDS if f[0] != "upscale_strength"])
        split.addWidget(self.panel)
        split.setSizes([900, 340])
        lay.addWidget(split, 1)
        self.ctrl = PreviewController(state, self.view, self._result)
        state.params_changed.connect(self.ctrl.request)
        state.current_changed.connect(self._current)
        state.images_changed.connect(self._fill_picker)
        state.faces_changed.connect(lambda _p: self.ctrl.request())
        self.picker.activated.connect(lambda i: state.set_current(self.picker.itemData(i)))
        self.b_prev.clicked.connect(lambda: self._step(-1))
        self.b_next.clicked.connect(lambda: self._step(1))
        self._fill_picker()

    def _fill_picker(self):
        self.picker.blockSignals(True)
        self.picker.clear()
        for p in self.state.images:
            self.picker.addItem(Path(p).name, p)
        i = self.picker.findData(self.state.current)
        self.picker.setCurrentIndex(max(0, i))
        self.picker.blockSignals(False)

    def _step(self, d):
        if not self.state.images:
            return
        i = self.state.images.index(self.state.current) if self.state.current in self.state.images else 0
        self.state.set_current(self.state.images[(i + d) % len(self.state.images)])

    def _current(self, p):
        i = self.picker.findData(p)
        if i >= 0:
            self.picker.setCurrentIndex(i)
        self.ctrl.request()

    def _result(self, r):
        a = r["analysis"]
        notes = " | ".join(dict.fromkeys(r["notes"]))
        w, h = r["full_size"]
        self.analysis.setText(f"{a.summary_ar()}  |  {w}×{h}" + (f"\nملاحظات: {notes}" if notes else ""))

    def on_show(self):
        self.ctrl.active = True
        self.ctrl.request()

    def export(self):
        p = self.state.current
        if not p:
            return
        self.b_export.setEnabled(False)
        self.state.status.emit("جارٍ حفظ الصورة بالدقة الكاملة…")
        t0 = time.time()
        t = Task(export_single, self.state, p, self.state.params, self.state.export)

        def done(out):
            self.b_export.setEnabled(True)
            history.add_entry("single", 1, 1, 0, time.time() - t0, self.state.preset_name, str(Path(out).parent))
            self.state.status.emit(f"تم الحفظ: {out}")
            QMessageBox.information(self, "تم الحفظ", f"تم حفظ الصورة المحسّنة:\n{out}\n\nالملف الأصلي لم يتغير.")

        def failed(msg):
            self.b_export.setEnabled(True)
            history.add_entry("single", 1, 0, 1, time.time() - t0, self.state.preset_name, "", [msg.splitlines()[0]])
            QMessageBox.warning(self, "خطأ", msg)
        t.sig.done.connect(done)
        t.sig.failed.connect(failed)
        self.state.pool.start(t)


# ---------------------------------------------------------------------------------------------
# 4. Batch processing
# ---------------------------------------------------------------------------------------------
class BatchPage(Page):
    def __init__(self, state):
        super().__init__(state)
        self.thread: BatchThread | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("المعالجة الجماعية",
                                  "يتم تحليل كل صورة على حدة وتطبيق تصحيحات خاصة بها حسب إضاءتها وظروفها "
                                  "(عرس، جماعي، خارجي، داخلي، ليلي، فلاش، بورتريه)."))
        opts = QGroupBox("الإعدادات")
        f = QFormLayout(opts)
        self.summary = QLabel("")
        self.preset = QComboBox()
        for name in PRESETS:
            self.preset.addItem(PRESET_AR[name], name)
        self.consistency = QCheckBox("توحيد ألوان الجلسة (نفس الطابع اللوني لكل الصور مع تصحيح كل صورة منفردة)")
        self.consistency.setChecked(True)
        self.use_current = QCheckBox("استخدام تعديلاتي اليدوية الحالية من صفحة التعديل")
        self.use_current.setChecked(True)
        self.out_label = QLabel("")
        self.out_label.setObjectName("muted")
        f.addRow("الصور:", self.summary)
        f.addRow("الإعداد المسبق:", self.preset)
        f.addRow("", self.use_current)
        f.addRow("", self.consistency)
        f.addRow("الحفظ:", self.out_label)
        lay.addWidget(opts)

        ctl = QHBoxLayout()
        self.b_start = button("▶  بدء المعالجة", True)
        self.b_pause = button("⏸  إيقاف مؤقت")
        self.b_cancel = button("■  إلغاء")
        self.b_open = button("فتح مجلد النتائج")
        for b in (self.b_start, self.b_pause, self.b_cancel, self.b_open):
            ctl.addWidget(b)
        ctl.addStretch(1)
        lay.addLayout(ctl)
        self.overall = QProgressBar()
        self.overall.setFormat("%v / %m")
        self.current = QProgressBar()
        self.current.setRange(0, 100)
        self.cur_label = QLabel("")
        self.cur_label.setObjectName("muted")
        lay.addWidget(QLabel("التقدم الكلي"))
        lay.addWidget(self.overall)
        lay.addWidget(self.cur_label)
        lay.addWidget(self.current)
        stats = QHBoxLayout()
        self.c_done = Card("تمت", "0")
        self.c_fail = Card("أخطاء", "0")
        self.c_faces = Card("وجوه محمية", "0")
        self.c_time = Card("متوسط الوقت/صورة", "—")
        self.c_eta = Card("الوقت المتبقي", "—")
        for c in (self.c_done, self.c_fail, self.c_faces, self.c_time, self.c_eta):
            stats.addWidget(c)
        lay.addLayout(stats)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["الملف", "الحالة", "التفاصيل"])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self.table, 1)
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.b_start.clicked.connect(self.start)
        self.b_pause.clicked.connect(self.toggle_pause)
        self.b_cancel.clicked.connect(self.cancel)
        self.b_open.clicked.connect(self.open_output)
        self._t0 = 0.0
        self._faces_total = 0

    def on_show(self):
        n = len(self.state.images)
        self.summary.setText(f"{n} صورة جاهزة" if n else "لا توجد صور — استورد صوراً أولاً")
        i = self.preset.findData(self.state.preset_name)
        self.preset.setCurrentIndex(max(0, i))
        e = self.state.export
        dest = e.output_root or "بجانب كل صورة أصلية"
        self.out_label.setText(f"{dest} / {ENHANCED_DIR_NAME}  —  {e.fmt.upper()}"
                               f"{' جودة ' + str(e.jpeg_quality) if e.fmt == 'jpeg' else ''}  —  دقة x{e.resolution}")

    def start(self):
        if not self.state.images:
            QMessageBox.information(self, "المعالجة", "استورد صوراً أولاً.")
            return
        name = self.preset.currentData()
        params = self.state.params if self.use_current.isChecked() else apply_preset(EditParams(), name)
        if not self.use_current.isChecked():
            params = params.copy(face_mode=self.state.params.face_mode)
        self.state.preset_name = name
        self.table.setRowCount(0)
        self.overall.setRange(0, len(self.state.images))
        self.overall.setValue(0)
        self._t0 = time.time()
        self._faces_total = 0
        self.thread = BatchThread(list(self.state.images), params, self.state.export,
                                  dict(self.state.overrides), self.consistency.isChecked())
        self.thread.progress.connect(self._progress)
        self.thread.file_done.connect(self._file_done)
        self.thread.finished_stats.connect(self._finished)
        self.thread.start()
        self.b_start.setEnabled(False)
        self.b_pause.setEnabled(True)
        self.b_cancel.setEnabled(True)
        self.b_pause.setText("⏸  إيقاف مؤقت")

    def toggle_pause(self):
        if not self.thread:
            return
        p = self.thread.proc
        if p.paused:
            p.resume()
            self.b_pause.setText("⏸  إيقاف مؤقت")
            self.state.status.emit("تم استئناف المعالجة")
        else:
            p.pause()
            self.b_pause.setText("▶  استئناف")
            self.state.status.emit("المعالجة متوقفة مؤقتاً (بعد انتهاء الصورة الحالية)")

    def cancel(self):
        if self.thread:
            self.thread.proc.cancel()
            self.state.status.emit("جارٍ الإلغاء بعد انتهاء الصورة الحالية…")

    def _progress(self, i, n, frac, name):
        self.overall.setValue(min(i, n))
        self.current.setValue(int(frac * 100))
        self.cur_label.setText(f"الصورة {min(i + 1, n)} من {n}: {name}")
        st = self.thread.proc.stats if self.thread else None
        if st and (st.done + st.failed) > 0:
            avg = (time.time() - self._t0) / (st.done + st.failed)
            self.c_time.value.setText(f"{avg:.1f} ث")
            remaining = max(0, n - st.done - st.failed) * avg
            self.c_eta.value.setText(time.strftime("%H:%M:%S", time.gmtime(remaining)))

    def _file_done(self, src, out, err, notes):
        st = self.thread.proc.stats
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(Path(src).name))
        ok = not err
        item = QTableWidgetItem("✓ تم" if ok else "✗ خطأ")
        item.setForeground(Qt.green if ok else Qt.red)
        self.table.setItem(r, 1, item)
        detail = out if ok else err
        if notes:
            detail += "  —  " + " | ".join(dict.fromkeys(notes))
        self.table.setItem(r, 2, QTableWidgetItem(detail))
        self.table.scrollToBottom()
        self.c_done.value.setText(str(st.done))
        self.c_fail.value.setText(str(st.failed))
        self.c_faces.value.setText(str(st.faces_found))
        self.overall.setValue(st.done + st.failed)

    def _finished(self, st):
        self.b_start.setEnabled(True)
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.current.setValue(100)
        out = str(Path(st.outputs[0]).parent) if st.outputs else ""
        history.add_entry("batch", st.total, st.done, st.failed, st.elapsed, self.state.preset_name, out,
                          [f"{Path(s).name}: {e.splitlines()[0]}" for s, e in st.errors])
        msg = (f"اكتملت المعالجة.\n\nتمت: {st.done}\nأخطاء: {st.failed}\nلم تُعالج (إلغاء): {st.skipped}\n"
               f"الوقت الكلي: {st.elapsed:.0f} ثانية")
        self.cur_label.setText(msg.replace("\n\n", " — ").replace("\n", " | "))
        self.state.status.emit("اكتملت المعالجة الجماعية")
        self.thread = None
        QMessageBox.information(self, "المعالجة الجماعية", msg)

    def open_output(self):
        e = self.state.export
        if e.output_root:
            d = Path(e.output_root) / ENHANCED_DIR_NAME
        elif self.state.images:
            d = Path(self.state.images[0]).parent / ENHANCED_DIR_NAME
        else:
            return
        if d.exists():
            open_folder(str(d))
        else:
            QMessageBox.information(self, "النتائج", f"المجلد غير موجود بعد:\n{d}")


# ---------------------------------------------------------------------------------------------
# 5. Beauty retouch + face inspector
# ---------------------------------------------------------------------------------------------
class BeautyPage(Page):
    def __init__(self, state):
        super().__init__(state)
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("التجميل الاحترافي وحماية الوجوه",
                                  "تنعيم طبيعي للبشرة مع الحفاظ على المسام والملامح. لا تغيير لشكل الوجه أو العينين أو الأنف "
                                  "أو الشفاه أو التعابير. راجع مربعات الوجوه وصحّحها يدوياً عند الحاجة."))
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.view = CompareView()
        self.view.show_faces = True
        ll.addWidget(view_toolbar(self.view))
        ll.addWidget(self.view, 1)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.addWidget(section_title("الوجوه المكتشفة"))
        self.face_info = QLabel("")
        self.face_info.setWordWrap(True)
        rl.addWidget(self.face_info)
        self.b_draw = button("✏  رسم وجه يدوياً")
        self.b_draw.setCheckable(True)
        self.b_draw.toggled.connect(self._draw_mode)
        self.b_clear = button("مسح التعديلات اليدوية لهذه الصورة")
        self.b_redetect = button("إعادة كشف الوجوه")
        rl.addWidget(self.b_draw)
        rl.addWidget(self.b_clear)
        rl.addWidget(self.b_redetect)
        hint = QLabel("• أخضر = وجه مكتشف تلقائياً، أزرق = وجه مُضاف يدوياً.\n"
                      "• في وضع الرسم: اسحب بالماوس لرسم مربع حول وجه لم يُكتشف.\n"
                      "• انقر بالزر الأيمن على مربع لحذفه (اكتشاف خاطئ).\n"
                      "• الوجوه المحمية لا يُطبَّق عليها توضيح ولا حدة ولا تكبير ذكي.")
        hint.setObjectName("infoBox")
        hint.setWordWrap(True)
        rl.addWidget(hint)
        rl.addWidget(section_title("وضع الحماية"))
        self.mode = QComboBox()
        for k, t in FACE_MODES:
            self.mode.addItem(t, k)
        self.mode.activated.connect(lambda i: state.set_params(state.params.copy(face_mode=self.mode.itemData(i))))
        rl.addWidget(self.mode)
        self.panel = AdjustPanel(state, fields=["beauty_strength", "skin_smoothing"], show_presets=False)
        self.panel.setMinimumHeight(260)
        rl.addWidget(self.panel, 1)
        split.addWidget(right)
        split.setSizes([900, 340])
        lay.addWidget(split, 1)

        self.ctrl = PreviewController(state, self.view, self._result)
        state.params_changed.connect(self.ctrl.request)
        state.params_changed.connect(self._sync_mode)
        state.current_changed.connect(lambda _p: self.ctrl.request())
        state.faces_changed.connect(lambda _p: self.ctrl.request())
        self.view.face_drawn.connect(self._add_face)
        self.view.face_remove.connect(self._remove_face)
        self.b_clear.clicked.connect(self._clear)
        self.b_redetect.clicked.connect(self._redetect)
        self._sync_mode()

    def _sync_mode(self):
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.state.params.face_mode)))

    def on_show(self):
        self.ctrl.active = True
        self.ctrl.request()

    def _draw_mode(self, on):
        self.view.face_edit = on
        if on and self.view.mode == "side":
            self.view.set_mode("slider")
        self.b_draw.setText("✔  إنهاء الرسم" if on else "✏  رسم وجه يدوياً")

    def _result(self, r):
        faces = r["faces"]
        n_auto = sum(1 for f in faces if f.source == "auto")
        n_man = len(faces) - n_auto
        txt = f"عدد الوجوه: {len(faces)}  (تلقائي {n_auto}، يدوي {n_man})"
        if not faces:
            txt += "\n⚠ لم يُكتشف أي وجه — تم إيقاف التجميل لهذه الصورة. يمكنك رسم الوجوه يدوياً."
        if self.state.params.face_mode == FACE_STRICT:
            txt += "\nالوضع الصارم: بكسلات الوجوه تبقى مطابقة للأصل تماماً (التجميل معطّل)."
        self.face_info.setText(txt)

    def _ov(self) -> FaceOverride | None:
        p = self.state.current
        if not p:
            return None
        return self.state.overrides.setdefault(p, FaceOverride())

    def _add_face(self, fb):
        ov = self._ov()
        if ov is not None:
            ov.added.append(fb)
            self.state.faces_changed.emit(self.state.current)

    def _remove_face(self, idx):
        ov = self._ov()
        if ov is None or self.ctrl.last is None:
            return
        faces = self.ctrl.last["faces"]
        if idx >= len(faces):
            return
        f = faces[idx]
        if f.source == "manual":
            ov.added = [a for a in ov.added if a is not f]
        else:
            ov.removed_auto.append(f)
        self.state.faces_changed.emit(self.state.current)

    def _clear(self):
        p = self.state.current
        if p and p in self.state.overrides:
            del self.state.overrides[p]
            self.state.faces_changed.emit(p)

    def _redetect(self):
        p = self.state.current
        if p:
            self.state.cache.redetect(p)
            self.state.faces_changed.emit(p)


# ---------------------------------------------------------------------------------------------
# 6. Upscaling
# ---------------------------------------------------------------------------------------------
class UpscalePage(Page):
    def __init__(self, state):
        super().__init__(state)
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("تكبير الصور (2X / 4X)",
                                  "تنبيه مهم: التكبير لا يستطيع استعادة تفاصيل لم تلتقطها الكاميرا أصلاً. "
                                  "هو يُنتج صورة أكبر بحواف أنظف وبدون تكتلات، مناسبة للطباعة الكبيرة."))
        box = QGroupBox("الإعدادات")
        g = QGridLayout(box)
        self.f1, self.f2, self.f4 = QRadioButton("الدقة الأصلية"), QRadioButton("2X"), QRadioButton("4X")
        self.m_cons = QRadioButton("تحفظي — يحافظ على بكسلات الوجه الأصلية ولا يخترع تفاصيل")
        self.m_ai = QRadioButton("ذكاء اصطناعي — شبكة FSRCNN للمناطق غير الوجهية فقط، الوجوه محمية")
        fg, mg = QButtonGroup(self), QButtonGroup(self)
        for b in (self.f1, self.f2, self.f4):
            fg.addButton(b)
        mg.addButton(self.m_cons)
        mg.addButton(self.m_ai)
        g.addWidget(QLabel("نسبة التكبير:"), 0, 0)
        g.addWidget(self.f1, 0, 1); g.addWidget(self.f2, 0, 2); g.addWidget(self.f4, 0, 3)
        g.addWidget(QLabel("الوضع:"), 1, 0)
        g.addWidget(self.m_cons, 1, 1, 1, 3)
        g.addWidget(self.m_ai, 2, 1, 1, 3)
        self.strength = SliderRow("upscale_strength", "قوة التكبير", "Upscaling Strength", 0, 100,
                                  state.params.upscale_strength)
        g.addWidget(self.strength, 3, 0, 1, 4)
        self.estimate = QLabel("")
        self.estimate.setObjectName("muted")
        g.addWidget(self.estimate, 4, 0, 1, 4)
        if not sr_model_available(2):
            self.m_ai.setEnabled(False)
            self.m_ai.setText(self.m_ai.text() + " (النموذج غير موجود في مجلد models)")
        lay.addWidget(box)
        row = QHBoxLayout()
        self.b_preview = button("معاينة جزء مكبّر من الصورة الحالية", True)
        row.addWidget(self.b_preview)
        self.crop_info = QLabel("")
        self.crop_info.setObjectName("muted")
        row.addWidget(self.crop_info, 1)
        lay.addLayout(row)
        self.view = CompareView()
        self.view.labels = ("تكبير عادي (Bicubic)", "تكبير البرنامج")
        self.view.message = "اضغط «معاينة» لمقارنة جزء من الصورة"
        lay.addWidget(view_toolbar(self.view))
        lay.addWidget(self.view, 1)

        for b, v in ((self.f1, 1), (self.f2, 2), (self.f4, 4)):
            b.toggled.connect(lambda on, v=v: on and self._factor(v))
        self.m_cons.toggled.connect(lambda on: on and self._mode("conservative"))
        self.m_ai.toggled.connect(lambda on: on and self._mode("ai"))
        self.strength.valueChanged.connect(lambda n, v: state.set_params(state.params.copy(upscale_strength=v)))
        self.b_preview.clicked.connect(self.preview)
        state.export_changed.connect(self.on_show)

    def on_show(self):
        e, p = self.state.export, self.state.params
        {1: self.f1, 2: self.f2, 4: self.f4}.get(e.resolution, self.f1).setChecked(True)
        (self.m_ai if p.upscale_mode == "ai" and self.m_ai.isEnabled() else self.m_cons).setChecked(True)
        self.strength.set_value(p.upscale_strength)
        self._estimate()

    def _estimate(self):
        e = self.state.export
        if self.state.current:
            try:
                w, h = self.state.cache.get(self.state.current).full_size
                mp = w * h * e.resolution ** 2 / 1e6
                warn = " ⚠ أكبر من الحد المسموح — سيتم تقليل التكبير تلقائياً" if mp > e.max_output_megapixels else ""
                self.estimate.setText(f"الصورة الحالية {w}×{h} ← {w * e.resolution}×{h * e.resolution} "
                                      f"({mp:.0f} ميغابكسل){warn}")
            except Exception:
                pass

    def _factor(self, v):
        self.state.export.resolution = v
        self.state.params = self.state.params.copy(upscale_factor=v)
        self.state.save_settings()
        self._estimate()

    def _mode(self, m):
        self.state.set_params(self.state.params.copy(upscale_mode=m))

    def preview(self):
        p = self.state.current
        if not p:
            return
        factor = self.state.export.resolution if self.state.export.resolution > 1 else 2
        params = self.state.params
        self.view.set_busy(True)

        def work():
            r = render_preview(self.state, p, params)
            from ..core.image_io import load_image
            from ..core.pipeline import enhance
            from ..core.faces import apply_override
            from .state import preview_analysis
            # take a region of the FULL-resolution enhanced image around the first face (or centre)
            entry = self.state.cache.get(p)
            full = load_image(p).image
            faces = apply_override(entry.auto_faces, self.state.overrides.get(p))
            h, w = full.shape[:2]
            if faces:
                f = faces[0]
                cx, cy = int((f.x + f.w / 2) * w), int((f.y + f.h / 2) * h)
            else:
                cx, cy = w // 2, h // 2
            side = 320 if factor == 2 else 200
            x0, y0 = max(0, min(w - side, cx - side // 2)), max(0, min(h - side, cy - side // 2))
            crop = full[y0:y0 + side, x0:x0 + side]
            del full
            # faces relative to crop
            from ..core.config import FaceBox
            cf = []
            for f in faces:
                fx, fy, fw, fh = f.to_px(w, h)
                cf.append(FaceBox((fx - x0) / side, (fy - y0) / side, fw / side, fh / side, 1, f.source))
            a = r["analysis"]
            res = enhance(crop, a, params, cf)
            u8 = to_uint8(res.image)
            up, notes = upscale(u8, factor, params.upscale_mode, params.upscale_strength / 100, cf,
                                protect_faces=params.face_mode != FACE_OFF)
            plain = cv2.resize(u8, (u8.shape[1] * factor, u8.shape[0] * factor), interpolation=cv2.INTER_CUBIC)
            return plain, up, notes, factor

        t = Task(work)

        def done(res):
            plain, up, notes, f = res
            self.view.set_busy(False)
            self.view.set_images(to_qimage(plain), to_qimage(up), keep_view=False)
            self.crop_info.setText(f"جزء من الصورة بتكبير x{f} — " + " ".join(notes))

        def failed(msg):
            self.view.set_busy(False)
            QMessageBox.warning(self, "خطأ", msg)
        t.sig.done.connect(done)
        t.sig.failed.connect(failed)
        self.state.pool.start(t)


# ---------------------------------------------------------------------------------------------
# 7. Export settings
# ---------------------------------------------------------------------------------------------
class ExportPage(Page):
    def __init__(self, state):
        super().__init__(state)
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("إعدادات التصدير",
                                  "تُحفظ النتائج في مجلد Enhanced بنفس أسماء الملفات الأصلية. لا يتم الكتابة فوق الأصل أبداً."))
        box = QGroupBox("")
        f = QFormLayout(box)
        self.res = QComboBox()
        self.res.addItem("الدقة الأصلية", 1)
        self.res.addItem("2X", 2)
        self.res.addItem("4X", 4)
        self.fmt = QComboBox()
        self.fmt.addItem("JPEG", "jpeg")
        self.fmt.addItem("PNG (بدون فقدان)", "png")
        self.quality = SliderRow("q", "جودة JPEG", "Quality", 80, 100, state.export.jpeg_quality)
        self.exif = QCheckBox("الاحتفاظ ببيانات EXIF (الكاميرا، التاريخ، العدسة…) عند الإمكان")
        self.aspect = QCheckBox("الحفاظ على نسبة الأبعاد (دائماً مفعّل)")
        self.aspect.setChecked(True)
        self.aspect.setEnabled(False)
        root_row = QHBoxLayout()
        self.root = QLineEdit()
        self.root.setPlaceholderText("فارغ = مجلد Enhanced بجانب كل صورة أصلية")
        b = button("اختيار…")
        b.clicked.connect(self._choose)
        root_row.addWidget(self.root, 1)
        root_row.addWidget(b)
        self.maxmp = QSpinBox()
        self.maxmp.setRange(20, 400)
        self.maxmp.setSuffix(" ميغابكسل")
        self.overwrite = QCheckBox("استبدال نتائج محسّنة سابقة بنفس الاسم (الأصل لا يُمس أبداً)")
        f.addRow("الدقة:", self.res)
        f.addRow("الصيغة:", self.fmt)
        f.addRow("", self.quality)
        f.addRow("", self.exif)
        f.addRow("", self.aspect)
        f.addRow("مكان الحفظ:", root_row)
        f.addRow("أقصى حجم للناتج:", self.maxmp)
        f.addRow("", self.overwrite)
        lay.addWidget(box)
        note = QLabel("الحد الأقصى لحجم الناتج يحمي الجهاز (8 جيجابايت رام) من نفاد الذاكرة عند تكبير صور كبيرة 4X. "
                      "مثال: صورة 24 ميغابكسل × 4X = 384 ميغابكسل وهي كبيرة جداً، فيتم تقليلها تلقائياً إلى 2X.\n"
                      "ملاحظة: صيغة JPEG ضغط بفقدان، لذا لا تكون البكسلات مطابقة للأصل حرفياً حتى بجودة 100؛ "
                      "استخدم PNG إذا أردت تطابقاً تاماً لبكسلات الوجوه في الوضع الصارم.")
        note.setWordWrap(True)
        note.setObjectName("infoBox")
        lay.addWidget(note)
        lay.addStretch(1)
        for w in (self.res, self.fmt):
            w.activated.connect(self._save)
        self.quality.valueChanged.connect(lambda *_: self._save())
        self.exif.toggled.connect(self._save)
        self.overwrite.toggled.connect(self._save)
        self.maxmp.valueChanged.connect(self._save)
        self.root.editingFinished.connect(self._save)
        self._loading = False

    def on_show(self):
        self._loading = True
        e = self.state.export
        self.res.setCurrentIndex(max(0, self.res.findData(e.resolution)))
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(e.fmt)))
        self.quality.set_value(e.jpeg_quality)
        self.exif.setChecked(e.preserve_exif)
        self.root.setText(e.output_root)
        self.maxmp.setValue(e.max_output_megapixels)
        self.overwrite.setChecked(e.overwrite_previous)
        self._loading = False

    def _choose(self):
        d = QFileDialog.getExistingDirectory(self, "اختر مكان الحفظ")
        if d:
            self.root.setText(d)
            self._save()

    def _save(self, *_):
        if self._loading:
            return
        e = self.state.export
        e.resolution = self.res.currentData()
        e.fmt = self.fmt.currentData()
        e.jpeg_quality = self.quality.slider.value()
        e.preserve_exif = self.exif.isChecked()
        e.output_root = self.root.text().strip()
        e.max_output_megapixels = self.maxmp.value()
        e.overwrite_previous = self.overwrite.isChecked()
        self.quality.setEnabled(e.fmt == "jpeg")
        self.state.save_settings()
        self.state.export_changed.emit()


# ---------------------------------------------------------------------------------------------
# 8. History
# ---------------------------------------------------------------------------------------------
class HistoryPage(Page):
    def __init__(self, state):
        super().__init__(state)
        lay = QVBoxLayout(self)
        lay.addWidget(page_header("سجل المعالجة", "كل عمليات الحفظ والمعالجة الجماعية مع النتائج والأخطاء."))
        row = QHBoxLayout()
        b1 = button("تحديث")
        b2 = button("مسح السجل")
        b3 = button("فتح مجلد العملية المحددة")
        row.addWidget(b1); row.addWidget(b2); row.addWidget(b3); row.addStretch(1)
        lay.addLayout(row)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["الوقت", "النوع", "العدد", "تمت", "أخطاء", "المدة (ث)", "مجلد الحفظ"])
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        lay.addWidget(self.table, 1)
        self.errors = QPlainTextEdit()
        self.errors.setReadOnly(True)
        self.errors.setMaximumHeight(140)
        self.errors.setPlaceholderText("تفاصيل الأخطاء للعملية المحددة")
        lay.addWidget(self.errors)
        b1.clicked.connect(self.on_show)
        b2.clicked.connect(self._clear)
        b3.clicked.connect(self._open)
        self.table.currentCellChanged.connect(lambda r, *_: self._details(r))
        self.items: list[dict] = []

    def on_show(self):
        self.items = history.load_history()
        self.table.setRowCount(len(self.items))
        for r, e in enumerate(self.items):
            vals = [e.get("time", ""), "جماعية" if e.get("kind") == "batch" else "صورة واحدة",
                    e.get("count", 0), e.get("done", 0), e.get("failed", 0), e.get("seconds", 0), e.get("output", "")]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))

    def _details(self, r):
        if 0 <= r < len(self.items):
            self.errors.setPlainText("\n".join(self.items[r].get("errors", [])) or "لا توجد أخطاء")

    def _clear(self):
        if QMessageBox.question(self, "مسح السجل", "هل تريد مسح سجل المعالجة؟") == QMessageBox.Yes:
            history.clear_history()
            self.on_show()

    def _open(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.items) and self.items[r].get("output"):
            open_folder(self.items[r]["output"])


# ---------------------------------------------------------------------------------------------
# 9. Before / After comparison
# ---------------------------------------------------------------------------------------------
class ComparePage(Page):
    def __init__(self, state):
        super().__init__(state)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(page_header("مقارنة قبل / بعد",
                                  "اسحب الخط الفاصل للمقارنة • عجلة الماوس للتكبير • اسحب للتحريك • نقر مزدوج = 100%"), 1)
        self.picker = QComboBox()
        self.picker.setMinimumWidth(260)
        top.addWidget(self.picker)
        lay.addLayout(top)
        self.view = CompareView()
        lay.addWidget(view_toolbar(self.view))
        lay.addWidget(self.view, 1)
        self.ctrl = PreviewController(state, self.view)
        state.params_changed.connect(self.ctrl.request)
        state.current_changed.connect(self._current)
        state.faces_changed.connect(lambda _p: self.ctrl.request())
        state.images_changed.connect(self._fill)
        self.picker.activated.connect(lambda i: state.set_current(self.picker.itemData(i)))
        self._fill()

    def _fill(self):
        self.picker.clear()
        for p in self.state.images:
            self.picker.addItem(Path(p).name, p)
        self.picker.setCurrentIndex(max(0, self.picker.findData(self.state.current)))

    def _current(self, p):
        self.picker.setCurrentIndex(max(0, self.picker.findData(p)))
        self.ctrl.request()

    def on_show(self):
        self.ctrl.active = True
        self.ctrl.request()
