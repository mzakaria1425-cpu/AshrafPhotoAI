"""Face detection and the face-protection masks.

Detection is NEVER assumed to be perfect:
  * results can be inspected and corrected manually (add / remove boxes);
  * if no face is found, face-specific retouching is simply skipped.

Detectors (all offline, CPU):
  1. YuNet (OpenCV DNN) if models/face_detection_yunet_2023mar.onnx is present - most accurate;
  2. Haar cascades bundled with OpenCV (frontal + profile, both directions) - always available.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .config import FaceBox, FaceOverride, ascii_safe_path, models_dir
from .filters import gaussian

DETECT_MAX_SIDE = 1600
YUNET_FILE = "face_detection_yunet_2023mar.onnx"

_cascades: dict[str, cv2.CascadeClassifier] = {}
_yunet = None
_yunet_checked = False


def _cascade_path(name: str) -> str:
    """Haar cascade file: OpenCV's own data folder, or the copy bundled with the .exe."""
    import os
    candidates = []
    try:
        candidates.append(os.path.join(cv2.data.haarcascades, name))
    except Exception:
        pass
    candidates.append(str(models_dir() / "cascades" / name))
    for c in candidates:
        if os.path.exists(c):
            return c
    return candidates[-1]


def _cascade(name: str) -> cv2.CascadeClassifier:
    if name not in _cascades:
        # cv2 cannot open non-ASCII paths on Windows -> read via a temp copy if needed
        _cascades[name] = cv2.CascadeClassifier(ascii_safe_path(_cascade_path(name)))
    return _cascades[name]


def yunet_available() -> bool:
    return (models_dir() / YUNET_FILE).exists()


def _get_yunet():
    global _yunet, _yunet_checked
    if not _yunet_checked:
        _yunet_checked = True
        p = models_dir() / YUNET_FILE
        if p.exists():
            try:
                _yunet = cv2.FaceDetectorYN.create(ascii_safe_path(p), "", (320, 320), 0.7, 0.3, 5000)
            except Exception:
                _yunet = None
    return _yunet


def detector_name() -> str:
    return "YuNet DNN" if _get_yunet() is not None else "OpenCV Haar cascades"


def _iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    if inter == 0:
        return 0.0
    small = min(aw * ah, bw * bh)
    return inter / float(small)   # overlap relative to the smaller box (merges nested boxes)


def _merge(boxes: list[tuple[float, float, float, float, float]]) -> list[tuple]:
    boxes = sorted(boxes, key=lambda b: -b[4])
    kept: list[tuple] = []
    for b in boxes:
        if all(_iou(b[:4], k[:4]) < 0.4 for k in kept):
            kept.append(b)
    return kept


def _skin_fraction(img_u8: np.ndarray, x: int, y: int, w: int, h: int) -> float:
    crop = img_u8[y:y + h, x:x + w]
    if crop.size == 0:
        return 0.0
    ycc = cv2.cvtColor(crop, cv2.COLOR_BGR2YCrCb)
    cr, cb = ycc[..., 1], ycc[..., 2]
    skin = (cr > 130) & (cr < 180) & (cb > 70) & (cb < 135)
    return float(skin.mean())


def detect_faces(img: np.ndarray) -> list[FaceBox]:
    """Detect faces in a float BGR image. Returns normalised boxes."""
    h, w = img.shape[:2]
    scale = min(1.0, DETECT_MAX_SIDE / max(h, w))
    small = cv2.resize(img, (max(1, round(w * scale)), max(1, round(h * scale))),
                       interpolation=cv2.INTER_AREA) if scale < 1 else img
    small_u8 = np.clip(small * 255 + 0.5, 0, 255).astype(np.uint8)
    sh, sw = small_u8.shape[:2]
    found: list[tuple[float, float, float, float, float]] = []

    yn = _get_yunet()
    if yn is not None:
        try:
            yn.setInputSize((sw, sh))
            _, faces = yn.detect(small_u8)
            if faces is not None:
                for f in faces:
                    x, y, fw, fh, score = float(f[0]), float(f[1]), float(f[2]), float(f[3]), float(f[-1])
                    found.append((x, y, fw, fh, score))
        except Exception:
            found = []

    if yn is None or not found:
        gray = cv2.cvtColor(small_u8, cv2.COLOR_BGR2GRAY)
        # dark, noisy photos (night / high ISO): noise creates false "faces" after equalisation
        from .filters import estimate_noise_sigma
        nz = estimate_noise_sigma(gray.astype(np.float32) / 255.0) * 255
        dark = float(gray.mean()) < 70
        if nz > 2.0 or dark:
            gray = cv2.GaussianBlur(gray, (0, 0), 1.0 + min(1.5, nz / 4))
        gray = cv2.equalizeHist(gray) if not dark else cv2.createCLAHE(2.0, (8, 8)).apply(gray)
        min_side = max(20, int(min(sh, sw) * 0.025))
        colorful = float(np.std(small_u8.astype(np.int16) - small_u8[..., [1]].astype(np.int16))) > 4
        for name, weight in (("haarcascade_frontalface_default.xml", 1.0),
                             ("haarcascade_frontalface_alt2.xml", 0.95)):
            dets = _cascade(name).detectMultiScale(gray, 1.08, 6, minSize=(min_side, min_side))
            for (x, y, fw, fh) in dets:
                found.append((x, y, fw, fh, weight))
        prof = _cascade("haarcascade_profileface.xml")
        for flip in (False, True):
            g = cv2.flip(gray, 1) if flip else gray
            for (x, y, fw, fh) in prof.detectMultiScale(g, 1.08, 10, minSize=(min_side, min_side)):
                if flip:
                    x = sw - x - fw
                found.append((x, y, fw, fh, 0.8))
        merged = _merge(found)
        found = []
        for b in merged:
            x, y, fw, fh, s = b
            # reject obvious false positives on colour photos (no skin tones at all);
            # profile-only detections must show more skin to be trusted
            need = 0.25 if s < 0.9 else 0.08
            if colorful and _skin_fraction(small_u8, int(x), int(y), int(fw), int(fh)) < need:
                continue
            found.append(b)
    else:
        found = _merge(found)

    out = []
    for (x, y, fw, fh, s) in found:
        out.append(FaceBox(x=float(max(0.0, x / sw)), y=float(max(0.0, y / sh)),
                           w=float(min(1.0, fw / sw)), h=float(min(1.0, fh / sh)),
                           score=float(s), source="auto"))
    out.sort(key=lambda f: (f.y, f.x))
    return out


def apply_override(auto_faces: list[FaceBox], override: FaceOverride | None) -> list[FaceBox]:
    """Combine automatic detections with the user's manual corrections."""
    if override is None:
        return list(auto_faces)
    result = []
    for f in auto_faces:
        rejected = any(_iou((f.x, f.y, f.w, f.h), (r.x, r.y, r.w, r.h)) > 0.6 for r in override.removed_auto)
        if not rejected:
            result.append(f)
    result.extend(override.added)
    return result


@dataclass
class FaceMasks:
    protect: np.ndarray        # 1 inside protected face region (feathered edge)
    core: np.ndarray           # bool: exact face rectangles (expanded) - used for strict restore
    count: int


class MaskBuilder:
    """Pre-computes each face's protection region once; .rows(r0, r1) then returns any
    horizontal band of the full-size mask cheaply (used for strip processing of huge images)."""

    def __init__(self, shape: tuple[int, int], faces: list[FaceBox], expand: float = 0.18,
                 feather: float = 0.25):
        h, w = shape[:2]
        self.h, self.w = h, w
        self.items = []
        for f in faces:
            x, y, fw, fh = f.to_px(w, h)
            ex, ey = int(fw * expand), int(fh * expand)
            x0, y0 = max(0, x - ex), max(0, y - int(ey * 1.3))   # more room for hair/forehead
            x1, y1 = min(w, x + fw + ex), min(h, y + fh + ey)
            if x1 <= x0 or y1 <= y0:
                continue
            fx, fy = int(fw * feather), int(fh * feather)
            sx0, sy0, sx1, sy1 = max(0, x0 - fx), max(0, y0 - fy), min(w, x1 + fx), min(h, y1 + fy)
            rh, rw = sy1 - sy0, sx1 - sx0
            # the soft edge is smooth, so compute it at a reduced size for speed
            s = min(1.0, 384.0 / max(rh, rw))
            sh_, sw_ = max(2, int(round(rh * s))), max(2, int(round(rw * s)))
            small = np.zeros((sh_, sw_), np.float32)
            small[int((y0 - sy0) * s):int(np.ceil((y1 - sy0) * s)), int((x0 - sx0) * s):int(np.ceil((x1 - sx0) * s))] = 1.0
            small = gaussian(small, max(1.0, max(fx, fy) * s / 2.5))
            region = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_LINEAR) if s < 1 else small
            region[y0 - sy0:y1 - sy0, x0 - sx0:x1 - sx0] = 1.0
            self.items.append(((x0, y0, x1, y1), (sx0, sy0, sx1, sy1), np.clip(region, 0, 1)))

    def rows(self, r0: int, r1: int) -> FaceMasks:
        core = np.zeros((r1 - r0, self.w), bool)
        soft = np.zeros((r1 - r0, self.w), np.float32)
        for (x0, y0, x1, y1), (sx0, sy0, sx1, sy1), region in self.items:
            if sy1 <= r0 or sy0 >= r1:
                continue
            cy0, cy1 = max(y0, r0), min(y1, r1)
            if cy1 > cy0:
                core[cy0 - r0:cy1 - r0, x0:x1] = True
            py0, py1 = max(sy0, r0), min(sy1, r1)
            band = soft[py0 - r0:py1 - r0, sx0:sx1]
            np.maximum(band, region[py0 - sy0:py1 - sy0], out=band)
        soft[core] = 1.0
        return FaceMasks(protect=soft, core=core, count=len(self.items))


def build_masks(shape: tuple[int, int], faces: list[FaceBox], expand: float = 0.18,
                feather: float = 0.25, rows: tuple[int, int] | None = None) -> FaceMasks:
    """Protection mask: the (expanded) face rectangle is exactly 1, with a soft falloff around it
    so that edits blend smoothly into the protected region.
    rows=(r0, r1) builds only that horizontal band of the full-size mask."""
    mb = MaskBuilder(shape, faces, expand, feather)
    r0, r1 = rows if rows is not None else (0, shape[0])
    return mb.rows(r0, r1)


def feature_exclusion(fw: int, fh: int, eyes: list[tuple[int, int, int, int]] | None = None) -> np.ndarray:
    """Mask (1 = keep untouched) of eyes/brows, nose and mouth inside a face box of size fw x fh.
    Geometric zones are always used (safe even when eye detection fails)."""
    m = np.zeros((fh, fw), np.float32)

    def rect(x0, y0, x1, y1):
        m[int(y0 * fh):int(y1 * fh), int(x0 * fw):int(x1 * fw)] = 1.0

    rect(0.08, 0.18, 0.92, 0.52)    # eyes + eyebrows band
    rect(0.36, 0.40, 0.64, 0.72)    # nose
    rect(0.24, 0.66, 0.76, 0.90)    # mouth / lips
    for (ex, ey, ew, eh) in eyes or []:
        pad_w, pad_h = int(ew * 0.3), int(eh * 0.4)
        m[max(0, ey - pad_h):ey + eh + pad_h, max(0, ex - pad_w):ex + ew + pad_w] = 1.0
    return gaussian(m, max(1.0, fw / 60))


def detect_eyes(face_u8_gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    h, w = face_u8_gray.shape[:2]
    if min(h, w) < 40:
        return []
    upper = face_u8_gray[: int(h * 0.65)]
    eyes = _cascade("haarcascade_eye_tree_eyeglasses.xml").detectMultiScale(
        upper, 1.1, 5, minSize=(max(8, w // 10), max(8, w // 10)))
    return [tuple(int(v) for v in e) for e in eyes]
