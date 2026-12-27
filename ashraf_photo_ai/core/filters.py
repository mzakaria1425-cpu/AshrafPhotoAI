"""Small, dependency-free building blocks shared by the processing modules."""
from __future__ import annotations

import cv2
import numpy as np


_LUMA = np.array([[0.114, 0.587, 0.299]], np.float32)


def luminance(img: np.ndarray) -> np.ndarray:
    """Rec.601 luma of a float BGR image (multi-threaded OpenCV transform)."""
    if img.ndim == 2:
        return img
    return cv2.transform(img.astype(np.float32, copy=False), _LUMA)


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lut_map(x: np.ndarray, lo: float, hi: float, fn) -> np.ndarray:
    """Fast evaluation of a smooth function fn over x in [lo, hi] with a 256-entry lookup table
    (for weight maps; values outside the range are clamped)."""
    alpha = 255.0 / (hi - lo)
    idx = cv2.convertScaleAbs(np.maximum(x, lo), alpha=alpha, beta=-lo * alpha)
    table = np.asarray(fn(np.linspace(lo, hi, 256, dtype=np.float32)), np.float32).reshape(1, 256)
    return cv2.LUT(idx, table)


def box(x: np.ndarray, r: int) -> np.ndarray:
    return cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REFLECT)


def guided_filter(guide: np.ndarray, src: np.ndarray, radius: int, eps: float,
                  subsample: int = 1) -> np.ndarray:
    """Edge-preserving (He et al.) guided filter for a single-channel guide.

    subsample > 1 computes the coefficients on a reduced image (fast guided filter),
    which keeps large radii affordable on 24+ MP photos."""
    radius = max(1, int(radius))
    h, w = guide.shape[:2]
    if subsample > 1:
        sw, sh = max(1, w // subsample), max(1, h // subsample)
        I = cv2.resize(guide, (sw, sh), interpolation=cv2.INTER_AREA)
        p = cv2.resize(src, (sw, sh), interpolation=cv2.INTER_AREA)
        r = max(1, radius // subsample)
    else:
        I, p, r = guide, src, radius
    mean_I = box(I, r)
    mean_p = box(p, r)
    var_I = box(I * I, r) - mean_I * mean_I
    cov_Ip = box(I * p, r) - mean_I * mean_p
    a = cov_Ip / (var_I + eps)
    b = mean_p - a * mean_I
    mean_a = box(a, r)
    mean_b = box(b, r)
    if subsample > 1:
        mean_a = cv2.resize(mean_a, (w, h), interpolation=cv2.INTER_LINEAR)
        mean_b = cv2.resize(mean_b, (w, h), interpolation=cv2.INTER_LINEAR)
    return (mean_a * guide + mean_b).astype(np.float32)


def gaussian(x: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.01:
        return x
    return cv2.GaussianBlur(x, (0, 0), sigmaX=float(sigma), borderType=cv2.BORDER_REFLECT)


def scale_px(img_or_shape, fraction: float, minimum: float = 1.0) -> float:
    """A length expressed as a fraction of the image's long side (keeps preview == export)."""
    shape = img_or_shape.shape if hasattr(img_or_shape, "shape") else img_or_shape
    return max(minimum, max(shape[0], shape[1]) * fraction)


def blend(a: np.ndarray, b: np.ndarray, mask: np.ndarray | None, amount: float = 1.0) -> np.ndarray:
    """a*(1-m) + b*m, with m = mask*amount (mask is HxW, broadcast to channels)."""
    if mask is None:
        if amount >= 1.0:
            return b
        return a + (b - a) * amount
    m = mask * amount
    if a.ndim == 3 and m.ndim == 2:
        m = m[:, :, None]
    return a + (b - a) * m


def estimate_noise_sigma(gray: np.ndarray) -> float:
    """Immerkaer fast noise estimate on a float gray image (0..1). Returns sigma in 0..1 units."""
    h, w = gray.shape
    if h < 8 or w < 8:
        return 0.0
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)
    conv = cv2.filter2D(gray, -1, k, borderType=cv2.BORDER_REFLECT)
    # ignore strong edges so texture is not mistaken for noise
    edges = cv2.Laplacian(gray, cv2.CV_32F, ksize=3)
    mask = np.abs(edges) < np.percentile(np.abs(edges), 70)
    vals = np.abs(conv[1:-1, 1:-1][mask[1:-1, 1:-1]])
    if vals.size == 0:
        return 0.0
    return float(np.sqrt(np.pi / 2.0) / 6.0 * vals.mean())


def blockiness(gray: np.ndarray) -> float:
    """Ratio of luminance jumps on 8x8 JPEG block borders vs. inside blocks (1.0 = none)."""
    h, w = gray.shape
    if h < 32 or w < 32:
        return 1.0
    dx = np.abs(np.diff(gray, axis=1))
    cols = np.arange(dx.shape[1])
    border = dx[:, (cols % 8) == 7].mean()
    inner = dx[:, (cols % 8) != 7].mean() + 1e-6
    dy = np.abs(np.diff(gray, axis=0))
    rows = np.arange(dy.shape[0])
    border_y = dy[(rows % 8) == 7, :].mean()
    inner_y = dy[(rows % 8) != 7, :].mean() + 1e-6
    return float(0.5 * (border / inner + border_y / inner_y))


def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    return np.power(np.clip(x, 0, None), 2.2, dtype=np.float32)


def linear_to_srgb(x: np.ndarray) -> np.ndarray:
    return np.power(np.clip(x, 0, None), 1.0 / 2.2, dtype=np.float32)
