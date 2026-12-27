"""Builds the scenario test set from real face photos (OpenCV/scikit-image samples) plus a
real Nikon NEF. Scenarios that need conditions we have no real photo for (night, flash,
white dress, group) are SIMULATED from the real photos - the report says so."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "samples"
OUT = HERE / "generated"
rng = np.random.default_rng(7)


def imread(p):
    return cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)


def save_jpeg(img, path, exif_make=True, orientation=None, q=92):
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    exif = Image.Exif()
    if exif_make:
        exif[0x010F] = "NIKON CORPORATION"   # Make
        exif[0x0110] = "NIKON D750"          # Model
        exif[0x0132] = "2026:05:01 18:30:00"
    if orientation:
        exif[0x0112] = orientation
    pil.save(path, "JPEG", quality=q, exif=exif.tobytes())


def add_noise(img, sigma):
    n = rng.normal(0, sigma, img.shape)
    return np.clip(img.astype(np.float32) + n, 0, 255).astype(np.uint8)


def main():
    OUT.mkdir(exist_ok=True)
    lena = imread(SAMPLES / "lena.jpg")
    astro = imread(SAMPLES / "astronaut.png")
    messi = imread(SAMPLES / "messi5.jpg")

    # 1. wedding portrait with a bright white dress (simulated dress below a real portrait)
    portrait = cv2.resize(astro, (1200, 1200), interpolation=cv2.INTER_CUBIC)
    h, w = portrait.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dress = ((yy > h * 0.62) & (np.abs(xx - w / 2) < (yy - h * 0.45) * 0.9))
    folds = (np.sin(xx / 9.0 + np.sin(yy / 40.0) * 3) * 9 + rng.normal(0, 2, (h, w))).astype(np.float32)
    white = np.clip(244 + folds, 0, 255)
    for c, tint in enumerate((0.99, 1.0, 1.0)):
        ch = portrait[..., c].astype(np.float32)
        ch[dress] = white[dress] * tint
        portrait[..., c] = np.clip(ch, 0, 255).astype(np.uint8)
    save_jpeg(portrait, OUT / "wedding_white_dress.jpg")
    np.save(OUT / "wedding_white_dress_mask.npy", dress)

    # 2. group photo: 6 real faces on one canvas (2400 x 1600)
    canvas = np.full((1600, 2400, 3), (70, 95, 120), np.uint8)
    canvas = add_noise(canvas, 4)
    crops = [lena[150:450, 170:420], astro[20:260, 120:330], lena[150:450, 170:420],
             astro[20:260, 120:330], lena[150:450, 170:420], astro[20:260, 120:330]]
    positions = [(150, 300), (800, 260), (1450, 320), (300, 900), (1000, 950), (1700, 880)]
    for crop, (x, y) in zip(crops, positions):
        c = cv2.resize(crop, (int(crop.shape[1] * 1.4), int(crop.shape[0] * 1.4)), interpolation=cv2.INTER_CUBIC)
        canvas[y:y + c.shape[0], x:x + c.shape[1]] = c
    save_jpeg(canvas, OUT / "group_six_faces.jpg")

    # 3. dark night photo: underexposed, noisy, warm street-light cast
    night = astro.astype(np.float32) / 255.0
    night = np.power(night, 2.2) * 0.12
    night[..., 2] *= 1.25
    night[..., 0] *= 0.8
    night = np.power(np.clip(night, 0, 1), 1 / 2.2) * 255
    night = cv2.resize(np.clip(night, 0, 255).astype(np.uint8), (1200, 1200), interpolation=cv2.INTER_CUBIC)
    night = add_noise(night, 5)   # sensor noise is per-pixel: add it at the final resolution
    save_jpeg(night, OUT / "night_dark_noisy.jpg")

    # 4. flash photo: bright subject, very dark surroundings
    fl = cv2.resize(lena, (1200, 1200)).astype(np.float32)
    yy, xx = np.mgrid[0:1200, 0:1200].astype(np.float32)
    d = np.sqrt(((xx - 640) / 420) ** 2 + ((yy - 560) / 520) ** 2)
    m = np.clip(1.25 - d, 0.12, 1.0)[..., None]
    fl = np.clip(fl * m * 1.15, 0, 255).astype(np.uint8)
    save_jpeg(add_noise(fl, 3), OUT / "flash_portrait.jpg")

    # 5. outdoor daylight (real photo) and indoor warm portrait (real photo)
    save_jpeg(messi, OUT / "outdoor_daylight.jpg")
    save_jpeg(lena, OUT / "indoor_warm_portrait.jpg")

    # 6. format coverage: PNG, 8-bit TIFF, 16-bit TIFF, rotated JPEG (EXIF orientation 6)
    cv2.imwrite(str(OUT / "portrait_png.png"), astro)
    cv2.imwrite(str(OUT / "portrait_tiff8.tif"), lena)
    cv2.imwrite(str(OUT / "portrait_tiff16.tif"), (lena.astype(np.uint16) * 257))
    rotated = cv2.rotate(lena, cv2.ROTATE_90_COUNTERCLOCKWISE)   # stored sideways
    save_jpeg(rotated, OUT / "rotated_exif6.jpg", orientation=6)

    # 7. Nikon RAW
    nef = SAMPLES / "nikon_test.NEF"
    if nef.exists():
        import shutil
        shutil.copy(nef, OUT / "nikon_raw.NEF")

    # 8. large 24 MP photo for the memory test (kept outside the scenario folder)
    big_dir = HERE / "generated_big"
    big_dir.mkdir(exist_ok=True)
    big = cv2.resize(astro, (6000, 4000), interpolation=cv2.INTER_CUBIC)
    for i in range(3):
        save_jpeg(add_noise(big, 4 + i), big_dir / f"big24mp_{i + 1}.jpg")
    print("test images written to", OUT)


if __name__ == "__main__":
    sys.exit(main())
