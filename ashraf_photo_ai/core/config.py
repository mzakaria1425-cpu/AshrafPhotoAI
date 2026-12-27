"""Shared settings, editing parameters and presets."""
from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

APP_NAME = "Ashraf Photo AI"
APP_VERSION = "1.0.0"
ENHANCED_DIR_NAME = "Enhanced"

RAW_EXTENSIONS = {".nef", ".nrw", ".cr2", ".cr3", ".arw", ".srf", ".sr2", ".raf", ".orf",
                  ".rw2", ".pef", ".dng", ".srw", ".x3f", ".3fr", ".iiq", ".rwl", ".kdc"}
RASTER_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
SUPPORTED_EXTENSIONS = RAW_EXTENSIONS | RASTER_EXTENSIONS


def resource_dir() -> Path:
    """Folder that holds bundled resources (works in PyInstaller builds too)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[2]


def models_dir() -> Path:
    return resource_dir() / "models"


def user_data_dir() -> Path:
    base = os.environ.get("APPDATA")
    d = Path(base) / "AshrafPhotoAI" if base else Path.home() / ".ashraf_photo_ai"
    d.mkdir(parents=True, exist_ok=True)
    return d


# Face protection modes
FACE_STANDARD = "standard"   # faces get tone/colour only + gentle skin retouch; no sharpening/AI on faces
FACE_STRICT = "strict"       # face pixels are restored from the original, bit for bit
FACE_OFF = "off"             # no protection (not recommended)

GRADE_NATURAL = "natural"
GRADE_WEDDING = "wedding"
GRADE_VIBRANT = "vibrant"


@dataclass
class EditParams:
    """User adjustments. Offsets (-100..100) are added on top of the automatic analysis;
    0 means "use the automatic value"."""
    exposure: int = 0
    brightness: int = 0
    contrast: int = 0
    highlights: int = 0
    shadows: int = 0
    temperature: int = 0
    tint: int = 0
    saturation: int = 0
    vibrance: int = 0
    sharpness: int = 0
    noise_reduction: int = 0
    clarity: int = 0
    # absolute 0..100
    beauty_strength: int = 40
    skin_smoothing: int = 35
    upscale_strength: int = 60

    auto_enhance: bool = True
    grade: str = GRADE_NATURAL
    face_mode: str = FACE_STANDARD
    beauty_enabled: bool = True
    upscale_factor: int = 1
    upscale_mode: str = "conservative"   # or "ai"

    def copy(self, **changes) -> "EditParams":
        return replace(self, **changes)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "EditParams":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


SLIDER_FIELDS = [
    # field, Arabic label, English label, min, max
    ("exposure", "التعريض", "Exposure", -100, 100),
    ("brightness", "السطوع", "Brightness", -100, 100),
    ("contrast", "التباين", "Contrast", -100, 100),
    ("highlights", "الإضاءات العالية", "Highlights", -100, 100),
    ("shadows", "الظلال", "Shadows", -100, 100),
    ("temperature", "حرارة اللون", "Temperature", -100, 100),
    ("tint", "الصبغة", "Tint", -100, 100),
    ("saturation", "التشبع", "Saturation", -100, 100),
    ("vibrance", "الحيوية", "Vibrance", -100, 100),
    ("sharpness", "الحدة", "Sharpness", -100, 100),
    ("noise_reduction", "تقليل التشويش", "Noise Reduction", -100, 100),
    ("clarity", "الوضوح", "Clarity", -100, 100),
    ("beauty_strength", "قوة التجميل", "Beauty Strength", 0, 100),
    ("skin_smoothing", "تنعيم البشرة", "Skin Smoothing", 0, 100),
    ("upscale_strength", "قوة التكبير", "Upscaling Strength", 0, 100),
]

PRESETS: dict[str, dict] = {
    "Natural Professional": dict(grade=GRADE_NATURAL, exposure=0, brightness=0, contrast=0,
                                 highlights=0, shadows=0, temperature=0, tint=0, saturation=0,
                                 vibrance=0, sharpness=0, noise_reduction=0, clarity=0,
                                 beauty_strength=35, skin_smoothing=30),
    "Luxury Wedding": dict(grade=GRADE_WEDDING, exposure=5, brightness=10, contrast=-5,
                           highlights=-25, shadows=15, temperature=8, tint=0, saturation=-5,
                           vibrance=10, sharpness=0, noise_reduction=10, clarity=-5,
                           beauty_strength=45, skin_smoothing=40),
    "Bright & Vibrant": dict(grade=GRADE_VIBRANT, exposure=10, brightness=15, contrast=15,
                             highlights=-15, shadows=20, temperature=3, tint=0, saturation=10,
                             vibrance=30, sharpness=15, noise_reduction=0, clarity=15,
                             beauty_strength=35, skin_smoothing=30),
}

PRESET_AR = {
    "Natural Professional": "طبيعي احترافي",
    "Luxury Wedding": "زفاف فاخر",
    "Bright & Vibrant": "مشرق وحيوي",
}


def apply_preset(params: EditParams, name: str) -> EditParams:
    return params.copy(**PRESETS[name])


@dataclass
class ExportSettings:
    resolution: int = 1              # 1, 2 or 4
    fmt: str = "jpeg"                # "jpeg" or "png"
    jpeg_quality: int = 95           # 80..100
    preserve_exif: bool = True
    output_root: str = ""            # empty -> "Enhanced" folder next to each source photo
    max_output_megapixels: int = 120  # memory guard for 8 GB machines
    overwrite_previous: bool = False  # overwrite earlier *enhanced* results (never originals)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "ExportSettings":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class FaceBox:
    """A face rectangle in normalised coordinates (0..1) of the oriented image."""
    x: float
    y: float
    w: float
    h: float
    score: float = 1.0
    source: str = "auto"   # "auto" or "manual"

    def to_px(self, width: int, height: int) -> tuple[int, int, int, int]:
        return (int(round(self.x * width)), int(round(self.y * height)),
                max(1, int(round(self.w * width))), max(1, int(round(self.h * height))))

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FaceOverride:
    """Manual corrections for one photo: added boxes and auto boxes the user rejected."""
    added: list[FaceBox] = field(default_factory=list)
    removed_auto: list[FaceBox] = field(default_factory=list)


def ascii_safe_path(path) -> str:
    """OpenCV's model readers cannot open paths with non-ASCII characters (e.g. Arabic folder
    names) on Windows. Return the path itself if it is plain ASCII, else a temp copy."""
    import os
    import shutil
    import tempfile
    p = str(path)
    try:
        p.encode("ascii")
        return p
    except UnicodeEncodeError:
        tmp = os.path.join(tempfile.gettempdir(), "ashraf_photo_ai_models")
        os.makedirs(tmp, exist_ok=True)
        dst = os.path.join(tmp, os.path.basename(p))
        try:
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(p):
                shutil.copyfile(p, dst)
            dst.encode("ascii")
            return dst
        except (OSError, UnicodeEncodeError):
            return p
