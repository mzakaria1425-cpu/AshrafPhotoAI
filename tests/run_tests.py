"""Automated quality-control tests for Ashraf Photo AI.

Run:  python tests/run_tests.py          (after python tests/make_test_images.py)
Writes TEST_REPORT.md and tests/report/contact_sheet.jpg
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ashraf_photo_ai.core.analysis import analyze                       # noqa: E402
from ashraf_photo_ai.core.batch import BatchProcessor                    # noqa: E402
from ashraf_photo_ai.core.config import (FACE_STANDARD, FACE_STRICT, EditParams,  # noqa: E402
                                         ExportSettings, apply_preset)
from ashraf_photo_ai.core.faces import build_masks, detect_faces, detector_name  # noqa: E402
from ashraf_photo_ai.core.filters import estimate_noise_sigma, luminance  # noqa: E402
from ashraf_photo_ai.core.image_io import load_image, to_uint8           # noqa: E402
from ashraf_photo_ai.core.pipeline import full_process                   # noqa: E402
from ashraf_photo_ai.core.upscale import upscale                         # noqa: E402

GEN = ROOT / "tests" / "generated"
BIG = ROOT / "tests" / "generated_big"
REPORT_DIR = ROOT / "tests" / "report"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = ""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  -- {detail}" if detail else ""), flush=True)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ssim_struct(a: np.ndarray, b: np.ndarray) -> float:
    """Structural similarity of two gray crops after removing brightness/contrast differences
    (histogram matching + normalisation), so tone changes do not count - only changes in
    shape/structure do."""
    from skimage.exposure import match_histograms
    from skimage.metrics import structural_similarity
    b = match_histograms(b, a)          # remove any monotonic brightness/contrast curve
    a = (a - a.mean()) / (a.std() + 1e-6)
    b = (b - b.mean()) / (b.std() + 1e-6)
    return float(structural_similarity(a, b, data_range=float(max(a.max(), b.max()) - min(a.min(), b.min()))))


# ------------------------------------------------------------------------------------------
def test_formats():
    for name, exp in [("indoor_warm_portrait.jpg", (512, 512)), ("portrait_png.png", (512, 512)),
                      ("portrait_tiff8.tif", (512, 512)), ("portrait_tiff16.tif", (512, 512))]:
        L = load_image(GEN / name)
        check(f"Load {name}", L.size == exp and L.image.dtype == np.float32,
              f"size={L.size} depth={L.bit_depth}-bit")
    L = load_image(GEN / "rotated_exif6.jpg")
    ref = load_image(GEN / "indoor_warm_portrait.jpg")
    diff = np.abs(L.image - ref.image).mean()
    check("EXIF orientation applied (rotated JPEG comes out upright)", diff < 0.03, f"mean diff {diff:.4f}")
    nef = GEN / "nikon_raw.NEF"
    if nef.exists():
        t = time.time()
        L = load_image(nef)
        check("Load Nikon NEF (RAW)", L.is_raw and min(L.size) > 2000,
              f"size={L.size}, {time.time() - t:.1f}s, EXIF {'found' if L.exif else 'not found'}")


def test_faces():
    expect = {"indoor_warm_portrait.jpg": 1, "portrait_png.png": 1, "group_six_faces.jpg": 6,
              "wedding_white_dress.jpg": 1, "flash_portrait.jpg": 1, "night_dark_noisy.jpg": 1}
    for name, n in expect.items():
        img = load_image(GEN / name).image
        f = detect_faces(img)
        # a missed face is not fatal (manual correction exists) - but we report it honestly
        check(f"Face detection: {name}", len(f) >= n,
              f"expected {n}, found {len(f)} ({detector_name()})")


def test_strict_protection():
    for name in ["indoor_warm_portrait.jpg", "group_six_faces.jpg", "wedding_white_dress.jpg",
                 "night_dark_noisy.jpg", "flash_portrait.jpg"]:
        L = load_image(GEN / name)
        faces = detect_faces(L.image)
        if not faces:
            check(f"Strict protection {name}", False, "no face detected to protect")
            continue
        params = apply_preset(EditParams(), "Bright & Vibrant").copy(face_mode=FACE_STRICT)
        res = full_process(L.image, params, faces, is_jpeg=True)
        orig = to_uint8(L.image)
        core = build_masks(orig.shape, faces).core
        # round-trip through a PNG file to prove the SAVED file keeps the pixels
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "o.png"
            cv2.imwrite(str(p), res.image)
            saved = cv2.imread(str(p))
        same = int((saved[core] == orig[core]).all(axis=-1).sum())
        total = int(core.sum())
        outside = float(np.abs(saved[~core].astype(int) - orig[~core].astype(int)).mean())
        check(f"Strict protection: face pixels identical ({name})", same == total,
              f"{same}/{total} protected pixels identical; rest of photo changed by {outside:.1f} levels on average")


def test_standard_identity():
    """Standard mode changes tone but must keep facial structure (eyes/nose/mouth geometry)."""
    for name in ["indoor_warm_portrait.jpg", "portrait_png.png", "group_six_faces.jpg", "flash_portrait.jpg"]:
        L = load_image(GEN / name)
        faces = detect_faces(L.image)
        params = apply_preset(EditParams(), "Luxury Wedding").copy(face_mode=FACE_STANDARD,
                                                                   beauty_strength=60, skin_smoothing=60)
        res = full_process(L.image, params, faces, is_jpeg=True)
        o, e = luminance(L.image), luminance(res.image.astype(np.float32) / 255)
        h, w = o.shape
        scores = []
        for f in faces:
            x, y, fw, fh = f.to_px(w, h)
            # the identity-defining zones: eyes+brows band, nose, mouth
            for (ax0, ay0, ax1, ay1) in ((0.1, 0.2, 0.9, 0.5), (0.38, 0.42, 0.62, 0.7), (0.26, 0.68, 0.74, 0.88)):
                ys, ye = y + int(fh * ay0), y + int(fh * ay1)
                xs, xe = x + int(fw * ax0), x + int(fw * ax1)
                if ye - ys > 12 and xe - xs > 12:
                    scores.append(ssim_struct(o[ys:ye, xs:xe], e[ys:ye, xs:xe]))
        worst = min(scores) if scores else 0
        check(f"Identity preserved, standard mode + beauty 60% ({name})", worst > 0.95,
              f"structural similarity of eyes / nose / mouth: min {worst:.3f} over {len(faces)} face(s) "
              f"(1.0 = identical structure; tone changes are not counted)")


def test_identity_metric_control():
    """Control: prove the identity metric really catches reshaping (a subtle 'liquify' warp)."""
    L = load_image(GEN / "indoor_warm_portrait.jpg")
    f = detect_faces(L.image)[0]
    o = luminance(L.image)
    h, w = o.shape
    x, y, fw, fh = f.to_px(w, h)
    cx, cy = x + fw / 2, y + fh * 0.42
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    k = 0.05 * np.exp(-(r / (fw * 0.35)) ** 2)          # 5% local enlargement of the eye area
    warped = cv2.remap(o, (cx + (xx - cx) * (1 - k)).astype(np.float32),
                       (cy + (yy - cy) * (1 - k)).astype(np.float32), cv2.INTER_LINEAR)
    s = ssim_struct(o[y + int(fh * 0.2):y + int(fh * 0.5), x + int(fw * 0.1):x + int(fw * 0.9)],
                    warped[y + int(fh * 0.2):y + int(fh * 0.5), x + int(fw * 0.1):x + int(fw * 0.9)])
    check("Control: identity metric detects a subtle 5% eye-area warp", s < 0.95,
          f"score for warped face {s:.3f} (below the 0.95 pass line, so reshaping would be caught)")


def test_scenarios(sheet_rows):
    params = apply_preset(EditParams(), "Natural Professional")
    evs = {}
    for name in ["wedding_white_dress.jpg", "group_six_faces.jpg", "night_dark_noisy.jpg", "flash_portrait.jpg",
                 "outdoor_daylight.jpg", "indoor_warm_portrait.jpg", "nikon_raw.NEF"]:
        p = GEN / name
        if not p.exists():
            continue
        L = load_image(p)
        faces = detect_faces(L.image)
        t = time.time()
        res = full_process(L.image, params, faces, is_jpeg=L.is_jpeg, is_raw=L.is_raw)
        dt = time.time() - t
        a = res.analysis
        evs[name] = a.auto["ev"]
        out = res.image.astype(np.float32) / 255
        Yo, Ye = luminance(L.image), luminance(out)
        info = f"scenes={a.scenes}, auto EV {a.auto['ev']:+.2f}, faces {len(faces)}, {dt:.1f}s"
        if name.startswith("night"):
            n0 = estimate_noise_sigma(Yo) * 255
            n1 = estimate_noise_sigma(Ye) * 255
            gain = Ye.mean() / max(Yo.mean(), 1e-3)
            check("Night photo: brighter with noise controlled", Ye.mean() > Yo.mean() * 1.4 and n1 < n0 * gain,
                  f"{info}; brightness {Yo.mean():.2f}->{Ye.mean():.2f} (x{gain:.1f}), noise {n0:.1f}->{n1:.1f} "
                  f"(would be ~{n0 * gain:.1f} without noise reduction)")
        elif name.startswith("wedding"):
            mask = np.load(GEN / "wedding_white_dress_mask.npy")
            clip0 = float((L.image.max(axis=2)[mask] > 0.985).mean())
            clip1 = float((out.max(axis=2)[mask] > 0.985).mean())
            tex0, tex1 = float(Yo[mask].std()), float(Ye[mask].std())
            white0, white1 = float(Yo[mask].mean()), float(Ye[mask].mean())
            check("White dress: stays white, highlights protected, fabric detail kept",
                  clip1 <= clip0 + 0.01 and tex1 > tex0 * 0.6 and white1 > 0.85 and white1 > white0 - 0.07,
                  f"{info}; dress brightness {white0:.2f}->{white1:.2f} (must stay white), clipped dress pixels "
                  f"{clip0:.1%}->{clip1:.1%}, fabric texture {tex0:.3f}->{tex1:.3f}")
        elif name.startswith("flash"):
            faces_m = build_masks(L.image.shape, faces).core if faces else np.zeros(Yo.shape, bool)
            bg0, bg1 = float(np.median(Yo[~faces_m])), float(np.median(Ye[~faces_m]))
            fclip = float((out.max(axis=2)[faces_m] > 0.985).mean()) if faces else 0
            fclip0 = float((L.image.max(axis=2)[faces_m] > 0.985).mean()) if faces else 0
            check("Flash photo: faces not blown out (no worse than original), dark background recovered",
                  fclip <= fclip0 + 0.002 and bg1 > bg0,
                  f"{info}; background median {bg0:.2f}->{bg1:.2f}, clipped face pixels {fclip0:.1%} (original) -> {fclip:.1%}")
        else:
            check(f"Scenario processed: {name}", out.shape[:2] == L.image.shape[:2], info)
        sheet_rows.append((name, to_uint8(L.image), res.image, faces))
    spread = max(evs.values()) - min(evs.values())
    check("Per-photo adjustment (not one setting for all)", spread > 0.8,
          "auto exposure per photo: " + ", ".join(f"{k.split('.')[0]} {v:+.2f}" for k, v in evs.items()))


def test_upscale():
    L = load_image(GEN / "indoor_warm_portrait.jpg")
    faces = detect_faces(L.image)
    u8 = to_uint8(L.image)
    for factor in (2, 4):
        for mode in ("conservative", "ai"):
            t = time.time()
            up, notes = upscale(u8, factor, mode, 0.8, faces)
            lanczos = cv2.resize(u8, (u8.shape[1] * factor, u8.shape[0] * factor), interpolation=cv2.INTER_LANCZOS4)
            core = build_masks(up.shape, faces).core
            same = float((up[core] == lanczos[core]).all(axis=-1).mean())
            check(f"Upscale x{factor} {mode}: size correct, faces not AI-reconstructed",
                  up.shape[:2] == (u8.shape[0] * factor, u8.shape[1] * factor) and same == 1.0,
                  f"{up.shape[1]}x{up.shape[0]} in {time.time() - t:.1f}s; face pixels = plain Lanczos interpolation: {same:.0%}; {' '.join(notes)}")


def test_batch_and_originals():
    work = Path(tempfile.mkdtemp(prefix="apai_batch_"))
    src = work / "session"
    shutil.copytree(GEN, src)
    (src / "wedding_white_dress_mask.npy").unlink()
    files = sorted(p for p in src.iterdir() if p.is_file())
    before = {p.name: (sha(p), p.stat().st_mtime) for p in files}
    exp = ExportSettings(fmt="jpeg", jpeg_quality=95, preserve_exif=True)
    proc = BatchProcessor(files, apply_preset(EditParams(), "Luxury Wedding"), exp, session_consistency=True)
    st = proc.run()
    after = {p.name: (sha(p), p.stat().st_mtime) for p in files}
    check("Originals untouched after batch (SHA-256 + modified time)", before == after,
          f"{len(files)} originals verified byte-for-byte")
    enh = src / "Enhanced"
    outs = sorted(p.name for p in enh.iterdir())
    check("Batch outputs in 'Enhanced' with original names", st.done == len(files) and st.failed == 0 and
          all((enh / (Path(n).stem + ".jpg")).exists() or any(o.startswith(Path(n).stem) for o in outs) for n in before),
          f"{st.done} done, {st.failed} failed, {st.elapsed:.1f}s total, avg {st.avg_seconds:.1f}s/photo")
    with Image.open(enh / "wedding_white_dress.jpg") as im:
        make = im.getexif().get(0x010F)
    check("EXIF metadata preserved in output", make == "NIKON CORPORATION", f"Make tag in output: {make!r}")
    nef_out = [o for o in outs if o.startswith("nikon_raw")]
    check("RAW -> JPEG export", len(nef_out) == 1, ", ".join(nef_out))
    # second run must not overwrite previous results by default
    proc2 = BatchProcessor(files[:1], EditParams(), exp, session_consistency=False)
    st2 = proc2.run()
    check("Second run does not overwrite previous results", Path(st2.outputs[0]).name.endswith("_2.jpg"),
          Path(st2.outputs[0]).name)
    shutil.rmtree(work, ignore_errors=True)


def test_pause_cancel():
    work = Path(tempfile.mkdtemp(prefix="apai_pc_"))
    files = []
    for i in range(6):
        p = work / f"p{i}.jpg"
        shutil.copy(GEN / "indoor_warm_portrait.jpg", p)
        files.append(p)
    proc = BatchProcessor(files, EditParams(), ExportSettings(), session_consistency=False)
    th = threading.Thread(target=proc.run)
    proc.pause()
    th.start()
    time.sleep(1.0)
    paused_ok = proc.stats.done == 0
    proc.resume()
    while proc.stats.done < 2 and th.is_alive():
        time.sleep(0.05)
    proc.cancel()
    th.join(30)
    check("Pause / resume / cancel", paused_ok and not th.is_alive() and 2 <= proc.stats.done < 6,
          f"paused: no progress for 1s; cancelled after {proc.stats.done}/6 photos")
    shutil.rmtree(work, ignore_errors=True)


MEM_SCRIPT = r"""
import sys, resource, time, json
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from ashraf_photo_ai.core.batch import BatchProcessor
from ashraf_photo_ai.core.config import EditParams, ExportSettings
files = sorted(Path(sys.argv[2]).glob('*.jpg'))
res = int(sys.argv[3])
peaks = []
current = []
import gc, os
def done(*a):
    gc.collect()
    peaks.append(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    with open('/proc/self/statm') as f:
        current.append(int(f.read().split()[1]) * os.sysconf('SC_PAGE_SIZE') / 1e6)
t = time.time()
p = BatchProcessor(files, EditParams(), ExportSettings(resolution=res, output_root=sys.argv[4]),
                   session_consistency=True, on_file_done=done)
st = p.run()
print(json.dumps(dict(done=st.done, failed=st.failed, seconds=time.time()-t, peaks=peaks, current=current, notes=st.notes)))
"""


def test_memory():
    out = Path(tempfile.mkdtemp(prefix="apai_mem_"))
    for res in (1, 2):
        r = subprocess.run([sys.executable, "-c", MEM_SCRIPT, str(ROOT), str(BIG), str(res), str(out)],
                           capture_output=True, text=True, timeout=1800)
        try:
            d = json.loads(r.stdout.strip().splitlines()[-1])
        except Exception:
            check(f"24 MP batch at x{res}", False, r.stderr[-500:])
            continue
        peak = max(d["peaks"]) if d["peaks"] else 0
        cur = d.get("current", [])
        grow = cur[-1] - cur[0] if len(cur) > 1 else 0
        check(f"Memory: three 24 MP photos, export x{res}", d["done"] == 3 and peak < 6000 and grow < 300,
              f"peak RAM {peak:.0f} MB (budget for an 8 GB PC: < 6000 MB), memory after each photo "
              f"{', '.join(f'{c:.0f}' for c in cur)} MB (growth {grow:+.0f} MB = no leak), "
              f"(no leak), {d['seconds'] / 3:.1f}s per photo on this test machine")
    shutil.rmtree(out, ignore_errors=True)


def contact_sheet(rows):
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    tiles = []
    for name, a, b, faces in rows:
        h = 300
        def fit(img):
            s = h / img.shape[0]
            return cv2.resize(img, (int(img.shape[1] * s), h), interpolation=cv2.INTER_AREA)
        A, B = fit(a), fit(b)
        for f in faces:
            x, y, fw, fh = f.to_px(A.shape[1], A.shape[0])
            cv2.rectangle(A, (x, y), (x + fw, y + fh), (80, 200, 80), 2)
        pair = np.hstack([A, np.full((h, 6, 3), 30, np.uint8), B])
        bar = np.full((28, pair.shape[1], 3), 24, np.uint8)
        cv2.putText(bar, f"{name}   (left: original + detected faces, right: enhanced)", (8, 19),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 230, 230), 1, cv2.LINE_AA)
        tiles.append(np.vstack([bar, pair]))
    W = max(t.shape[1] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, 8, 0, W - t.shape[1], cv2.BORDER_CONSTANT, value=(24, 24, 24)) for t in tiles]
    cv2.imwrite(str(REPORT_DIR / "contact_sheet.jpg"), np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 88])


def write_report(seconds: float):
    passed = sum(1 for r in results if r[1])
    lines = ["# Ashraf Photo AI – Test Report / تقرير الاختبار", "",
             f"Date: {time.strftime('%Y-%m-%d %H:%M')}  ·  Python {sys.version.split()[0]}  ·  "
             f"OpenCV {cv2.__version__}  ·  Face detector: {detector_name()}  ·  CPU: {os.cpu_count()} cores",
             "", f"**Result: {passed} / {len(results)} checks passed** (total test time {seconds:.0f}s)", "",
             "| # | Check | Result | Details |", "|---|---|---|---|"]
    for i, (n, ok, d) in enumerate(results, 1):
        lines.append(f"| {i} | {n} | {'✅ PASS' if ok else '❌ FAIL'} | {d.replace('|', '/')} |")
    lines += ["", "Visual before/after sheet: `tests/report/contact_sheet.jpg`", ""]
    (ROOT / "tests" / "report" / "results.md").write_text("\n".join(lines), encoding="utf-8")
    return passed


def main():
    if not GEN.exists():
        subprocess.run([sys.executable, str(ROOT / "tests" / "make_test_images.py")], check=True)
    t0 = time.time()
    rows = []
    test_formats()
    test_faces()
    test_strict_protection()
    test_standard_identity()
    test_identity_metric_control()
    test_scenarios(rows)
    test_upscale()
    test_batch_and_originals()
    test_pause_cancel()
    if "--quick" not in sys.argv:
        test_memory()
    contact_sheet(rows)
    passed = write_report(time.time() - t0)
    print(f"\n{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
