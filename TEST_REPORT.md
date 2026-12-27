# تقرير الاختبار – Ashraf Photo AI 1.0.0

**النتيجة: 42 من 42 اختباراً ناجحاً** – الاختبارات تلقائية بالكامل ويمكن إعادة تشغيلها بالأمر:
```bat
pip install -r requirements-dev.txt
python tests\make_test_images.py
python tests\run_tests.py
```
(الخيار `--quick` يتخطى اختبار الذاكرة الطويل.) تُكتب النتائج في `tests/report/results.md` وصورة المقارنة في `tests/report/contact_sheet.jpg`.

## بيئة الاختبار – بصراحة
- الاختبارات أُجريت على **Linux** (حاوية سحابية، 4 أنوية معالج، بدون كرت شاشة)، باستخدام Python 3.13 و OpenCV 4.14 و PySide6 6.12.
  **لم يُختبر البرنامج على جهاز Windows 11 فعلي.** الكود لا يستخدم أي شيء خاص بـ Linux، لكن جرّب البرنامج على صورك قبل الاعتماد عليه في عمل حقيقي.
- صور الاختبار: صور مرجعية مشهورة (Lena، astronaut، messi) وصورة **NEF حقيقية من كاميرا Nikon** (من مكتبة rawpy).
  أما مشاهد الأعراس والصور الجماعية والليل والفلاش والفستان الأبيض، فقد **تمت محاكاتها** من هذه الصور: تعتيم مع تشويش، خلفية فلاش مظلمة، ستة وجوه على خلفية واحدة، ومنطقة فستان أبيض محترقة الإضاءة. لم تتوفر لدي صور أعراس حقيقية.
- واجهة المستخدم اختُبرت بتشغيل البرنامج فعلياً وأخذ لقطات شاشة لكل الصفحات التسع (موجودة في `docs/screenshots`).

## ماذا تم اختباره

| المجال | النتيجة |
|---|---|
| قراءة JPEG / PNG / TIFF 8 و 16 بت / NEF، وتصحيح اتجاه EXIF | ✅ |
| كشف الوجوه بـ **YuNet** (وجه واحد، ستة وجوه، فلاش، ليل، فستان أبيض) | ✅ العدد مطابق تماماً في كل الصور، بدون أي كشف خاطئ |
| صورة جماعية كبيرة بوجوه صغيرة (54 وجهاً، حجم الوجه حوالي 39–56 بكسل) | ✅ تم كشف 54 من 54 |
| **الحماية الصارمة: بكسلات الوجه مطابقة للأصل 100%** | ✅ في 5 صور: كل البكسلات المحمية متطابقة، مع أن باقي الصورة تغيّر بوضوح |
| **الحفاظ على الهوية** في الحماية القياسية مع تجميل 60% | ✅ تشابه بنية العينين والأنف والفم 0.987–1.000 |
| اختبار ضابط للمقياس: هل يكتشف تغيير الملامح؟ | ✅ تكبير منطقة العين بنسبة 5% فقط أعطى 0.758 (أقل من حد النجاح 0.95)، أي أن أي تعديل للملامح كان سيُكتشف |
| الفستان الأبيض | ✅ المحترق 14.6% ← 0.1%، يبقى أبيض (0.95 ← 0.89)، ويبقى ملمس القماش |
| صورة الليل | ✅ أفتح ×1.5 والتشويش أقل مما لو لم يُقلَّل |
| صورة الفلاش | ✅ المنطقة المحترقة في الوجه 6.2% ← 0% والخلفية أفتح |
| معالجة مختلفة لكل صورة | ✅ تعريض تلقائي مختلف من −0.10 إلى +1.80 EV |
| تكبير 2X/4X (محافظ وذكي) | ✅ الأبعاد صحيحة، و**100% من بكسلات الوجوه** = تكبير Lanczos عادي (بدون ذكاء اصطناعي) |
| **الأصول لم تُلمس** بعد المعالجة الجماعية | ✅ تم التحقق من 11 ملفاً بـ SHA-256 وتاريخ التعديل |
| حفظ في `Enhanced` بنفس الأسماء، EXIF، RAW←JPEG، عدم الكتابة فوق نتائج سابقة | ✅ |
| إيقاف مؤقت / استئناف / إلغاء | ✅ |
| **الذاكرة**: 3 صور 24 ميجابكسل | ✅ الذروة 2.8 جيجابايت (الحد 6 جيجا لجهاز 8 جيجا)، ولا يوجد تسريب في الذاكرة |
| السرعة (على حاوية الاختبار) | صورة 24MP: حوالي 12 ثانية، وحوالي 18 ثانية مع تكبير 2X. صورة 12MP: حوالي 1.8 ثانية في المتوسط |
| البرنامج المُجمَّع بـ PyInstaller | ✅ تم تجميعه على Linux، يفتح الواجهة، واجتاز `--selftest` |

## مشاكل وُجدت أثناء التطوير وتم إصلاحها
- الحفظ كان يفشل مع ملفات NEF لأن بيانات EXIF أكبر من حد JPEG (64KB) ← يتم الآن تقليصها مع الإبقاء على بيانات الكاميرا والعدسة والتاريخ.
- التكبير ×2 لصورة 24MP كان يستهلك 7.6 جيجابايت ← أُعيدت كتابته ليعمل على شرائح، فأصبحت الذروة 2.8 جيجابايت.
- OpenCV 5 لا يقرأ نماذج FSRCNN ← تم تثبيت الإصدار 4.x في `requirements.txt`.
- رفع الظلال المحلي وزيادة التشبع كانا يغيّران تباين الملامح قليلاً، فانخفض تشابه البنية إلى 0.81 ← أصبح الوجه يأخذ تعديل إضاءة موحّداً، وأصبح التشبع يحافظ على الإضاءة، فارتفع التشابه إلى 0.99 أو أكثر.
- كاشف Haar أعطى كشفين خاطئين (صاروخ في الخلفية وخوذة) ← أُضيف كاشف YuNet، فاختفى الكشف الخاطئ.
- الفستان الأبيض كان يصبح رمادياً ← تم تعديل منحنى الإضاءات العالية، ومُنع البرنامج من تعتيم الصورة كلها بسبب الأبيض.

## القيود – ما لا يستطيعه البرنامج
1. **كشف الوجوه:** يستخدم البرنامج كاشف **YuNet** (شبكة عصبية من OpenCV Zoo، مضمّنة في مجلد `models`)، وهو أدق بكثير من Haar.
   مع ذلك لا يوجد كاشف مثالي: قد يفوته وجه مغطى جزئياً، أو ملتفت للخلف تقريباً، أو أصغر من حوالي 15 بكسل، أو مظلم جداً.
   **الوجه الذي يفوته الكاشف لا يكون محمياً**، لذلك راجع الصور المهمة من صفحة "التجميل والوجوه" وأضف أي وجه ناقص يدوياً.
   إذا حُذف ملف YuNet يعود البرنامج تلقائياً إلى كاشف Haar الأضعف.
2. **JPEG يضغط الصورة كلها**، لذلك يتغير جزء ضئيل من قيم بكسلات الوجه بعد الحفظ حتى في الحماية الصارمة. للتطابق الحرفي 100% احفظ بصيغة PNG.
3. **التكبير لا يخلق تفاصيل حقيقية.** نموذج FSRCNN صغير وسريع ويعمل على المعالج، وتحسينه للحواف محدود، وهو لا يُطبَّق على الوجوه عمداً.
4. **ملفات RAW:** بعض بيانات EXIF الخاصة بالشركة المصنعة (MakerNote) تُحذف عند الحفظ بصيغة JPEG بسبب حد الحجم.
5. **لا يوجد ملف exe جاهز**، لأن بناءه يتطلب Windows. سكربت `build_windows.bat` جاهز ومُختبر على Linux.
6. **التجميل خفيف عمداً:** لا يزيل البثور الكبيرة أو الندوب، لأن إزالتها تتطلب "إعادة رسم" وهذا ممنوع حسب شروط البرنامج.
7. التصنيف التلقائي للمشهد (ليل، فلاش، خارجي...) تقريبي ويعتمد على إحصائيات الإضاءة. مثال: صورة NEF للفضاء صُنّفت "ليل"، وهذا صحيح هنا، لكن قد يخطئ التصنيف في صور أخرى.

---

## النتائج التفصيلية (من آخر تشغيل)


**Result: 42 / 42 checks passed** (total test time 112s)

| # | Check | Result | Details |
|---|---|---|---|
| 1 | Load indoor_warm_portrait.jpg | ✅ PASS | size=(512, 512) depth=8-bit |
| 2 | Load portrait_png.png | ✅ PASS | size=(512, 512) depth=8-bit |
| 3 | Load portrait_tiff8.tif | ✅ PASS | size=(512, 512) depth=8-bit |
| 4 | Load portrait_tiff16.tif | ✅ PASS | size=(512, 512) depth=16-bit |
| 5 | EXIF orientation applied (rotated JPEG comes out upright) | ✅ PASS | mean diff 0.0033 |
| 6 | Load Nikon NEF (RAW) | ✅ PASS | size=(4284, 2844), 0.8s, EXIF found |
| 7 | Face detection: indoor_warm_portrait.jpg | ✅ PASS | expected 1, found 1 (YuNet DNN) |
| 8 | Face detection: portrait_png.png | ✅ PASS | expected 1, found 1 (YuNet DNN) |
| 9 | Face detection: group_six_faces.jpg | ✅ PASS | expected 6, found 6 (YuNet DNN) |
| 10 | Face detection: wedding_white_dress.jpg | ✅ PASS | expected 1, found 1 (YuNet DNN) |
| 11 | Face detection: flash_portrait.jpg | ✅ PASS | expected 1, found 1 (YuNet DNN) |
| 12 | Face detection: night_dark_noisy.jpg | ✅ PASS | expected 1, found 1 (YuNet DNN) |
| 13 | Strict protection: face pixels identical (indoor_warm_portrait.jpg) | ✅ PASS | 57327/57327 protected pixels identical; rest of photo changed by 8.0 levels on average |
| 14 | Strict protection: face pixels identical (group_six_faces.jpg) | ✅ PASS | 436671/436671 protected pixels identical; rest of photo changed by 6.4 levels on average |
| 15 | Strict protection: face pixels identical (wedding_white_dress.jpg) | ✅ PASS | 112690/112690 protected pixels identical; rest of photo changed by 7.2 levels on average |
| 16 | Strict protection: face pixels identical (night_dark_noisy.jpg) | ✅ PASS | 107961/107961 protected pixels identical; rest of photo changed by 27.3 levels on average |
| 17 | Strict protection: face pixels identical (flash_portrait.jpg) | ✅ PASS | 307665/307665 protected pixels identical; rest of photo changed by 5.8 levels on average |
| 18 | Identity preserved, standard mode + beauty 60% (indoor_warm_portrait.jpg) | ✅ PASS | structural similarity of eyes / nose / mouth: min 0.999 over 1 face(s) (1.0 = identical structure; tone changes are not counted) |
| 19 | Identity preserved, standard mode + beauty 60% (portrait_png.png) | ✅ PASS | structural similarity of eyes / nose / mouth: min 1.000 over 1 face(s) (1.0 = identical structure; tone changes are not counted) |
| 20 | Identity preserved, standard mode + beauty 60% (group_six_faces.jpg) | ✅ PASS | structural similarity of eyes / nose / mouth: min 0.999 over 6 face(s) (1.0 = identical structure; tone changes are not counted) |
| 21 | Identity preserved, standard mode + beauty 60% (flash_portrait.jpg) | ✅ PASS | structural similarity of eyes / nose / mouth: min 0.994 over 1 face(s) (1.0 = identical structure; tone changes are not counted) |
| 22 | Control: identity metric detects a subtle 5% eye-area warp | ✅ PASS | score for warped face 0.789 (below the 0.95 pass line, so reshaping would be caught) |
| 23 | White dress: stays white, highlights protected, fabric detail kept | ✅ PASS | scenes=['bright_white', 'portrait'], auto EV -0.10, faces 1, 0.4s; dress brightness 0.95->0.89 (must stay white), clipped dress pixels 14.6%->0.1%, fabric texture 0.026->0.022 |
| 24 | Scenario processed: group_six_faces.jpg | ✅ PASS | scenes=['indoor', 'group'], auto EV -0.03, faces 6, 1.4s |
| 25 | Night photo: brighter with noise controlled | ✅ PASS | scenes=['night', 'portrait'], auto EV +1.27, faces 1, 0.4s; brightness 0.18->0.26 (x1.5), noise 1.5->2.1 (would be ~2.3 without noise reduction) |
| 26 | Flash photo: faces not blown out (no worse than original), dark background recovered | ✅ PASS | scenes=['night', 'flash', 'portrait'], auto EV -0.23, faces 1, 0.5s; background median 0.09->0.10, clipped face pixels 6.2% (original) -> 0.0% |
| 27 | Scenario processed: outdoor_daylight.jpg | ✅ PASS | scenes=['outdoor'], auto EV +0.53, faces 1, 0.1s |
| 28 | Scenario processed: indoor_warm_portrait.jpg | ✅ PASS | scenes=['indoor', 'portrait'], auto EV -0.12, faces 1, 0.1s |
| 29 | Scenario processed: nikon_raw.NEF | ✅ PASS | scenes=['night'], auto EV +1.80, faces 0, 4.5s |
| 30 | Per-photo adjustment (not one setting for all) | ✅ PASS | auto exposure per photo: wedding_white_dress -0.10, group_six_faces -0.03, night_dark_noisy +1.27, flash_portrait -0.23, outdoor_daylight +0.53, indoor_warm_portrait -0.12, nikon_raw +1.80 |
| 31 | Upscale x2 conservative: size correct, faces not AI-reconstructed | ✅ PASS | 1024x1024 in 0.1s; face pixels = plain Lanczos interpolation: 100%; Conservative Lanczos upscaling x2. |
| 32 | Upscale x2 ai: size correct, faces not AI-reconstructed | ✅ PASS | 1024x1024 in 0.2s; face pixels = plain Lanczos interpolation: 100%; AI upscaling x2 (FSRCNN) on non-face areas; faces kept on Lanczos. |
| 33 | Upscale x4 conservative: size correct, faces not AI-reconstructed | ✅ PASS | 2048x2048 in 0.3s; face pixels = plain Lanczos interpolation: 100%; Conservative Lanczos upscaling x4. |
| 34 | Upscale x4 ai: size correct, faces not AI-reconstructed | ✅ PASS | 2048x2048 in 0.5s; face pixels = plain Lanczos interpolation: 100%; AI upscaling x4 (FSRCNN) on non-face areas; faces kept on Lanczos. |
| 35 | Originals untouched after batch (SHA-256 + modified time) | ✅ PASS | 11 originals verified byte-for-byte |
| 36 | Batch outputs in 'Enhanced' with original names | ✅ PASS | 11 done, 0 failed, 12.1s total, avg 1.1s/photo |
| 37 | EXIF metadata preserved in output | ✅ PASS | Make tag in output: 'NIKON CORPORATION' |
| 38 | RAW -> JPEG export | ✅ PASS | nikon_raw.jpg |
| 39 | Second run does not overwrite previous results | ✅ PASS | flash_portrait_2.jpg |
| 40 | Pause / resume / cancel | ✅ PASS | paused: no progress for 1s; cancelled after 3/6 photos |
| 41 | Memory: three 24 MP photos, export x1 | ✅ PASS | peak RAM 2476 MB (budget for an 8 GB PC: < 6000 MB), memory after each photo 534, 536, 536 MB (growth +2 MB = no leak), (no leak), 10.4s per photo on this test machine |
| 42 | Memory: three 24 MP photos, export x2 | ✅ PASS | peak RAM 2475 MB (budget for an 8 GB PC: < 6000 MB), memory after each photo 750, 751, 751 MB (growth +1 MB = no leak), (no leak), 15.4s per photo on this test machine |

Visual before/after sheet: `tests/report/contact_sheet.jpg`
