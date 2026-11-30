# ورق PDF — Waraq PDF

<div dir="rtl">

**ورق** برنامج مجاني لملفات PDF على ويندوز. يعمل بدون إنترنت، ولا يرفع ملفاتك لأي مكان، ولا يضع علامة مائية. واجهته عربية أولًا، ويمكن تحويلها إلى الإنجليزية بزر واحد.

## الأدوات

| الأداة | ماذا تفعل |
|---|---|
| دمج | دمج عدة ملفات PDF في ملف واحد بالترتيب الذي تختاره |
| تقسيم | كل صفحة في ملف، أو كل N صفحات، أو حسب نطاقات مثل `1-3, 5, 8-10`، أو استخراج صفحات في ملف واحد |
| ترتيب الصفحات | صور مصغّرة للصفحات: تدوير، حذف، تقديم وتأخير |
| صور ⇄ PDF | تحويل صور (JPG/PNG/…) إلى PDF، وتصدير صفحات PDF كصور |
| ضغط | ثلاث درجات: خفيف، متوازن، قوي |
| PDF إلى Word / نص | استخراج النص العربي **بالترتيب الصحيح** (بدون حروف مقلوبة أو مقطّعة)، مع معاينة قبل الحفظ |
| التعرّف الضوئي (OCR) | قراءة الملفات الممسوحة ضوئيًا: محرّك ويندوز المدمج أو Tesseract |
| توقيع / ختم | إضافة صورة توقيع أو ختم أو نص في موضع تختاره، مع إزالة الخلفية البيضاء |
| كلمة المرور | إضافة كلمة مرور، أو إزالتها **إذا كنت تعرفها** (البرنامج لا يكسر كلمات المرور) |

## الجديد في 0.2: عارض ومحرر PDF

![الشاشة الرئيسية](docs/screenshots/v_ar_11_home_recent.png)

- **شاشة رئيسية** فيها زر فتح ملف، وسحب وإفلات، وبلاطات الأدوات، وقائمة الملفات الأخيرة (الاسم، آخر فتح، الحجم).
- **العارض:** تبويبات لعدة ملفات، وتمرير متصل أو صفحة واحدة أو صفحتين (من اليمين لليسار للكتب العربية)، وتكبير وتصغير وملء العرض وملء الصفحة، وتدوير العرض، وصور مصغّرة وفهرس وقائمة تعليقات، وبحث عربي يتجاهل التشكيل وأشكال الألف والهمزة مع تظليل النتائج، وتحديد نص ونسخه، والانتقال لصفحة، ووضع ليلي، وعرض شرائح، وتمرير تلقائي، ولقطة لجزء من الصفحة، وطباعة.
- **التعليقات (تبويب «تعليق»):** تظليل، وتسطير، وشطب، وملاحظات لاصقة، ومربع نص عربي متصل الحروف ومن اليمين لليسار بخطوط مدمجة، ورسم حر، ومستطيل، وشكل بيضاوي، وخط، وسهم، وأختام. كل هذه تُحفظ **تعليقات PDF حقيقية** يراها Acrobat وEdge وغيرهما، ويمكن تعديلها مرة أخرى في ورق.
- **التحرير (تبويب «تحرير»):** تعديل نص موجود (يُحذف الأصل عند الحفظ ويُكتب النص الجديد)، وتحديد صور الصفحة الموجودة ونقلها أو استبدالها أو حذفها، وإضافة صورة، وتوقيع، وتغطية بالأبيض، وإخفاء نهائي (Redaction). البحث فيه استبدال واستبدال للكل.
- **الصفحات:** تدوير، وحذف، وإدراج صفحة فارغة، وإدراج من ملف PDF آخر، وتكرار، ونقل، واستخراج، وقص (CropBox). لوحة الترتيب تدعم سحب الصور المصغّرة لإعادة الترتيب.
- **النماذج:** تعبئة حقول النماذج (AcroForm) بالعربي.
- تراجع وإعادة (حتى 200 خطوة). **الحفظ لا يستبدل الملف الذي فتحته بصمت:** Ctrl+S أو «حفظ» يطلبان اسمًا جديدًا (`-edited.pdf`) ما دمت ما زلت على الملف الأصلي. بعد الحفظ في ملف جديد، Ctrl+S يحدّث تلك النسخة. إن اخترت مسار الأصلي عمدًا في «حفظ باسم»، يسألك البرنامج قبل الاستبدال. الكتابة نفسها آمنة (ملف مؤقت ثم فحص ثم استبدال المسار المختار). الملف المشفّر يبقى مشفّرًا.

![المحرر](docs/screenshots/v_ar_06_editor.png)

## الجديد في 0.3.0

- سلوك الحفظ أعلاه: لا يُستبدل الملف الأصلي بصمت.
- اختبارات على الملف المجمّد في ويندوز تمرّن أدوات المحرر، ثم يُفتح الناتج بـ PyMuPDF للتحقق.

## الجديد في 0.4.0

- **تعديل النص في موضعه:** عند الحفظ يُحذف سطر النص الأصلي من الملف ويُكتب النص الجديد مكانه (وليس تغطية بيضاء فوقه). الفقرات لا يعاد تدفقها كما في Word. إن تعذر إعادة استخدام الخط الأصلي (شائع مع الخطوط المضمّنة المجزّأة) يستخدم ورق خطًا مدمجًا قريبًا (أميري أو نوتو) ويخبرك بذلك.
- **صور الصفحة الموجودة:** يمكن تحديد صورة في المحتوى ونقلها أو استبدالها أو حذفها. القصّ والتراكب قد لا يُحفظان تمامًا.
- **لوحة ترتيب الصفحات:** سحب الصور المصغّرة لإعادة الترتيب، وإدراج صفحة فارغة أو من ملف آخر، واستخراج المحدد، وقص عبر CropBox (المحتوى خارج الإطار يُخفى لكنه يبقى في الملف ما لم تستخدم الإخفاء النهائي).
- البحث يدعم الاستبدال واستبدال الكل (تُطبَّق عند الحفظ بنفس أسلوب تعديل النص).

### حدود يجب أن تعرفها
- **تعديل النص** يعمل على السطر أو الجزء المحدد، وليس إعادة تدفق للفقرة كما في Word أو Acrobat Pro. النص الأصلي يُحذف عند الحفظ. الخط الأصلي لا يُعاد استخدامه دائمًا إذا كان مجزّأً أو بترميز خاص.
- **التغطية بالأبيض** شكلية فقط، والنص تحتها يمكن نسخه.
- **الإخفاء النهائي** يحذف المحتوى فعلًا، لكنه يحوّل **الصفحة كلها** إلى صورة بدقة 200 DPI، فلا يمكن تحديد نصها أو البحث فيها بعد ذلك.
- **قص الصفحات** يضبط CropBox؛ المحتوى المقصوص يبقى داخل الملف إلا إذا أخفيته نهائيًا.
- **نقل/استبدال صور المحتوى** قد لا يحافظ على مسارات القص أو ترتيب الطبقات تمامًا.
- التعليقات التي أنشأتها برامج أخرى تُعرض كما هي، لكن لا يمكن تعديلها في ورق.
- لا يضيف هذا الإصدار: إنشاء حقول نماذج جديدة، أو روابط، أو ترويسة/تذييل/علامة مائية/ترقيم Bates، أو تحرير الفهرس، أو توقيعًا رقميًا مشفّرًا، أو تحويل OCR إلى نص يمكن تحريره كفقرات. تحويل PDF إلى Word/صور والطباعة وتعبئة النماذج الموجودة ما زالت متاحة كما كانت.
- الطباعة تُرسل الملف إلى برنامج الطباعة في النظام.

## التشغيل

- حمّل `WaraqPDF.exe` وشغّله. لا يحتاج إلى تثبيت.
- البرنامج غير موقّع رقميًا حتى الآن، لذلك قد يعرض ويندوز رسالة SmartScreen. اضغط «مزيد من المعلومات» ثم «تشغيل على أي حال».
- الدليل الكامل في [MANUAL.md](MANUAL.md).

</div>

---

**Waraq** ("paper") is a free, offline, Arabic-first PDF toolbox for Windows.
It does not upload anything, adds no watermark, and has an Arabic/English UI with
right-to-left layout.

**Tools** (besides the viewer/editor below): merge · split (each / every N / ranges / extract) · organize pages with
thumbnails (rotate, delete, reorder) · images ⇄ PDF · compress (3 presets) ·
Arabic-safe PDF → Word/TXT with a preview · OCR (Windows built-in OCR or
Tesseract) · signature / stamp · add or remove a password (known password only).
All tools are also available from the command line: `WaraqPDF.exe --help`.

### New in 0.2: viewer and editor

The 0.2 release adds a PDFgear-style home screen, a viewer and an editor:

- **Home:** open a file (button, drag-and-drop, double-click or a command-line
  argument), tool tiles, and a recent-files list.
- **Viewer:** tabs, continuous, single and two-page modes (RTL page order in
  Arabic), zoom / fit width / fit page, view rotation, thumbnails, bookmarks
  and an annotation list. Arabic-aware search ignores harakat and
  alef/hamza variants and highlights every hit. Also: text selection and
  copy, go to page, night mode, slide show, auto-scroll, a region screenshot
  and print.
- **Comment:** highlight, underline, strikethrough, sticky note, Arabic
  free-text box (shaped, RTL, bundled Amiri/Noto fonts), pen, rectangle,
  ellipse, line, arrow and stamps. These are saved as **real PDF
  annotations** with appearance streams, and Waraq can edit them again
  after reopening.
- **Edit:** in-place edit of existing text (the original is removed on save),
  select / move / replace / delete existing content images, add an image,
  signature, whiteout and true redaction. Find can also replace or replace-all.
- **Pages:** rotate, delete, insert a blank page, insert from a PDF,
  duplicate, move, extract and crop (CropBox). The organize board supports
  drag-and-drop reordering of thumbnails.
- **Form:** AcroForm filling, including Arabic values.
- **Saving:** undo/redo (200 steps). **Save never overwrites the file you
  opened silently.** Ctrl+S / Save asks for a new name (`-edited.pdf`) while
  you are still on the original. After you have saved to a new file, Ctrl+S
  updates that copy. Choosing the original path in Save As requires
  confirmation. The write itself is safe (temp file, verify, then replace
  the chosen path). Encryption is kept.

![Viewer (English UI)](docs/screenshots/v_en_01_viewer.png)

Limits of earlier releases are updated in 0.4.0 below. *Whiteout* is still
visual only. *Redact* really removes content, but it rasterizes the whole page
at 200 dpi. Annotations made by other programs are shown, but Waraq cannot
edit them. Print hands the file to the operating system. On Linux the Tk
entry fields do not shape Arabic, although the page and the text-box preview
do; Windows is unaffected.

### New in 0.3.0

- The save behaviour above: the original file is not overwritten silently.
- Windows CI drives every editor tool on the frozen exe and reopens the
  output with PyMuPDF.

### New in 0.4.0

- **In-place text editing:** on save, the original line is removed from the
  file and the new text is written in its place (not a white cover). There
  is no Word-like paragraph reflow. If the original font cannot be reused
  (common with subset embedded fonts), Waraq uses a bundled closest font
  (Amiri or Noto) and says so.
- **Existing content images** can be selected, moved, replaced or deleted.
  Clipping paths and z-order may not be preserved exactly.
- **Page organizer:** drag thumbnails to reorder, insert a blank page or
  pages from another PDF, extract the selection, and crop via CropBox
  (clipped content is hidden but remains in the file unless you redact it).
- Find supports replace and replace-all (applied on save, same as edit-text).

Not in this release, and not claimed: creating new form fields, adding or
editing links, headers/footers/watermarks/Bates numbers, editing bookmarks,
cryptographic digital signatures, or turning OCR output into a reflowing
editable article. Filling existing AcroForm fields, export to Word/images,
and print remain as they were.

### Why the Arabic extraction is different

Most PDF tools return Arabic in *visual* order. Words come out reversed,
letters come out in presentation forms (ﻣﺮﺣﺒﺎ), and harakat or spaces end up in
the wrong place. Waraq rebuilds the logical text from glyph positions. It
converts presentation forms back to normal letters, attaches marks
geometrically, and applies the bidi algorithm in reverse per line. The Word
file it writes has right-to-left paragraphs. Measured results are in
[docs/benchmark.md](docs/benchmark.md). On the test files, every line matches
the source once harakat are ignored. On a real MS-Word PDF, 98.4% of words
are found in the reference vocabulary, against 96.0% for pypdf and 4.4% for
pdfminer.

### Build from source

```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m waraq                 # GUI
python -m waraq --help          # CLI
python tests/make_fixtures.py && python -m pytest -q tests
pyinstaller --onefile --windowed --name WaraqPDF --collect-all customtkinter ^
  --collect-all pypdfium2 --collect-all tkinterdnd2 --collect-all pymupdf --collect-submodules winrt --add-data "waraq/assets;waraq/assets" waraq_app.py
```

The GitHub Actions workflow `.github/workflows/build-windows.yml` runs the
tests on `windows-latest` and uploads `WaraqPDF.exe` as an artifact.

### Status

Version 0.4.0. See [MANUAL.md](MANUAL.md#limitations) for known
limitations. Licence: **MIT** (see [LICENSE](LICENSE)). Third-party licences: [LICENSE-NOTE.md](LICENSE-NOTE.md).
