"""Loading and saving photos. Originals are only ever opened for reading.

Internally images are float32 BGR arrays in [0, 1] (display-referred sRGB).
Unicode (e.g. Arabic) file names are supported on Windows because files are read
with numpy/Pillow instead of cv2.imread.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .config import RAW_EXTENSIONS, SUPPORTED_EXTENSIONS

try:
    import rawpy  # type: ignore
    HAVE_RAWPY = True
except Exception:  # pragma: no cover
    HAVE_RAWPY = False

ORIENTATION_TAG = 0x0112


@dataclass
class LoadedImage:
    path: Path
    image: np.ndarray                 # float32 BGR 0..1, EXIF orientation already applied
    exif: bytes | None = None         # EXIF block with orientation reset to 1
    icc_profile: bytes | None = None
    is_raw: bool = False
    is_jpeg: bool = False
    bit_depth: int = 8
    notes: list[str] = field(default_factory=list)

    @property
    def size(self) -> tuple[int, int]:
        h, w = self.image.shape[:2]
        return w, h


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def is_raw(path: str | Path) -> bool:
    return Path(path).suffix.lower() in RAW_EXTENSIONS


def _apply_orientation(img: np.ndarray, orientation: int) -> np.ndarray:
    if orientation == 2:
        return cv2.flip(img, 1)
    if orientation == 3:
        return cv2.rotate(img, cv2.ROTATE_180)
    if orientation == 4:
        return cv2.flip(img, 0)
    if orientation == 5:
        return cv2.flip(cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE), 1)
    if orientation == 6:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if orientation == 7:
        return cv2.flip(cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE), 1)
    if orientation == 8:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return img


def _read_exif(data: bytes) -> tuple[int, bytes | None, bytes | None]:
    """Return (orientation, exif bytes with orientation=1, icc profile)."""
    try:
        with Image.open(io.BytesIO(data)) as pil:
            exif = pil.getexif()
            orientation = int(exif.get(ORIENTATION_TAG, 1) or 1)
            icc = pil.info.get("icc_profile")
            exif_bytes = None
            if len(exif):
                exif[ORIENTATION_TAG] = 1
                exif_bytes = exif.tobytes()
            return orientation, exif_bytes, icc
    except Exception:
        return 1, None, None


def _to_float_bgr(img: np.ndarray) -> tuple[np.ndarray, int]:
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    if img.dtype == np.uint16:
        return img.astype(np.float32) * (1.0 / 65535.0), 16
    if img.dtype == np.uint8:
        return img.astype(np.float32) * (1.0 / 255.0), 8
    if img.dtype in (np.float32, np.float64):
        return np.clip(img.astype(np.float32), 0, 1), 32
    raise ValueError(f"Unsupported pixel type {img.dtype}")


def load_image(path: str | Path, half_size_raw: bool = False) -> LoadedImage:
    """Load any supported photo. Raises an exception with a clear message on failure."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {ext}")

    if ext in RAW_EXTENSIONS:
        return _load_raw(path, half_size_raw)

    data = path.read_bytes()   # read-only access to the original
    buf = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED | cv2.IMREAD_IGNORE_ORIENTATION)
    if img is None:
        # Fallback to Pillow (e.g. unusual TIFF compressions)
        with Image.open(io.BytesIO(data)) as pil:
            pil = pil.convert("RGB")
            img = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)
    orientation, exif_bytes, icc = _read_exif(data)
    fimg, depth = _to_float_bgr(img)
    fimg = _apply_orientation(fimg, orientation)
    return LoadedImage(path=path, image=np.ascontiguousarray(fimg), exif=exif_bytes,
                       icc_profile=icc, is_raw=False, is_jpeg=ext in (".jpg", ".jpeg"),
                       bit_depth=depth)


def _load_raw(path: Path, half_size: bool) -> LoadedImage:
    if not HAVE_RAWPY:
        raise RuntimeError("RAW support needs the 'rawpy' package (pip install rawpy).")
    notes = []
    with rawpy.imread(str(path)) as raw:
        rgb = raw.postprocess(use_camera_wb=True, no_auto_bright=True, output_bps=16,
                              half_size=half_size, user_flip=None,
                              highlight_mode=rawpy.HighlightMode.Blend)
    img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR).astype(np.float32) * (1.0 / 65535.0)
    # LibRaw output without auto-bright tends to be dark; the auto exposure step corrects it.
    exif_bytes = None
    try:
        with Image.open(path) as pil:   # many RAW files are TIFF-based; Pillow can read their EXIF
            exif = pil.getexif()
            if len(exif):
                exif[ORIENTATION_TAG] = 1
                exif_bytes = exif.tobytes()
    except Exception:
        notes.append("EXIF could not be read from this RAW file; it will not be copied.")
    return LoadedImage(path=path, image=img, exif=exif_bytes, is_raw=True, bit_depth=16, notes=notes)


def load_thumbnail(path: str | Path, max_side: int = 512) -> np.ndarray:
    """Fast, small preview (float BGR). Uses the embedded JPEG for RAW files when possible."""
    path = Path(path)
    if is_raw(path) and HAVE_RAWPY:
        try:
            with rawpy.imread(str(path)) as raw:
                thumb = raw.extract_thumb()
            if thumb.format == rawpy.ThumbFormat.JPEG:
                arr = cv2.imdecode(np.frombuffer(thumb.data, np.uint8), cv2.IMREAD_COLOR)
                if arr is not None:
                    return resize_max(_to_float_bgr(arr)[0], max_side)
        except Exception:
            pass
        return resize_max(load_image(path, half_size_raw=True).image, max_side)
    if path.suffix.lower() in (".jpg", ".jpeg"):
        try:
            with Image.open(path) as pil:
                pil.draft("RGB", (max_side, max_side))
                from PIL import ImageOps
                pil = ImageOps.exif_transpose(pil).convert("RGB")
                pil.thumbnail((max_side, max_side))
                return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR).astype(np.float32) / 255.0
        except Exception:
            pass
    return resize_max(load_image(path).image, max_side)


def resize_max(img: np.ndarray, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    s = max(h, w)
    if s <= max_side:
        return img
    f = max_side / s
    return cv2.resize(img, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)


def to_uint8(img: np.ndarray) -> np.ndarray:
    return np.clip(img * 255.0 + 0.5, 0, 255).astype(np.uint8)


JPEG_EXIF_LIMIT = 65000
_KEEP_MAIN = {0x010F, 0x0110, 0x0112, 0x0131, 0x0132, 0x013B, 0x8298, 0x8769, 0x8825, 0x011A, 0x011B, 0x0128}


def shrink_exif(exif_bytes: bytes) -> bytes | None:
    """JPEG can only hold ~64 KB of EXIF. Camera RAW files often carry much more (maker notes,
    embedded previews). Keep the useful photographic data (camera, lens, exposure, date, GPS)."""
    try:
        e = Image.Exif()
        e.load(exif_bytes)
        sub = e.get_ifd(0x8769)
        for tag in (0x927C, 0x9286, 0xA005):        # MakerNote, UserComment, Interop pointer
            sub.pop(tag, None)
        for tag in list(e.keys()):
            if tag not in _KEEP_MAIN:
                del e[tag]
        data = e.tobytes()
        if len(data) <= JPEG_EXIF_LIMIT:
            return data
        e2 = Image.Exif()
        for tag in (0x010F, 0x0110, 0x0132, 0x013B, 0x8298):
            if tag in e:
                e2[tag] = e[tag]
        return e2.tobytes()
    except Exception:
        return None


def save_image(img_u8_bgr: np.ndarray, out_path: str | Path, fmt: str = "jpeg", quality: int = 95,
               exif: bytes | None = None, icc_profile: bytes | None = None) -> Path:
    """Save an 8-bit BGR image. Never writes to an existing original (caller guarantees path)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil = Image.fromarray(cv2.cvtColor(img_u8_bgr, cv2.COLOR_BGR2RGB))
    kwargs: dict = {}
    if icc_profile:
        kwargs["icc_profile"] = icc_profile
    if exif:
        if fmt != "png" and len(exif) > JPEG_EXIF_LIMIT:
            exif = shrink_exif(exif)
        if exif:
            kwargs["exif"] = exif
    big = img_u8_bgr.shape[0] * img_u8_bgr.shape[1] > 60e6
    if fmt == "png":
        pil.save(out_path, format="PNG", optimize=False, compress_level=6, **kwargs)
    else:
        q = int(min(100, max(80, quality)))
        pil.save(out_path, format="JPEG", quality=q, subsampling=0 if q >= 90 else 2,
                 optimize=not big, **kwargs)
    return out_path
