"""Reusable widgets: before/after comparison viewer (with zoom, pan and face boxes),
labelled sliders and small cards."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QSlider, QSpinBox, QVBoxLayout,
                               QWidget)

from ..core.config import FaceBox

ACCENT = QColor("#C9A35B")


class CompareView(QWidget):
    """Before/after viewer.

    modes: "slider" (drag the divider), "side" (side by side), "before", "after".
    Mouse: wheel = zoom at cursor, drag = pan, drag the divider = compare.
    In face-edit mode: drag to draw a face box, right-click a box to remove it."""
    face_drawn = Signal(object)        # FaceBox (normalised)
    face_remove = Signal(int)          # index into the faces list
    zoom_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.LeftToRight)
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.before: QImage | None = None
        self.after: QImage | None = None
        self.mode = "slider"
        self.split = 0.5
        self.zoom = 0.0          # 0 = fit
        self.center = QPointF(0.5, 0.5)   # normalised image point at the view centre
        self.faces: list[FaceBox] = []
        self.show_faces = False
        self.face_edit = False
        self.message = "لا توجد صورة - استورد صوراً للبدء"
        self.busy = False
        self._drag = None
        self._draw_start = None
        self._draw_cur = None
        self.labels = ("قبل", "بعد")

    # data ----------------------------------------------------------------------------------
    def set_images(self, before: QImage | None, after: QImage | None, keep_view: bool = True):
        same_size = (self.before is not None and before is not None and
                     self.before.size() == before.size())
        self.before, self.after = before, after
        if not (keep_view and same_size):
            self.zoom = 0.0
            self.center = QPointF(0.5, 0.5)
        self.update()

    def set_faces(self, faces: list[FaceBox]):
        self.faces = list(faces)
        self.update()

    def set_mode(self, mode: str):
        self.mode = mode
        self.update()

    def set_busy(self, busy: bool):
        self.busy = busy
        self.update()

    # geometry ------------------------------------------------------------------------------
    def _img_size(self):
        img = self.before or self.after
        return (img.width(), img.height()) if img else (1, 1)

    def fit_scale(self, panes: int = 1) -> float:
        iw, ih = self._img_size()
        w = self.width() / panes
        return min(w / iw, self.height() / ih) * 0.98

    def current_scale(self, panes: int = 1) -> float:
        return self.fit_scale(panes) if self.zoom <= 0 else self.zoom

    def image_rect(self, pane_rect: QRectF, panes: int = 1) -> QRectF:
        iw, ih = self._img_size()
        s = self.current_scale(panes)
        w, h = iw * s, ih * s
        if self.zoom <= 0:
            return QRectF(pane_rect.center().x() - w / 2, pane_rect.center().y() - h / 2, w, h)
        cx = pane_rect.center().x() - self.center.x() * w
        cy = pane_rect.center().y() - self.center.y() * h
        return QRectF(cx, cy, w, h)

    def set_zoom(self, z: float, anchor: QPointF | None = None):
        panes = 2 if self.mode == "side" else 1
        old = self.current_scale(panes)
        z = max(self.fit_scale(panes) * 0.5, min(16.0, z))
        if anchor is not None and self.before is not None:
            r = self.image_rect(QRectF(self.rect()), panes)
            nx = (anchor.x() - r.x()) / r.width()
            ny = (anchor.y() - r.y()) / r.height()
            # keep the point under the cursor fixed
            iw, ih = self._img_size()
            self.center = QPointF(nx - (anchor.x() - self.width() / 2) / (iw * z),
                                  ny - (anchor.y() - self.height() / 2) / (ih * z))
        elif self.zoom <= 0:
            self.center = QPointF(0.5, 0.5)
        self.zoom = z
        _ = old
        self.zoom_changed.emit(z)
        self.update()

    def zoom_fit(self):
        self.zoom = 0.0
        self.center = QPointF(0.5, 0.5)
        self.zoom_changed.emit(0.0)
        self.update()

    def zoom_in(self):
        self.set_zoom(self.current_scale(2 if self.mode == "side" else 1) * 1.25)

    def zoom_out(self):
        self.set_zoom(self.current_scale(2 if self.mode == "side" else 1) / 1.25)

    # painting ------------------------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#141416"))
        if self.before is None:
            p.setPen(QColor("#9a9aa3"))
            p.setFont(QFont(self.font().family(), 12))
            p.drawText(self.rect(), Qt.AlignCenter, self.message)
            return
        after = self.after or self.before
        full = QRectF(self.rect())
        if self.mode == "side":
            half = full.width() / 2
            left, right = QRectF(0, 0, half - 2, full.height()), QRectF(half + 2, 0, half - 2, full.height())
            for pane, img, label in ((left, self.before, self.labels[0]), (right, after, self.labels[1])):
                p.save()
                p.setClipRect(pane)
                r = self.image_rect(pane, 2)
                p.drawImage(r, img)
                self._draw_faces(p, r)
                p.restore()
                self._label(p, pane, label, left_side=True)
        else:
            r = self.image_rect(full, 1)
            if self.mode == "before":
                p.drawImage(r, self.before)
                self._label(p, full, self.labels[0], True)
            elif self.mode == "after" or self.after is None:
                p.drawImage(r, after)
                if self.after is not None:
                    self._label(p, full, self.labels[1], True)
            else:
                sx = full.width() * self.split
                p.save(); p.setClipRect(QRectF(0, 0, sx, full.height())); p.drawImage(r, self.before); p.restore()
                p.save(); p.setClipRect(QRectF(sx, 0, full.width() - sx, full.height())); p.drawImage(r, after); p.restore()
                p.setPen(QPen(QColor(255, 255, 255, 230), 2))
                p.drawLine(QPointF(sx, 0), QPointF(sx, full.height()))
                p.setBrush(QBrush(ACCENT))
                p.setPen(QPen(QColor("white"), 2))
                p.drawEllipse(QPointF(sx, full.height() / 2), 13, 13)
                p.setPen(QPen(QColor("#141416"), 2))
                cy = full.height() / 2
                p.drawLine(QPointF(sx - 6, cy), QPointF(sx - 2, cy - 4)); p.drawLine(QPointF(sx - 6, cy), QPointF(sx - 2, cy + 4))
                p.drawLine(QPointF(sx + 6, cy), QPointF(sx + 2, cy - 4)); p.drawLine(QPointF(sx + 6, cy), QPointF(sx + 2, cy + 4))
                self._label(p, full, self.labels[0], True)
                self._label(p, full, self.labels[1], False)
            self._draw_faces(p, r)
            if self._draw_start is not None and self._draw_cur is not None:
                p.setPen(QPen(QColor("#4fc3f7"), 2, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(self._draw_start, self._draw_cur).normalized())
        if self.busy:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(QRectF(self.width() / 2 - 70, 14, 140, 30), 8, 8)
            p.setPen(QColor("white"))
            p.drawText(QRectF(self.width() / 2 - 70, 14, 140, 30), Qt.AlignCenter, "جارٍ المعالجة…")

    def _label(self, p: QPainter, rect: QRectF, text: str, left_side: bool):
        fm = p.fontMetrics()
        w = fm.horizontalAdvance(text) + 18
        x = rect.x() + 10 if left_side else rect.right() - w - 10
        box = QRectF(x, rect.bottom() - 36, w, 26)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 160))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor("white"))
        p.drawText(box, Qt.AlignCenter, text)

    def _draw_faces(self, p: QPainter, r: QRectF):
        if not self.show_faces:
            return
        for i, f in enumerate(self.faces):
            fr = QRectF(r.x() + f.x * r.width(), r.y() + f.y * r.height(), f.w * r.width(), f.h * r.height())
            col = QColor("#66bb6a") if f.source == "auto" else QColor("#4fc3f7")
            p.setPen(QPen(col, 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(fr)
            tag = f"{i + 1}" + (" يدوي" if f.source == "manual" else "")
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(tag) + 10
            p.drawRect(QRectF(fr.x(), fr.y() - 18, tw, 18))
            p.setPen(QColor("black"))
            p.drawText(QRectF(fr.x(), fr.y() - 18, tw, 18), Qt.AlignCenter, tag)

    # interaction ---------------------------------------------------------------------------
    def _to_norm(self, pos: QPointF) -> QPointF:
        r = self.image_rect(QRectF(self.rect()), 1)
        return QPointF((pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height())

    def mousePressEvent(self, e):
        if self.before is None:
            return
        pos = e.position()
        if self.face_edit and self.mode != "side":
            if e.button() == Qt.RightButton:
                n = self._to_norm(pos)
                for i, f in enumerate(self.faces):
                    if f.x <= n.x() <= f.x + f.w and f.y <= n.y() <= f.y + f.h:
                        self.face_remove.emit(i)
                        return
                return
            if e.button() == Qt.LeftButton:
                self._draw_start = pos
                self._draw_cur = pos
                return
        if self.mode == "slider" and abs(pos.x() - self.width() * self.split) < 16:
            self._drag = ("split", pos)
        else:
            self._drag = ("pan", pos, QPointF(self.center))
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._draw_start is not None:
            self._draw_cur = pos
            self.update()
            return
        if self._drag is None:
            near = self.mode == "slider" and self.before is not None and abs(pos.x() - self.width() * self.split) < 16
            self.setCursor(Qt.SplitHCursor if near else (Qt.CrossCursor if self.face_edit else Qt.ArrowCursor))
            return
        if self._drag[0] == "split":
            self.split = min(1.0, max(0.0, pos.x() / max(1, self.width())))
            self.update()
        elif self._drag[0] == "pan" and self.zoom > 0:
            start, c0 = self._drag[1], self._drag[2]
            iw, ih = self._img_size()
            self.center = QPointF(c0.x() - (pos.x() - start.x()) / (iw * self.zoom),
                                  c0.y() - (pos.y() - start.y()) / (ih * self.zoom))
            self.update()

    def mouseReleaseEvent(self, e):
        if self._draw_start is not None:
            a, b = self._to_norm(self._draw_start), self._to_norm(e.position())
            self._draw_start = self._draw_cur = None
            x0, x1 = sorted((min(max(a.x(), 0), 1), min(max(b.x(), 0), 1)))
            y0, y1 = sorted((min(max(a.y(), 0), 1), min(max(b.y(), 0), 1)))
            if (x1 - x0) > 0.01 and (y1 - y0) > 0.01:
                self.face_drawn.emit(FaceBox(x0, y0, x1 - x0, y1 - y0, 1.0, "manual"))
            self.update()
            return
        self._drag = None
        self.setCursor(Qt.ArrowCursor)

    def wheelEvent(self, e):
        if self.before is None:
            return
        panes = 2 if self.mode == "side" else 1
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.set_zoom(self.current_scale(panes) * f, e.position() if panes == 1 else None)

    def mouseDoubleClickEvent(self, e):
        if self.zoom > 0:
            self.zoom_fit()
        else:
            self.set_zoom(1.0, e.position())


class SliderRow(QWidget):
    """Label + slider + numeric box. Emits valueChanged(name, value)."""
    valueChanged = Signal(str, int)

    def __init__(self, name: str, label_ar: str, label_en: str, lo: int, hi: int, value: int = 0):
        super().__init__()
        self.name = name
        self.default = 0 if lo < 0 else value
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(2)
        top = QHBoxLayout()
        lbl = QLabel(f"{label_ar}  <span style='color:#8d8d96;font-size:10px'>{label_en}</span>")
        lbl.setTextFormat(Qt.RichText)
        self.spin = QSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setFixedWidth(64)
        top.addWidget(lbl)
        top.addStretch(1)
        top.addWidget(self.spin)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setLayoutDirection(Qt.LeftToRight)
        lay.addLayout(top)
        lay.addWidget(self.slider)
        self.set_value(value)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.slider.setToolTip("انقر مرتين على الاسم أو اضغط Reset للعودة للقيمة التلقائية")

    def mouseDoubleClickEvent(self, _):
        self.slider.setValue(self.default)

    def set_value(self, v: int):
        self.slider.blockSignals(True)
        self.spin.blockSignals(True)
        self.slider.setValue(int(v))
        self.spin.setValue(int(v))
        self.slider.blockSignals(False)
        self.spin.blockSignals(False)

    def _from_slider(self, v):
        self.spin.blockSignals(True)
        self.spin.setValue(v)
        self.spin.blockSignals(False)
        self.valueChanged.emit(self.name, v)

    def _from_spin(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(v)
        self.slider.blockSignals(False)
        self.valueChanged.emit(self.name, v)


class Card(QFrame):
    def __init__(self, title: str, value: str = "", subtitle: str = ""):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        self.title = QLabel(title)
        self.title.setObjectName("cardTitle")
        self.value = QLabel(value)
        self.value.setObjectName("cardValue")
        self.sub = QLabel(subtitle)
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        lay.addWidget(self.title)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)


def section_title(text: str) -> QLabel:
    l = QLabel(text)
    l.setObjectName("section")
    return l


def page_header(title: str, subtitle: str) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 8)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    s = QLabel(subtitle)
    s.setObjectName("muted")
    s.setWordWrap(True)
    lay.addWidget(t)
    lay.addWidget(s)
    return w
