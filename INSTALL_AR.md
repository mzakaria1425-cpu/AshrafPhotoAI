# تعليمات التثبيت – Ashraf Photo AI

البرنامج يعمل على **Windows 11 (64-bit)** بالمعالج فقط (بدون كرت شاشة)، ولا يحتاج إنترنت بعد التثبيت.
الحد الأدنى المُختبر: معالج Intel Core i5 و 8 جيجابايت رام.

---

## الطريقة (أ): تشغيل البرنامج من الكود المصدري (الأسهل)

1. ثبّت **Python 3.12** (أو 3.10 حتى 3.13) نسخة 64-bit من الموقع الرسمي
   `https://www.python.org/downloads/windows/`
   - أثناء التثبيت **ضع علامة ✓ على "Add python.exe to PATH"**، ثم Install Now.
2. فُك ضغط ملف `AshrafPhotoAI.zip` في مجلد، مثل: `C:\AshrafPhotoAI`
3. اضغط مرتين على **`run_windows.bat`** (أو زر أيمن على **`install_windows.ps1`** ← **Run with PowerShell**، وهو ينشئ أيضاً اختصاراً على سطح المكتب)
   - في أول مرة فقط سيقوم بتنزيل المكتبات (يحتاج إنترنت مرة واحدة، حوالي 300 ميجابايت، 3–10 دقائق).
   - بعد ذلك يفتح البرنامج مباشرة في كل مرة، ويعمل بدون إنترنت.

## الطريقة (ب): إنشاء ملف تنفيذي AshrafPhotoAI.exe

1. نفّذ الخطوتين 1 و 2 من الطريقة (أ).
2. اضغط مرتين على **`build_windows.bat`** وانتظر (5–10 دقائق).
3. سيظهر البرنامج في: `dist\AshrafPhotoAI\AshrafPhotoAI.exe`
   - يمكنك نسخ المجلد `dist\AshrafPhotoAI` كاملاً إلى أي جهاز Windows آخر وتشغيله بدون تثبيت Python.
   - للتأكد أن كل شيء سليم: افتح موجه الأوامر في ذلك المجلد واكتب:
     `AshrafPhotoAI.exe --selftest` ← يجب أن يظهر `SELFTEST PASSED`.
4. (اختياري) لعمل برنامج تثبيت `Setup.exe`: ثبّت برنامج Inno Setup المجاني، افتح الملف `installer.iss` واضغط Compile.

> **ملاحظة مهمة:** ملف exe لا يمكن بناؤه إلا على Windows نفسه؛ لذلك نسلّمك سكربت البناء الجاهز بدلاً من ملف exe.
> تم اختبار سكربت البناء (PyInstaller) نفسه بنجاح على Linux: البرنامج المُجمَّع يعمل واجتاز `--selftest`.

## التثبيت اليدوي (للمستخدم المتقدم)

```bat
cd C:\AshrafPhotoAI
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## كاشف الوجوه YuNet (مضمّن)

البرنامج يأتي ومعه كاشف الوجوه **YuNet** في الملف `models/face_detection_yunet_2023mar.onnx`، وستظهر عبارة "YuNet" في الصفحة الرئيسية.
إذا حُذف هذا الملف يعمل البرنامج بكاشف Haar الأضعف. لإرجاع الملف، نزّله من مستودع `opencv/opencv_zoo` على GitHub (المجلد `models/face_detection_yunet/`) وضعه في مجلد `models`.

## حل المشاكل الشائعة

| المشكلة | الحل |
|---|---|
| رسالة `cmd.exe - Application Error (0xc0000142)` | خلل في ويندوز يمنع نافذة الأوامر من البدء (غالباً بسبب برامج مفتوحة كثيرة أو برنامج حماية). أعد تشغيل الكمبيوتر وجرّب مرة أخرى، أو استخدم `install_windows.ps1` (زر أيمن ← Run with PowerShell). |
| التثبيت توقف في المنتصف أو `Read timed out` | الإنترنت بطيء أو انقطع. شغّل الملف مرة أخرى: يعيد المحاولة 5 مرات تلقائياً ويكمل من حيث توقف. التفاصيل في `install_log.txt`. |
| `'python' is not recognized` | أعد تثبيت Python مع اختيار "Add python.exe to PATH". |
| رسالة "OpenCV 4.x required" | نفّذ: `pip install "opencv-contrib-python-headless>=4.9,<5"` – الإصدار 5 لا يقرأ نماذج التكبير. |
| التكبير الذكي "غير متاح" | تأكد من وجود ملفات `FSRCNN_x2.pb` و `FSRCNN_x4.pb` في مجلد `models`. |
| بطء شديد مع صور كبيرة جداً | أغلق البرامج الأخرى؛ صورة 24 ميجابكسل تستغرق تقريباً 10–20 ثانية على i5. |
| Windows Defender يحذّر من exe | هذا طبيعي للبرامج غير الموقّعة رقمياً: "More info" ← "Run anyway". |

أماكن ملفات البرنامج: الإعدادات والسجل في `%APPDATA%\AshrafPhotoAI`.
