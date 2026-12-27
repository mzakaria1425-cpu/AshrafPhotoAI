"""The processing pipeline: combines analysis, lighting, colour, quality, beauty, face
protection and upscaling into one call.

Order (chosen for quality and safety):
  1. JPEG artifact + noise reduction  (before anything amplifies noise)
  2. linear light: white balance, exposure, shadows/highlights, face light, highlight roll-off
  3. contrast / brightness curve, colour (saturation, vibrance, greenery, grade)
  4. clarity, sharpening            (faded out on faces)
  5. skin retouch                    (faces only, features excluded)
  6. strict face protection          (restores original face pixels exactly, if enabled)
  7. upscaling                       (faces never go through the AI model)
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from . import beauty, color, lighting, quality
from .analysis import Analysis, analyze, neutral_corrections
from .config import FACE_OFF, FACE_STANDARD, FACE_STRICT, EditParams, FaceBox
from .faces import build_masks
from .filters import linear_to_srgb, srgb_to_linear
from .upscale import upscale as do_upscale


@dataclass
class ResolvedParams:
    ev: float
    brightness: float
    contrast: float
    highlights: float
    shadows: float
    temperature: float
    tint: float
    saturation: float
    vibrance: float
    green: float
    sharpen: float
    nr: float
    deblock: float
    clarity: float
    wb_strength: float
    keep_warmth: float
    face_boost: float
    beauty: float
    smoothing: float


def resolve(params: EditParams, analysis: Analysis, session_warmth: float | None = None) -> ResolvedParams:
    """Final values = this photo's automatic values + the user's offsets."""
    a = analysis.auto if params.auto_enhance else neutral_corrections()
    keep_warmth = a["keep_warmth"] if session_warmth is None else session_warmth
    return ResolvedParams(
        ev=a["ev"] + params.exposure / 100 * 2.0,
        brightness=a["brightness"] + params.brightness / 100 * 0.5,
        contrast=a["contrast"] + params.contrast / 100 * 0.6,
        highlights=float(np.clip(a["highlights"] - params.highlights / 100, 0, 1.6)),
        shadows=float(np.clip(a["shadows"] + params.shadows / 100, 0, 1.4)),
        temperature=params.temperature / 100 * 0.6,
        tint=params.tint / 100 * 0.6,
        saturation=a["saturation"] + params.saturation / 100 * 0.6,
        vibrance=a["vibrance"] + params.vibrance / 100 * 0.8,
        green=a["green"],
        sharpen=float(np.clip(a["sharpen"] + params.sharpness / 100, 0, 2)),
        nr=float(np.clip(a["nr"] + params.noise_reduction / 100, 0, 1.5)),
        deblock=a["deblock"],
        clarity=float(np.clip(a["clarity"] + params.clarity / 100 * 0.6, -0.6, 1.0)),
        wb_strength=a["wb_strength"],
        keep_warmth=keep_warmth,
        face_boost=a["face_boost"],
        beauty=params.beauty_strength / 100,
        smoothing=params.skin_smoothing / 100,
    )


@dataclass
class ProcessResult:
    image: np.ndarray                 # float BGR (1x) or uint8 (after upscaling)
    analysis: Analysis
    faces: list[FaceBox]
    notes: list[str] = field(default_factory=list)
    timings: dict = field(default_factory=dict)


def enhance(img: np.ndarray, analysis: Analysis, params: EditParams, faces: list[FaceBox],
            session_warmth: float | None = None, progress=None) -> ProcessResult:
    """Enhance a float BGR image at its current resolution (no upscaling)."""
    t0 = time.perf_counter()
    notes: list[str] = []
    timings: dict = {}
    rp = resolve(params, analysis, session_warmth)
    mode = params.face_mode
    masks = build_masks(img.shape, faces) if faces else None
    protect = masks.protect if (masks is not None and mode in (FACE_STANDARD, FACE_STRICT)) else None
    original = img

    def step(name, frac):
        timings[name] = round(time.perf_counter() - t0, 3)
        if progress:
            progress(frac)

    # 1. clean-up
    x = img
    if rp.deblock > 0:
        x = quality.deblock(x, rp.deblock, protect)
    x = quality.denoise(x, rp.nr, analysis.noise_sigma, protect)
    step("denoise", 0.25)

    # 2. linear-light tone & white balance
    lin = srgb_to_linear(x)
    del x
    gains = color.white_balance_gains(analysis.wb_gains, rp.wb_strength, rp.keep_warmth,
                                      rp.temperature, rp.tint)
    lin = color.apply_gains(lin, gains)
    lin = lighting.apply_exposure(lin, rp.ev)
    lin = lighting.local_tone(lin, rp.shadows, rp.highlights, protect, faces)
    if faces and mode != FACE_OFF:
        lin = lighting.face_light(lin, faces, rp.face_boost)
    lin = lighting.highlight_shoulder(lin, rp.highlights)
    x = linear_to_srgb(lin)
    del lin
    step("tone", 0.5)

    # 3. curve and colour
    x = lighting.contrast_curve(x, rp.contrast, rp.brightness)
    x = color.adjust_color(x, rp.saturation, rp.vibrance, rp.green, params.grade)
    step("color", 0.65)

    # 4. detail
    x = quality.clarity(x, rp.clarity, protect)
    # coring threshold follows the noise level AFTER brightening (denoised by ~nr)
    eff_noise = analysis.noise_sigma * analysis.auto.get("noise_gain", 1.0) * max(0.35, 1.0 - 0.55 * rp.nr)
    x = quality.sharpen(x, rp.sharpen, protect, eff_noise)
    step("detail", 0.8)

    # 5. beauty (only where faces were found / marked)
    if params.beauty_enabled and mode != FACE_STRICT:
        if faces:
            x = beauty.retouch(x, faces, rp.beauty, rp.smoothing)
        else:
            notes.append("No faces detected - beauty retouch skipped (identity safety).")
    elif params.beauty_enabled and mode == FACE_STRICT:
        notes.append("Strict face protection: beauty retouch is disabled to keep face pixels identical.")
    step("beauty", 0.9)

    # 6. strict protection: original face pixels, exactly
    if mode == FACE_STRICT and masks is not None:
        m = masks.protect[:, :, None]
        x = x * (1.0 - m) + original * m
        x[masks.core] = original[masks.core]
    step("faces", 1.0)
    return ProcessResult(image=np.clip(x, 0, 1).astype(np.float32), analysis=analysis,
                         faces=faces, notes=notes, timings=timings)


def full_process(img: np.ndarray, params: EditParams, faces: list[FaceBox], is_jpeg=False,
                 is_raw=False, export_factor: int = 1, session_warmth: float | None = None,
                 analysis: Analysis | None = None, max_megapixels: float = 120.0,
                 progress=None) -> ProcessResult:
    """Analyse + enhance + optional upscale. Returns uint8 BGR in result.image."""
    from .image_io import to_uint8
    if analysis is None:
        analysis = analyze(img, faces, is_jpeg=is_jpeg, is_raw=is_raw)
    res = enhance(img, analysis, params, faces, session_warmth,
                  progress=(lambda f: progress(f * 0.7)) if progress else None)
    out = to_uint8(res.image)
    res.image = None  # free float buffer early
    factor = int(export_factor)
    if factor > 1:
        h, w = out.shape[:2]
        mp = w * h * factor * factor / 1e6
        while factor > 1 and mp > max_megapixels:
            factor //= 2
            mp = w * h * factor * factor / 1e6
            res.notes.append(f"Output would exceed {max_megapixels:.0f} MP; reduced enlargement to x{factor} "
                             f"to stay within memory limits.")
        if factor > 1:
            out, n = do_upscale(out, factor, params.upscale_mode, params.upscale_strength / 100, faces,
                                protect_faces=params.face_mode != FACE_OFF,
                                progress=(lambda f: progress(0.7 + 0.3 * f)) if progress else None)
            res.notes.extend(n)
    res.image = out
    if progress:
        progress(1.0)
    return res
