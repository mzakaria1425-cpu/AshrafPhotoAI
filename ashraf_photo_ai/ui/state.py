"""Application state shared by all pages + background workers (Qt threads)."""
from __future__ import annotations

import json
import threading
import traceback
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QObject, QRunnable, QSettings, QThread, QThreadPool, Signal
from PySide6.QtGui import QImage

from ..core.analysis import Analysis, analyze, auto_corrections, classify
from ..core.batch import BatchProcessor, output_path_for
from ..core.config import EditParams, ExportSettings, FaceBox, FaceOverride
from ..core.faces import apply_override, detect_faces
from ..core.image_io import is_supported, load_image, load_thumbnail, resize_max, save_image, to_uint8
from ..core.pipeline import enhance, full_process

PREVIEW_SIDE = 1600


def to_qimage(img: np.ndarray) -> QImage:
    """float or uint8 BGR -> QImage (deep copy)."""
    if img.dtype != np.uint8:
        img = to_uint8(img)
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()


@dataclass
class CacheEntry:
    preview: np.ndarray          # float BGR, long side <= PREVIEW_SIDE
    full_size: tuple[int, int]   # (w, h)
    auto_faces: list[FaceBox]
    full_noise: float
    full_block: float
    is_jpeg: bool
    is_raw: bool
    notes: list[str]


class ImageCache:
    """Keeps a few decoded previews so slider changes re-render instantly."""

    def __init__(self, size: int = 6):
        self.size = size
        self._d: OrderedDict[str, CacheEntry] = OrderedDict()
        self._lock = threading.Lock()
        self._loading: dict[str, threading.Lock] = {}

    def get(self, path: str) -> CacheEntry:
        with self._lock:
            if path in self._d:
                self._d.move_to_end(path)
                return self._d[path]
            lk = self._loading.setdefault(path, threading.Lock())
        with lk:
            with self._lock:
                if path in self._d:
                    return self._d[path]
            loaded = load_image(path)
            img = loaded.image
            faces = detect_faces(img)
            full_a = analyze(img, faces, is_jpeg=loaded.is_jpeg, is_raw=loaded.is_raw)
            h, w = img.shape[:2]
            entry = CacheEntry(preview=resize_max(img, PREVIEW_SIDE), full_size=(w, h), auto_faces=faces,
                               full_noise=full_a.noise_sigma, full_block=full_a.blockiness,
                               is_jpeg=loaded.is_jpeg, is_raw=loaded.is_raw, notes=loaded.notes)
            del loaded, img
            with self._lock:
                self._d[path] = entry
                while len(self._d) > self.size:
                    self._d.popitem(last=False)
            return entry

    def redetect(self, path: str):
        with self._lock:
            self._d.pop(path, None)


def preview_analysis(entry: CacheEntry, faces: list[FaceBox]) -> tuple[Analysis, float]:
    """Analysis of the preview that keeps the full-resolution noise measurement.
    Returns (analysis for processing the preview, scale)."""
    a = analyze(entry.preview, faces, is_jpeg=False, is_raw=entry.is_raw)
    a.noise_sigma = entry.full_noise
    a.blockiness = entry.full_block
    a.width, a.height = entry.full_size
    a.scenes = classify(a)
    a.auto = auto_corrections(a, entry.is_raw)
    scale = entry.preview.shape[1] / entry.full_size[0]
    a.noise_sigma = entry.full_noise * max(scale, 0.25)   # downscaling averages noise away
    return a, scale


class AppState(QObject):
    images_changed = Signal()
    current_changed = Signal(str)
    params_changed = Signal()
    export_changed = Signal()
    faces_changed = Signal(str)
    status = Signal(str)

    def __init__(self):
        super().__init__()
        self.settings = QSettings("AshrafPhotoAI", "AshrafPhotoAI")
        self.images: list[str] = []
        self.current: str | None = None
        self.params = EditParams()
        self.export = ExportSettings()
        self.preset_name = "Natural Professional"
        self.overrides: dict[str, FaceOverride] = {}
        self.cache = ImageCache()
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(2)
        self._load_settings()

    # persistence ---------------------------------------------------------------------------
    def _load_settings(self):
        try:
            p = self.settings.value("params", "")
            if p:
                self.params = EditParams.from_dict(json.loads(p))
            e = self.settings.value("export", "")
            if e:
                self.export = ExportSettings.from_dict(json.loads(e))
            self.preset_name = self.settings.value("preset", self.preset_name) or self.preset_name
        except Exception:
            pass

    def save_settings(self):
        self.settings.setValue("params", json.dumps(self.params.to_dict()))
        self.settings.setValue("export", json.dumps(self.export.to_dict()))
        self.settings.setValue("preset", self.preset_name)

    # images ----------------------------------------------------------------------------------
    def add_paths(self, paths: list[str]) -> int:
        added = 0
        known = set(self.images)
        for p in paths:
            pp = Path(p)
            if pp.is_dir():
                for f in sorted(pp.iterdir()):
                    if f.is_file() and is_supported(f) and str(f) not in known:
                        self.images.append(str(f)); known.add(str(f)); added += 1
            elif pp.is_file() and is_supported(pp) and str(pp) not in known:
                self.images.append(str(pp)); known.add(str(pp)); added += 1
        if added:
            self.images_changed.emit()
            if self.current is None and self.images:
                self.set_current(self.images[0])
        return added

    def remove_paths(self, paths: list[str]):
        rm = set(paths)
        self.images = [p for p in self.images if p not in rm]
        if self.current in rm:
            self.current = self.images[0] if self.images else None
            self.current_changed.emit(self.current or "")
        self.images_changed.emit()

    def clear(self):
        self.images = []
        self.current = None
        self.images_changed.emit()
        self.current_changed.emit("")

    def set_current(self, path: str | None):
        if path != self.current:
            self.current = path
            self.current_changed.emit(path or "")

    # params --------------------------------------------------------------------------------
    def set_params(self, params: EditParams):
        self.params = params
        self.params_changed.emit()

    def faces_for(self, path: str) -> list[FaceBox]:
        try:
            entry = self.cache.get(path)
        except Exception:
            return []
        return apply_override(entry.auto_faces, self.overrides.get(path))


# ---------------------------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------------------------
class _Sig(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(float)


_LIVE_TASKS: set = set()


class Task(QRunnable):
    """Run a function in the thread pool and deliver the result through Qt signals
    (queued to the GUI thread). Tasks are kept alive until their result is delivered."""

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.sig = _Sig()
        self.setAutoDelete(False)
        _LIVE_TASKS.add(self)
        self.sig.done.connect(self._release)
        self.sig.failed.connect(self._release)

    def _release(self, *_):
        _LIVE_TASKS.discard(self)

    def run(self):
        try:
            res = self.fn(*self.args, **self.kwargs)
            self.sig.done.emit(res)
        except Exception as e:
            self.sig.failed.emit(f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=4)}")


def render_preview(state: AppState, path: str, params: EditParams) -> dict:
    """Load (cached) + enhance a preview-size version of the photo."""
    entry = state.cache.get(path)
    faces = apply_override(entry.auto_faces, state.overrides.get(path))
    a, _ = preview_analysis(entry, faces)
    res = enhance(entry.preview, a, params, faces)
    return dict(path=path, before=entry.preview, after=res.image, faces=faces,
                auto_faces=entry.auto_faces, analysis=a, notes=entry.notes + res.notes,
                full_size=entry.full_size)


def export_single(state: AppState, path: str, params: EditParams, export: ExportSettings) -> str:
    loaded = load_image(path)
    faces = apply_override(detect_faces(loaded.image), state.overrides.get(path))
    res = full_process(loaded.image, params, faces, is_jpeg=loaded.is_jpeg, is_raw=loaded.is_raw,
                       export_factor=export.resolution, max_megapixels=export.max_output_megapixels)
    out = output_path_for(Path(path), export)
    save_image(res.image, out, export.fmt, export.jpeg_quality,
               exif=loaded.exif if export.preserve_exif else None, icc_profile=loaded.icc_profile)
    return str(out)


def thumbnail_qimage(path: str, side: int = 180) -> tuple[str, QImage]:
    return path, to_qimage(load_thumbnail(path, side))


class BatchThread(QThread):
    progress = Signal(int, int, float, str)
    file_done = Signal(str, str, str, list)
    finished_stats = Signal(object)

    def __init__(self, paths, params, export, overrides, consistency):
        super().__init__()
        self.proc = BatchProcessor(paths, params, export, overrides, consistency,
                                   on_progress=lambda i, n, f, name: self.progress.emit(i, n, f, name),
                                   on_file_done=lambda s, o, e, notes: self.file_done.emit(s, o or "", e or "", notes))

    def run(self):
        stats = self.proc.run()
        self.finished_stats.emit(stats)
