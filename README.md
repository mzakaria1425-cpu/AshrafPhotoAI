# Ashraf Photo AI – Professional Photography Enhancer

برنامج سطح مكتب لنظام Windows 11 لتحسين صور الأعراس والمناسبات والبورتريه تلقائياً، **مع الحفاظ التام على ملامح الوجوه**.
يعمل بدون إنترنت، على المعالج فقط، ولا يستخدم أي خدمات مدفوعة.

![الواجهة](docs/screenshots/3_edit.png)

| الملف | المحتوى |
|---|---|
| [INSTALL_AR.md](INSTALL_AR.md) | التثبيت وبناء ملف exe |
| [USER_GUIDE_AR.md](USER_GUIDE_AR.md) | دليل المستخدم |
| [TEST_REPORT.md](TEST_REPORT.md) | تقرير الاختبار والقيود |

## ⬇️ التنزيل
**[اضغط هنا لتنزيل البرنامج (ZIP)](https://github.com/mzakaria1425-cpu/AshrafPhotoAI/archive/refs/heads/main.zip)**
أو من زر **Code ← Download ZIP** في أعلى هذه الصفحة. بعد التنزيل: زر الفأرة الأيمن على الملف ← **Extract All**.

## التشغيل السريع على Windows
1. ثبّت Python 3.12 (64-bit) مع اختيار "Add python.exe to PATH".
2. اضغط مرتين على `run_windows.bat` لتشغيل البرنامج، أو على `build_windows.bat` لبناء `AshrafPhotoAI.exe`.

## هيكل المشروع
```
main.py                       نقطة التشغيل (و --selftest)
ashraf_photo_ai/core/         محرك المعالجة (بدون واجهة، قابل للاختبار)
  config.py                   الإعدادات، الأشرطة، الإعدادات المسبقة
  image_io.py                 القراءة/الحفظ: JPEG, PNG, TIFF, RAW، وبيانات EXIF
  analysis.py                 تحليل كل صورة + تصنيف المشهد + التصحيح التلقائي
  faces.py                    كشف الوجوه + أقنعة الحماية + مناطق الملامح
  lighting.py / color.py      الإضاءة، الظلال، الإضاءات العالية، التوازن الأبيض، الألوان
  quality.py                  تقليل التشويش، إزالة تكتلات JPEG، الوضوح، الحدة
  beauty.py                   تنعيم البشرة (فصل الترددات، يستثني الملامح)
  upscale.py                  تكبير 2X/4X: Lanczos أو FSRCNN لغير الوجوه، على شرائح
  pipeline.py                 تسلسل المعالجة الكامل
  batch.py / history.py       المعالجة الجماعية والسجل
ashraf_photo_ai/ui/           واجهة PySide6 بالعربية (من اليمين لليسار)
models/                       نماذج FSRCNN/ESPCN وملفات Haar (يمكن إضافة YuNet)
tests/                        توليد صور الاختبار + 42 اختباراً تلقائياً
```

## English summary
Offline, CPU-only PySide6 desktop app (Windows 11) for batch enhancement of wedding, event and portrait photos
(JPEG/PNG/TIFF/NEF and other RAW formats). It adapts exposure, white balance, highlights/shadows, noise
reduction and sharpening to each image. Optional subtle skin retouching never alters facial geometry.
Strict mode keeps face pixels bit-identical. 2x/4x upscaling uses Lanczos, or FSRCNN on non-face areas only.
Originals are never modified, and results go to an `Enhanced` folder. See TEST_REPORT.md (42/42 checks) for results and limitations.
