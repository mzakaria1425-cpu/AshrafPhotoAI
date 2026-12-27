"""Batch processing engine (UI-independent, so it can also be tested headless).

* one photo at a time, buffers released after each photo -> works on 8 GB RAM;
* every photo is analysed individually (its own exposure / WB / noise / sharpening);
* optional session colour consistency: a shared warmth target for the whole session;
* pause / resume / cancel; per-file errors are recorded and processing continues;
* outputs go to an "Enhanced" folder with the original file name - originals are never touched.
"""
from __future__ import annotations

import gc
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .analysis import analyze
from .config import ENHANCED_DIR_NAME, EditParams, ExportSettings, FaceOverride
from .faces import apply_override, detect_faces
from .image_io import load_image, load_thumbnail, save_image
from .pipeline import full_process


@dataclass
class BatchStats:
    total: int = 0
    done: int = 0
    failed: int = 0
    skipped: int = 0
    faces_found: int = 0
    started: float = 0.0
    elapsed: float = 0.0
    errors: list[tuple[str, str]] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)

    @property
    def avg_seconds(self) -> float:
        n = self.done + self.failed
        return self.elapsed / n if n else 0.0


def output_path_for(src: Path, export: ExportSettings, used: set[str] | None = None) -> Path:
    """<source folder>/Enhanced/<original name>.<jpg|png> (or <output_root>/Enhanced/...)."""
    root = Path(export.output_root) if export.output_root else src.parent
    out_dir = root / ENHANCED_DIR_NAME
    ext = ".png" if export.fmt == "png" else ".jpg"
    cand = out_dir / (src.stem + ext)
    # two sources with the same name (e.g. DSC_001.NEF and DSC_001.JPG) must not collide
    n = 2
    while (used is not None and str(cand).lower() in used) or \
            (cand.exists() and not export.overwrite_previous) or \
            cand.resolve() == src.resolve():
        cand = out_dir / f"{src.stem}_{n}{ext}"
        n += 1
    if used is not None:
        used.add(str(cand).lower())
    return cand


def session_warmth_target(paths: list[Path], params: EditParams, should_stop=lambda: False) -> float | None:
    """Shared warmth target for the session: the median of what each photo would keep.
    Each photo is still neutralised individually; only the *look* is shared."""
    vals = []
    for p in paths:
        if should_stop():
            return None
        try:
            t = load_thumbnail(p, 384)
            a = analyze(t, [], is_raw=False)
            vals.append(a.auto["keep_warmth"])
        except Exception:
            continue
    if not vals:
        return None
    return float(np.median(vals))


class BatchProcessor:
    def __init__(self, paths: list[str | Path], params: EditParams, export: ExportSettings,
                 overrides: dict[str, FaceOverride] | None = None, session_consistency: bool = True,
                 on_progress: Callable[[int, int, float, str], None] | None = None,
                 on_file_done: Callable[[str, str | None, str | None, list[str]], None] | None = None):
        self.paths = [Path(p) for p in paths]
        self.params = params
        self.export = export
        self.overrides = overrides or {}
        self.session_consistency = session_consistency
        self.on_progress = on_progress
        self.on_file_done = on_file_done
        self._pause = threading.Event()
        self._pause.set()
        self._cancel = threading.Event()
        self.stats = BatchStats(total=len(self.paths))

    # control -----------------------------------------------------------------------------
    def pause(self):
        self._pause.clear()

    def resume(self):
        self._pause.set()

    def cancel(self):
        self._cancel.set()
        self._pause.set()

    @property
    def paused(self) -> bool:
        return not self._pause.is_set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def _wait(self) -> bool:
        while not self._pause.wait(0.2):
            if self._cancel.is_set():
                return False
        return not self._cancel.is_set()

    # work --------------------------------------------------------------------------------
    def run(self) -> BatchStats:
        st = self.stats
        st.started = time.time()
        warmth = None
        if self.session_consistency and self.params.auto_enhance and len(self.paths) > 1:
            self._report(0, 0.0, "Analysing session colour...")
            warmth = session_warmth_target(self.paths, self.params, lambda: self._cancel.is_set())
        used: set[str] = set()
        for i, src in enumerate(self.paths):
            if not self._wait():
                break
            self._report(i, 0.0, src.name)
            out_path = None
            try:
                loaded = load_image(src)
                img = loaded.image
                faces = apply_override(detect_faces(img), self.overrides.get(str(src)))
                st.faces_found += len(faces)
                res = full_process(img, self.params, faces, is_jpeg=loaded.is_jpeg, is_raw=loaded.is_raw,
                                   export_factor=self.export.resolution, session_warmth=warmth,
                                   max_megapixels=self.export.max_output_megapixels,
                                   progress=lambda f, i=i, n=src.name: self._report(i, f, n))
                out_path = output_path_for(src, self.export, used)
                save_image(res.image, out_path, self.export.fmt, self.export.jpeg_quality,
                           exif=loaded.exif if self.export.preserve_exif else None,
                           icc_profile=loaded.icc_profile)
                st.done += 1
                st.outputs.append(str(out_path))
                notes = list(loaded.notes) + res.notes
                for n in notes:
                    st.notes.append((src.name, n))
                if self.on_file_done:
                    self.on_file_done(str(src), str(out_path), None, notes)
                del loaded, img, res
            except MemoryError:
                st.failed += 1
                msg = "Not enough memory for this photo (try a lower export resolution)."
                st.errors.append((str(src), msg))
                if self.on_file_done:
                    self.on_file_done(str(src), None, msg, [])
            except Exception as e:  # keep going with the next photo
                st.failed += 1
                msg = f"{type(e).__name__}: {e}"
                st.errors.append((str(src), msg + "\n" + traceback.format_exc(limit=3)))
                if self.on_file_done:
                    self.on_file_done(str(src), None, msg, [])
            finally:
                gc.collect()
                st.elapsed = time.time() - st.started
        st.skipped = st.total - st.done - st.failed
        st.elapsed = time.time() - st.started
        self._report(st.total, 1.0, "Finished")
        return st

    def _report(self, index: int, frac: float, name: str):
        if self.on_progress:
            self.on_progress(index, self.stats.total, frac, name)
