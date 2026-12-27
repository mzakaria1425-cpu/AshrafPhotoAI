"""Lighting: exposure, highlight protection, shadow recovery, dynamic range, contrast and
face-area brightness.

Every operation here is a *tone* operation (a per-pixel brightness change, or a very smooth
gain map). Tone operations cannot move, reshape or invent facial features."""
from __future__ import annotations

import cv2
import numpy as np

from .config import FaceBox
from .filters import gaussian, guided_filter, luminance, scale_px, smoothstep


def apply_exposure(lin: np.ndarray, ev: float) -> np.ndarray:
    if abs(ev) < 1e-4:
        return lin
    return lin * np.float32(2.0 ** ev)


def local_tone(lin: np.ndarray, shadows: float, highlights: float,
               protect: np.ndarray | None = None, faces: list[FaceBox] | None = None) -> np.ndarray:
    """Edge-aware shadow lift / highlight recovery (like Lightroom's Shadows/Highlights).
    The gain map is computed from an edge-preserving blurred luminance, so local contrast and
    detail are preserved and halos are minimised.

    Inside protected face regions the gain is made spatially uniform (heavily smoothed), so the
    face is brightened as a whole and the relative contrast of eyes, brows and lips is unchanged."""
    if shadows <= 1e-3 and highlights <= 1e-3:
        return lin
    Y = luminance(lin)
    logY = np.log2(Y + 1e-4)
    r = int(scale_px(lin, 1 / 40, 4))
    sub = max(1, r // 8)
    base = guided_filter(logY, logY, r, 0.25, subsample=sub)
    # perceptual position of the smoothed base (0 = black, 1 = white)
    p = np.clip((base + 10.0) / 10.0, 0, 1)          # log2 range -10..0
    w_s = (1.0 - smoothstep(0.35, 0.78, p)) ** 2
    w_h = smoothstep(0.80, 0.98, p) ** 1.5
    # highlights are mostly handled by the soft roll-off; the local part only gently tames
    # large bright areas so whites stay white (not grey)
    ev_map = (shadows * 1.6 * w_s - highlights * 0.35 * w_h).astype(np.float32)
    if protect is not None and faces and float(protect.max()) > 0:
        # one uniform gain per face (its average): the face brightens evenly, features keep
        # exactly their relative contrast
        h, w = ev_map.shape
        const = ev_map.copy()
        for fb in sorted(faces, key=lambda f: f.w * f.h):          # small faces last = on top
            x, y, fw, fh = fb.to_px(w, h)
            mean_ev = float(ev_map[y:y + fh, x:x + fw].mean()) if fw > 0 and fh > 0 else 0.0
            px, py = int(fw * 0.6), int(fh * 0.7)
            const[max(0, y - py):y + fh + py, max(0, x - px):x + fw + px] = mean_ev
        ev_map = ev_map + (const - ev_map) * protect
    gain = cv2.exp(ev_map * np.float32(np.log(2.0)))
    return lin * gain[:, :, None]


def highlight_shoulder(lin: np.ndarray, strength: float) -> np.ndarray:
    """Soft roll-off of highlights (protects white wedding dresses and skies from clipping).
    Works on luminance so hues are kept, then gently desaturates only out-of-gamut pixels."""
    knee = float(np.clip(0.86 - 0.2 * strength, 0.6, 0.88))
    span = 1.0 - knee
    Y = luminance(lin)
    over = cv2.max(Y - knee, 0.0)
    if float(over.max()) > 0:
        comp = cv2.exp(over * (-1.0 / span))
        Yc = knee + span * (1.0 - comp)                 # roll-off above the knee
        ratio = np.where(Y > knee, Yc / (Y + 1e-6), 1.0).astype(np.float32)
        out = lin * ratio[:, :, None]
    else:
        out = lin
    # keep any channel that still exceeds 1.0 inside gamut without a hue shift
    b, g, r = cv2.split(out)
    mx = cv2.max(cv2.max(b, g), r)
    if float(mx.max()) > 1.0:
        Yo = luminance(out)
        k = np.where(mx > 1.0, (1.0 - Yo) / (mx - Yo + 1e-6), 1.0).clip(0, 1).astype(np.float32)
        out = Yo[:, :, None] + (out - Yo[:, :, None]) * k[:, :, None]
    return np.clip(out, 0, 1)


def face_light(lin: np.ndarray, faces: list[FaceBox], boost: float) -> np.ndarray:
    """Brighten faces with a very smooth gain map (soft light, no detail change)."""
    if boost <= 1e-3 or not faces:
        return lin
    h, w = lin.shape[:2]
    small = 256
    f = small / max(h, w)
    sw, sh = max(1, round(w * f)), max(1, round(h * f))
    m = np.zeros((sh, sw), np.float32)
    for fb in faces:
        x, y, fw, fh = fb.to_px(sw, sh)
        cx, cy = x + fw / 2, y + fh / 2
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        d = ((xx - cx) / (fw * 0.9 + 1e-3)) ** 2 + ((yy - cy) / (fh * 1.0 + 1e-3)) ** 2
        m = np.maximum(m, np.exp(-d * 1.2))
    m = gaussian(m, 2.0)
    import cv2
    m = cv2.resize(m, (w, h), interpolation=cv2.INTER_CUBIC)
    gain = np.exp2(boost * np.clip(m, 0, 1)).astype(np.float32)
    return lin * gain[:, :, None]


def contrast_curve(srgb: np.ndarray, contrast: float, brightness: float) -> np.ndarray:
    """Natural S-curve contrast (slope 1+c at mid-grey, monotonic) and mid-tone brightness."""
    x = np.clip(srgb, 0, 1)
    if abs(brightness) > 1e-3:
        gamma = float(2.0 ** (-brightness))
        x = np.power(x, gamma, dtype=np.float32)
    if abs(contrast) > 1e-3:
        c = float(np.clip(contrast, -0.8, 0.9))
        x = x + c * 4.0 * x * (1.0 - x) * (x - 0.5)
    return np.clip(x, 0, 1).astype(np.float32)
