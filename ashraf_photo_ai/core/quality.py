"""Image quality: noise reduction, JPEG artifact reduction, clarity and sharpening.

These are *spatial* operations. Wherever a protection mask is supplied (face regions),
they are faded out so that eyes, nose, mouth and facial geometry are not modified."""
from __future__ import annotations

import cv2
import numpy as np

from .filters import blend, gaussian, guided_filter, luminance, scale_px


def denoise(img: np.ndarray, strength: float, sigma: float, protect: np.ndarray | None) -> np.ndarray:
    """Edge-preserving luma + chroma noise reduction (texture-aware, CPU friendly)."""
    if strength <= 1e-3:
        return img
    ycc = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    Y, Cr, Cb = cv2.split(ycc)
    sig = max(sigma, 1.5 / 255.0)
    # chroma noise: stronger smoothing, guided by luma so colour edges stay put
    rc = int(scale_px(img, 1 / 500, 2))
    eps_c = (sig * 2.5) ** 2
    Cr2 = guided_filter(Y, Cr, rc, eps_c, subsample=max(1, rc // 3))
    Cb2 = guided_filter(Y, Cb, rc, eps_c, subsample=max(1, rc // 3))
    k = float(np.clip(strength, 0, 1.5))
    Cr = Cr + (Cr2 - Cr) * min(1.0, k * 1.2)
    Cb = Cb + (Cb2 - Cb) * min(1.0, k * 1.2)
    # luma noise: small-radius guided filter; eps tied to measured noise keeps real texture
    ry = 2 if max(img.shape[:2]) > 2500 else 1
    eps_y = (sig * (1.2 + 1.3 * k)) ** 2
    Y2 = guided_filter(Y, Y, ry, eps_y)
    Y = Y + (Y2 - Y) * min(1.0, 0.75 * k)
    out = cv2.cvtColor(cv2.merge([Y, Cr, Cb]), cv2.COLOR_YCrCb2BGR)
    return blend(out, img, protect) if protect is not None else out


def deblock(img: np.ndarray, strength: float, protect: np.ndarray | None) -> np.ndarray:
    """Reduce 8x8 JPEG blocking/ringing with a light edge-aware filter."""
    if strength <= 0.05:
        return img
    ycc = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    Y, Cr, Cb = cv2.split(ycc)
    k = float(np.clip(strength, 0, 1)) * 0.8
    Y = Y + (guided_filter(Y, Y, 3, (0.02 * strength) ** 2) - Y) * k      # blocking is mostly in luma
    Cr = Cr + (gaussian(Cr, 1.2) - Cr) * k
    Cb = Cb + (gaussian(Cb, 1.2) - Cb) * k
    res = cv2.cvtColor(cv2.merge([Y, Cr, Cb]), cv2.COLOR_YCrCb2BGR)
    return blend(res, img, protect) if protect is not None else res


def clarity(img: np.ndarray, amount: float, protect: np.ndarray | None) -> np.ndarray:
    """Mid-tone local contrast (Lightroom-style Clarity)."""
    if abs(amount) <= 1e-3:
        return img
    Y = luminance(img)
    r = int(scale_px(img, 1 / 120, 3))
    base = guided_filter(Y, Y, r, 0.01, subsample=max(1, r // 6))
    detail = Y - base
    mid = 4.0 * Y * (1.0 - Y)
    dY = amount * 0.9 * detail * mid
    if protect is not None:
        dY = dY * (1.0 - protect)
    return np.clip(img + dY[:, :, None], 0, 1)


def sharpen(img: np.ndarray, amount: float, protect: np.ndarray | None, noise_sigma: float = 0.0) -> np.ndarray:
    """Luma unsharp mask with a noise threshold (no colour fringes, no noise amplification)."""
    if amount <= 1e-3:
        return img
    Y = luminance(img)
    sigma = scale_px(img, 1 / 3500, 0.8)
    detail = Y - gaussian(Y, sigma)
    t = max(0.004, noise_sigma * 1.5)
    a = np.abs(detail)
    detail = detail * np.clip((a - t) / (t + 1e-6), 0, 1)       # soft coring threshold
    dY = amount * 0.9 * detail
    if protect is not None:
        dY = dY * (1.0 - protect)
    return np.clip(img + dY[:, :, None], 0, 1)
