"""Per-photo analysis: measures each image and derives its own automatic corrections.

This is what keeps batch editing from applying identical settings blindly: every photo
gets its own exposure, white balance, highlight protection, noise reduction and sharpening
values based on what was actually measured in it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from .config import FaceBox
from .filters import blockiness, estimate_noise_sigma, luminance, srgb_to_linear

SCENES_AR = {
    "night": "ليلي", "flash": "فلاش", "outdoor": "خارجي نهاري", "indoor": "داخلي",
    "bright_white": "أبيض ساطع (فستان زفاف)", "group": "جماعي", "portrait": "بورتريه",
    "general": "عام",
}


@dataclass
class Analysis:
    width: int = 0
    height: int = 0
    mean_lum: float = 0.5
    median_lum: float = 0.5
    p01: float = 0.0
    p99: float = 1.0
    clipped_highlights: float = 0.0      # fraction of near-white pixels
    white_area: float = 0.0              # bright, low-saturation area (dresses, walls)
    dark_area: float = 0.0
    noise_sigma: float = 0.0
    sharpness: float = 0.0               # variance of Laplacian (thumbnail)
    blockiness: float = 1.0
    wb_gains: tuple[float, float, float] = (1.0, 1.0, 1.0)   # B, G, R
    cast_warmth: float = 0.0             # >0 warm (orange) cast in the original
    green_fraction: float = 0.0
    sky_fraction: float = 0.0
    face_lum: float | None = None
    background_lum: float | None = None
    faces: list[FaceBox] = field(default_factory=list)
    scenes: list[str] = field(default_factory=list)
    # derived automatic corrections
    auto: dict = field(default_factory=dict)

    def summary_ar(self) -> str:
        sc = "، ".join(SCENES_AR.get(s, s) for s in self.scenes) or "عام"
        return (f"المشهد: {sc} | الوجوه: {len(self.faces)} | الإضاءة المتوسطة: {self.median_lum:.2f} | "
                f"التشويش: {self.noise_sigma * 255:.1f} | تعديل التعريض: {self.auto.get('ev', 0):+.2f} EV")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["faces"] = [f.to_dict() for f in self.faces]
        return d


def _thumb(img: np.ndarray, side: int = 640) -> np.ndarray:
    h, w = img.shape[:2]
    f = min(1.0, side / max(h, w))
    if f >= 1:
        return img
    return cv2.resize(img, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)


def analyze(img: np.ndarray, faces: list[FaceBox], is_jpeg: bool = False, is_raw: bool = False) -> Analysis:
    """img: float BGR full resolution. faces: already detected/corrected face boxes."""
    h, w = img.shape[:2]
    a = Analysis(width=w, height=h, faces=list(faces))
    t = _thumb(img)
    th, tw = t.shape[:2]
    Y = luminance(t)
    a.mean_lum = float(Y.mean())
    a.median_lum = float(np.median(Y))
    a.p01, a.p99 = (float(v) for v in np.percentile(Y, [1, 99]))
    hsv = cv2.cvtColor(t, cv2.COLOR_BGR2HSV)
    H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    a.clipped_highlights = float((t.max(axis=2) > 0.985).mean())
    a.white_area = float(((V > 0.82) & (S < 0.12)).mean())
    a.dark_area = float((Y < 0.12).mean())
    a.green_fraction = float(((H > 65) & (H < 170) & (S > 0.18) & (V > 0.15)).mean())
    upper = slice(0, max(1, th // 3))
    a.sky_fraction = float(((H[upper] > 190) & (H[upper] < 250) & (S[upper] > 0.15) & (V[upper] > 0.45)).mean())

    # Noise is measured at FULL resolution on a centre crop (downscaling would hide it)
    cy, cx = h // 2, w // 2
    r = 512
    crop = img[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
    a.noise_sigma = estimate_noise_sigma(luminance(crop))
    a.sharpness = float(cv2.Laplacian(luminance(_thumb(img, 1200)), cv2.CV_32F).var())
    a.blockiness = blockiness(luminance(crop)) if is_jpeg else 1.0

    # White balance: robust grey-world weighted towards neutral mid-tones, in linear light
    lin = srgb_to_linear(t)
    Ylin = luminance(lin)
    weight = ((Ylin > 0.02) & (Ylin < 0.85)).astype(np.float32) * np.clip(1.0 - S * 2.2, 0.05, 1.0)
    # exclude skin from the white-balance estimate (skin is not grey)
    skin = (H < 50) & (S > 0.15) & (S < 0.7)
    weight[skin] *= 0.2
    wsum = float(weight.sum()) + 1e-6
    means = [float((lin[..., c] * weight).sum() / wsum) + 1e-6 for c in range(3)]
    b, g, rr = means
    gains = np.array([g / b, 1.0, g / rr], np.float32)
    a.cast_warmth = float(np.log2((rr + 1e-6) / (b + 1e-6)))
    a.wb_gains = tuple(float(v) for v in gains)

    # Faces vs. background brightness
    if faces:
        face_vals = []
        mask = np.zeros((th, tw), bool)
        for f in faces:
            x, y, fw, fh = f.to_px(tw, th)
            x0, y0 = x + fw // 5, y + fh // 5
            x1, y1 = x + fw - fw // 5, y + fh - fh // 5
            if x1 > x0 and y1 > y0:
                face_vals.append(Y[y0:y1, x0:x1].ravel())
                mask[y:y + fh, x:x + fw] = True
        if face_vals:
            a.face_lum = float(np.median(np.concatenate(face_vals)))
            bg = Y[~mask]
            a.background_lum = float(np.median(bg)) if bg.size else a.median_lum

    a.scenes = classify(a)
    a.auto = auto_corrections(a, is_raw)
    return a


def classify(a: Analysis) -> list[str]:
    s = []
    if (a.median_lum < 0.2 and a.p99 < 0.92) or (a.dark_area > 0.5 and a.median_lum < 0.22):
        s.append("night")
    if a.face_lum is not None and a.background_lum is not None:
        if a.face_lum > 0.35 and a.background_lum < 0.22 and a.face_lum > 2.0 * a.background_lum:
            s.append("flash")
    if a.white_area > 0.06:
        s.append("bright_white")
    if (a.green_fraction > 0.12 or a.sky_fraction > 0.2) and a.median_lum > 0.3:
        s.append("outdoor")
    elif "night" not in s and a.cast_warmth > 0.45:
        s.append("indoor")
    n = len(a.faces)
    if n >= 3:
        s.append("group")
    elif n >= 1 and max(f.w * f.h for f in a.faces) > 0.02:
        s.append("portrait")
    return s or ["general"]


def auto_corrections(a: Analysis, is_raw: bool) -> dict:
    """Derive this photo's own automatic corrections from the measurements."""
    sc = set(a.scenes)
    # --- exposure: bring the key (and the faces) to a natural level -------------------------
    target = 0.44
    if "night" in sc:
        target = 0.32          # keep the mood of a night photo, but make it readable
    if "bright_white" in sc:
        target = 0.47
    def ev_for(cur: float, tgt: float) -> float:
        # in linear light (gamma 2.2)
        return float(np.log2((tgt ** 2.2) / (max(cur, 0.02) ** 2.2)))

    ev = ev_for(a.median_lum, target)
    if a.face_lum is not None:
        face_target = 0.56 if "night" not in sc else 0.5
        ev_face = ev_for(a.face_lum, face_target)
        ev = ev_face if "flash" in sc else 0.35 * ev + 0.65 * ev_face
    ev *= 0.75                                   # natural, not fully normalised
    if ev < 0:
        # darkening is done gently; bright whites are handled by the highlight roll-off instead
        ev *= 0.5
        if a.face_lum is not None:
            ev = max(ev, ev_for(a.face_lum, 0.54))
    ev = float(np.clip(ev, -0.8, 2.2 if "night" not in sc else 1.8))
    if a.p99 > 0.97 and ev > 0:                  # highlights already at the top: be careful
        ev *= 0.7
    if "bright_white" in sc and ev < 0:
        # a white dress must stay WHITE: never darken the whole photo because of it;
        # the highlight roll-off recovers the fabric detail instead
        ev = max(ev, -0.1)

    highlights = 0.15 + min(0.35, a.clipped_highlights * 4 + a.white_area * 1.2)
    if "bright_white" in sc:
        highlights = max(highlights, 0.35)
    shadows = 0.15 + min(0.45, a.dark_area * 0.9)
    if "night" in sc:
        shadows = min(shadows, 0.35)              # lifting deep shadows at night reveals noise
    if "flash" in sc:
        shadows = max(shadows, 0.6)               # recover the dark background around flash subjects

    # --- noise -----------------------------------------------------------------------------
    # brightening (exposure + shadow lift) amplifies noise: judge the noise as it WILL look
    noise_gain = float(2.0 ** (max(ev, 0.0) / 2.2) * (1.0 + 0.6 * shadows * (a.dark_area > 0.2)))
    sigma255 = a.noise_sigma * 255.0 * noise_gain
    nr = float(np.clip((sigma255 - 1.0) / 3.5, 0.0, 1.2))
    deblock = float(np.clip((a.blockiness - 1.15) / 0.6, 0, 1))

    # --- sharpening / clarity -------------------------------------------------------------
    soft = a.sharpness < 0.0012
    sharpen = 0.45 + (0.35 if soft else 0.0) - 0.25 * nr
    clarity = 0.2 if "night" not in sc else 0.08
    if "portrait" in sc:
        clarity *= 0.6

    # --- colour ----------------------------------------------------------------------------
    wb_strength = 0.75
    keep_warmth = 0.0
    if "indoor" in sc:
        keep_warmth = 0.12                         # tungsten scenes keep a touch of warmth
    if "night" in sc:
        wb_strength = 0.55
    vibrance = 0.18
    green = 0.25 if a.green_fraction > 0.08 else 0.0
    if "night" in sc:
        vibrance = 0.08
    face_boost = 0.0
    if a.face_lum is not None:
        # how much brighter faces should become *relative* to the global change
        face_boost = float(np.clip((0.46 - a.face_lum) * 1.2, 0, 0.6))
        if "flash" in sc:
            face_boost = 0.0
    return dict(ev=ev, highlights=float(highlights), shadows=float(shadows), nr=nr,
                deblock=deblock, sharpen=float(max(0.1, sharpen)), clarity=clarity,
                wb_strength=wb_strength, keep_warmth=keep_warmth, vibrance=vibrance,
                green=green, contrast=0.08, brightness=0.0, face_boost=face_boost,
                saturation=0.0, noise_gain=noise_gain)


def neutral_corrections() -> dict:
    return dict(ev=0.0, highlights=0.0, shadows=0.0, nr=0.0, deblock=0.0, sharpen=0.0,
                clarity=0.0, wb_strength=0.0, keep_warmth=0.0, vibrance=0.0, green=0.0,
                contrast=0.0, brightness=0.0, face_boost=0.0, saturation=0.0, noise_gain=1.0)
