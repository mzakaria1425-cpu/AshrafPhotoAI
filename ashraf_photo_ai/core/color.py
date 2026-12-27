"""Colour: white balance, temperature/tint, saturation, vibrance (skin-aware), greenery and
the three colour grades. All colour operations are per-pixel and geometry-preserving."""
from __future__ import annotations

import cv2
import numpy as np

from .config import GRADE_NATURAL, GRADE_VIBRANT, GRADE_WEDDING
from .filters import lut_map, luminance, smoothstep


def white_balance_gains(auto_gains, wb_strength: float, keep_warmth: float,
                        temperature: float, tint: float) -> np.ndarray:
    """Combine automatic grey-world gains with the user's temperature/tint.
    Returns B, G, R multipliers normalised to keep overall brightness."""
    g = np.array(auto_gains, np.float32)
    g = np.clip(g, 0.6, 1.7)
    g = 1.0 + (g - 1.0) * wb_strength                         # partial correction = natural
    warm = keep_warmth + temperature
    g[2] *= float(2.0 ** (0.35 * warm))                       # red
    g[0] *= float(2.0 ** (-0.35 * warm))                      # blue
    g[1] *= float(2.0 ** (-0.2 * tint))                       # +tint = magenta
    lum_gain = 0.114 * g[0] + 0.587 * g[1] + 0.299 * g[2]
    return g / lum_gain


def apply_gains(lin: np.ndarray, gains: np.ndarray) -> np.ndarray:
    return lin * gains.reshape(1, 1, 3).astype(np.float32)


def _hue_skin(h):
    return np.maximum(smoothstep(0, 8, h) * (1 - smoothstep(42, 58, h)), smoothstep(345, 360, h))


def _sat_skin(s):
    return smoothstep(0.08, 0.18, s) * (1 - smoothstep(0.6, 0.78, s))


def skin_weight(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    hue = lut_map(h, 0, 360, _hue_skin)
    sat = lut_map(s, 0, 1, _sat_skin)
    val = lut_map(v, 0, 1, lambda x: smoothstep(0.15, 0.3, x))
    return cv2.multiply(cv2.multiply(hue, sat), val)


def adjust_color(srgb: np.ndarray, saturation: float, vibrance: float, green: float,
                 grade: str) -> np.ndarray:
    """Saturation, skin-protecting vibrance, greenery enhancement and the colour grade."""
    hsv = cv2.cvtColor(np.clip(srgb, 0, 1), cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    skin = skin_weight(h, s, v)

    if grade == GRADE_VIBRANT:
        vibrance += 0.12
        green += 0.1
    elif grade == GRADE_WEDDING:
        saturation -= 0.04

    if abs(saturation) > 1e-3:
        s = s * (1.0 + saturation * (1.0 - 0.5 * skin))
    if abs(vibrance) > 1e-3:
        # boost muted colours more than already-saturated ones; protect skin tones
        s = s + vibrance * s * (1.0 - s) * 1.6 * (1.0 - 0.75 * skin)
    if green > 1e-3:
        gw = cv2.multiply(lut_map(h, 0, 360, lambda x: smoothstep(60, 80, x) * (1 - smoothstep(160, 180, x))),
                          lut_map(s, 0, 1, lambda x: smoothstep(0.12, 0.25, x)))
        s = s * (1.0 + green * 0.45 * gw)
        v = v * (1.0 + green * 0.04 * gw)
    # keep skin natural: never let skin become over-saturated
    s = s - skin * np.maximum(s - 0.55, 0) * 0.6
    s = np.clip(s, 0, 1)
    y_before = luminance(srgb)
    out = cv2.cvtColor(cv2.merge([h, s.astype(np.float32), np.clip(v, 0, 1).astype(np.float32)]),
                       cv2.COLOR_HSV2BGR)
    # luminance-preserving saturation: colour intensity changes, brightness does not
    # (keeps the light/dark structure of lips, eyes and skin exactly as it was)
    dy = y_before - luminance(out)
    if green > 1e-3:
        dy = dy + (luminance(srgb) * green * 0.04 * gw)   # keep the intended greenery lift
    out = np.clip(out + dy[:, :, None], 0, 1)
    return grade_look(out, grade)


def grade_look(srgb: np.ndarray, grade: str) -> np.ndarray:
    if grade == GRADE_NATURAL:
        return srgb
    Y = luminance(srgb)
    out = srgb.copy()
    if grade == GRADE_WEDDING:
        # soft, airy, warm-cream highlights; very gentle lifted blacks ("luxury" matte)
        hl = smoothstep(0.55, 1.0, Y)[:, :, None]
        out = out + hl * np.array([-0.018, 0.004, 0.016], np.float32)
        sh = (1 - smoothstep(0.0, 0.35, Y))[:, :, None]
        out = out + sh * np.array([0.012, 0.008, 0.006], np.float32)
        out = 0.018 + out * (1 - 0.018)
    elif grade == GRADE_VIBRANT:
        hl = smoothstep(0.5, 1.0, Y)[:, :, None]
        out = out + hl * np.array([-0.006, 0.002, 0.006], np.float32)
    return np.clip(out, 0, 1).astype(np.float32)
