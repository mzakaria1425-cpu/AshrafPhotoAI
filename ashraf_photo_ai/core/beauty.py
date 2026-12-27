"""Subtle, identity-preserving skin retouching.

What it does:   reduces blotchiness and small blemishes on skin, evens skin brightness slightly.
What it never does: reshape, warp, move or generate anything. Eyes, eyebrows, nose and mouth
are excluded with a feathered mask, and fine texture (pores) is kept.

Technique: band-pass (frequency separation). Fine detail (pores) is kept, only the
mid-frequency band that carries blemishes and uneven tone is reduced."""
from __future__ import annotations

import cv2
import numpy as np

from .config import FaceBox
from .faces import detect_eyes, feature_exclusion
from .filters import gaussian


def _skin_mask(crop: np.ndarray) -> np.ndarray:
    u8 = np.clip(crop * 255 + 0.5, 0, 255).astype(np.uint8)
    ycc = cv2.cvtColor(u8, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    cr, cb = ycc[..., 1], ycc[..., 2]
    # soft YCrCb skin model (works across skin tones)
    d = ((cr - 152) / 22) ** 2 + ((cb - 108) / 24) ** 2
    return np.exp(-d * 0.9).astype(np.float32)


def retouch(img: np.ndarray, faces: list[FaceBox], beauty: float, smoothing: float) -> np.ndarray:
    """img: float BGR. beauty, smoothing in 0..1. Returns a new image."""
    if not faces or (beauty <= 1e-3 and smoothing <= 1e-3):
        return img
    out = img.copy()
    h, w = img.shape[:2]
    for f in faces:
        x, y, fw, fh = f.to_px(w, h)
        if fw < 24 or fh < 24:          # too small to retouch safely / visibly
            continue
        pad = int(0.15 * max(fw, fh))
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(w, x + fw + pad), min(h, y + fh + pad)
        crop = img[y0:y1, x0:x1]
        ch, cw = crop.shape[:2]

        # region mask: ellipse inscribed in the face box, feathered
        ell = np.zeros((ch, cw), np.float32)
        cv2.ellipse(ell, (x - x0 + fw // 2, y - y0 + fh // 2), (int(fw * 0.48), int(fh * 0.58)),
                    0, 0, 360, 1.0, -1)
        ell = gaussian(ell, max(1.0, fw / 25))

        # facial features stay untouched
        gray = cv2.cvtColor(np.clip(crop * 255, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY)
        face_gray = gray[y - y0:y - y0 + fh, x - x0:x - x0 + fw]
        eyes = detect_eyes(face_gray)
        excl_face = feature_exclusion(fw, fh, eyes)
        excl = np.zeros((ch, cw), np.float32)
        target = excl[y - y0:y - y0 + fh, x - x0:x - x0 + fw]
        target[:, :] = excl_face[:target.shape[0], :target.shape[1]]
        mask = ell * _skin_mask(crop) * (1.0 - np.clip(excl, 0, 1))
        mask = gaussian(mask, max(1.0, fw / 80))

        # frequency separation
        s1 = max(0.6, fw / 260.0)       # below this: pores / fine texture (kept)
        s2 = max(2.0, fw / 40.0)        # above this: shape & lighting (kept)
        g1 = gaussian(crop, s1)
        g2 = gaussian(crop, s2)
        fine = crop - g1
        mid = g1 - g2
        k_mid = float(np.clip(0.25 + 0.65 * smoothing, 0, 0.9))       # how much blemish band to remove
        keep_fine = float(np.clip(1.0 - 0.25 * smoothing, 0.7, 1.0))  # pores mostly kept
        smooth = g2 + mid * (1.0 - k_mid) + fine * keep_fine
        # balanced skin brightness: very gently pull skin luminance toward its local average
        if beauty > 0:
            region = mask > 0.3
            if region.any():
                mean = smooth[region].mean(axis=0)
                smooth = smooth + (mean - g2) * (0.08 * beauty)
        amount = float(np.clip(0.35 + 0.65 * beauty, 0, 1)) * float(np.clip(smoothing * 1.4, 0, 1))
        m = (mask * amount)[:, :, None]
        out[y0:y1, x0:x1] = crop + (smooth - crop) * m
    return np.clip(out, 0, 1)
