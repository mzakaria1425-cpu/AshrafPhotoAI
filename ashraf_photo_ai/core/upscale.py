"""2x / 4x enlargement.

Honest limitation: enlargement can NOT recover detail the camera never captured. It can only
make edges cleaner and avoid blur/blockiness when printing or cropping large.

Modes
  conservative : high-quality Lanczos interpolation + gentle detail enhancement on non-face areas.
                 Faces are pure Lanczos interpolation of the processed pixels (no invented detail).
  ai           : small CNN super-resolution (FSRCNN/ESPCN via OpenCV dnn_superres) for
                 NON-face areas only. Faces are always taken from the Lanczos path, so no
                 generative reconstruction ever touches a face.

Memory: the image is processed in horizontal strips written straight into the output buffer,
so peak RAM is roughly the size of the output plus one strip (safe on 8 GB machines)."""
from __future__ import annotations

import cv2
import numpy as np

from .config import FaceBox, ascii_safe_path, models_dir
from .faces import MaskBuilder
from .filters import gaussian

_sr_cache: dict = {}
STRIP_ROWS = 192          # input rows per strip
PAD = 8                   # Lanczos4 needs 4 source rows on each side; 8 is safe for blur too


def _model_file(scale: int):
    for name in ("FSRCNN", "ESPCN"):
        p = models_dir() / f"{name}_x{scale}.pb"
        if p.exists():
            return name, p
    return None, None


def _get_sr(scale: int):
    if scale in _sr_cache:
        return _sr_cache[scale]
    name, path = _model_file(scale)
    sr = None
    if name and hasattr(cv2, "dnn_superres"):
        try:
            sr = cv2.dnn_superres.DnnSuperResImpl_create()
            sr.readModel(ascii_safe_path(path))
            sr.setModel(name.lower(), scale)
            sr.upsample(np.zeros((16, 16, 3), np.uint8))     # make sure it really runs
        except Exception:
            sr = None
    _sr_cache[scale] = (sr, name if sr is not None else None)
    return _sr_cache[scale]


def sr_model_available(scale: int) -> str | None:
    """Name of a WORKING super-resolution model for this scale, or None."""
    return _get_sr(scale)[1]


def estimate_output_megapixels(w: int, h: int, factor: int) -> float:
    return w * h * factor * factor / 1e6


def _sr_rows(sr, strip_u8: np.ndarray, scale: int, tile: int = 256, pad: int = 12) -> np.ndarray:
    """Run the CNN over a strip in tiles (bounded memory, seamless)."""
    h, w = strip_u8.shape[:2]
    out = np.empty((h * scale, w * scale, 3), np.uint8)
    for x in range(0, w, tile):
        x0, x1 = max(0, x - pad), min(w, x + tile + pad)
        up = sr.upsample(np.ascontiguousarray(strip_u8[:, x0:x1]))
        tx = (x - x0) * scale
        tw = (min(w, x + tile) - x) * scale
        out[:, x * scale:x * scale + tw] = up[:, tx:tx + tw]
    return out


def _detail_boost(up_u8: np.ndarray, amount: float, protect: np.ndarray | None) -> np.ndarray:
    if amount <= 1e-3:
        return up_u8
    f = up_u8.astype(np.float32) * (1.0 / 255.0)
    ycc = cv2.cvtColor(f, cv2.COLOR_BGR2YCrCb)
    Y = ycc[..., 0]
    d = Y - gaussian(Y, 1.2)
    t = 0.006
    d = d * np.clip((np.abs(d) - t) / t, 0, 1)
    dY = amount * 0.7 * d
    if protect is not None:
        dY *= (1.0 - protect)
    ycc[..., 0] = np.clip(Y + dY, 0, 1)
    res = cv2.cvtColor(ycc, cv2.COLOR_YCrCb2BGR)
    out = np.clip(res * 255 + 0.5, 0, 255).astype(np.uint8)
    if protect is not None:                       # fully protected pixels: exactly the input
        full = protect >= 1.0
        out[full] = up_u8[full]
    return out


def upscale(img_u8: np.ndarray, factor: int, mode: str, strength: float, faces: list[FaceBox],
            protect_faces: bool = True, progress=None) -> tuple[np.ndarray, list[str]]:
    """img_u8: uint8 BGR. Returns (upscaled uint8 BGR, notes)."""
    notes: list[str] = []
    if factor <= 1:
        return img_u8, notes
    h, w = img_u8.shape[:2]
    W, H = w * factor, h * factor
    s = float(np.clip(strength, 0, 1))
    sr = None
    if mode == "ai":
        sr, name = _get_sr(factor)
        if sr is None:
            notes.append("AI model not available - used conservative Lanczos upscaling instead.")
            mode = "conservative"
    out = np.empty((H, W, 3), np.uint8)
    masker = MaskBuilder((H, W), faces) if (protect_faces and faces) else None
    starts = list(range(0, h, STRIP_ROWS))
    for k, y in enumerate(starts):
        y0, y1 = max(0, y - PAD), min(h, y + STRIP_ROWS + PAD)
        src = img_u8[y0:y1]
        lanczos = cv2.resize(src, (W, (y1 - y0) * factor), interpolation=cv2.INTER_LANCZOS4)
        oy0, oy1 = y0 * factor, y1 * factor
        protect = masker.rows(oy0, oy1).protect if masker is not None else None
        if protect is not None and not protect.any():
            protect = None
        if mode == "ai":
            ai = _sr_rows(sr, src, factor)
            m = np.full((oy1 - oy0, W), s, np.float32)
            if protect is not None:
                m *= (1.0 - protect)              # faces: never the CNN output
            lf = lanczos.astype(np.float32)
            res = lf + (ai.astype(np.float32) - lf) * m[:, :, None]
            del ai, lf
            strip = np.clip(res + 0.5, 0, 255).astype(np.uint8)
            if protect is not None:
                full = protect >= 1.0
                strip[full] = lanczos[full]
            strip = _detail_boost(strip, 0.3 * s, protect)
        else:
            strip = _detail_boost(lanczos, 0.6 * s, protect)
        a, b = (y - y0) * factor, (min(h, y + STRIP_ROWS) - y0) * factor
        out[y * factor:y * factor + (b - a)] = strip[a:b]
        if progress:
            progress((k + 1) / len(starts))
    if mode == "ai":
        notes.append(f"AI upscaling x{factor} ({name}) on non-face areas; faces kept on Lanczos.")
    else:
        notes.append(f"Conservative Lanczos upscaling x{factor}.")
    return out, notes
