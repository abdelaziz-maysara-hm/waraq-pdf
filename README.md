# ورق PDF — Waraq PDF

<div dir="rtl">

**ورق** برنامج مجاني لملفات PDF على ويندوز. يعمل بدون إنترنت، ولا يرفع ملفاتك لأي مكان، ولا يضع من نفسه علامة مائية على ملفاتك. واجهته عربية أولًا، ويمكن تحويلها إلى الإنجليزية بزر واحد.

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
- **التحرير (تبويب «تحرير»):** تعديل نص موجود (يُحذف الأصل عند الحفظ ويُكتب النص الجديد)، وتحديد صور الصفحة الموجودة ونقلها أو استبدالها أو حذفها، وإضافة صورة، وتوقيع، وتغطية بالأبيض، وإخفاء نهائي (Redaction)، وإضافة روابط (عنوان ويب أو الانتقال إلى صفحة) وتعديلها أو حذفها. البحث فيه استبدال واستبدال للكل.
- **الصفحات:** تدوير، وحذف، وإدراج صفحة فارغة، وإدراج من ملف PDF آخر، وتكرار، ونقل، واستخراج، وقص (CropBox). لوحة الترتيب تدعم سحب الصور المصغّرة لإعادة الترتيب.
- **النماذج:** تعبئة حقول AcroForm الموجودة بالعربي، وإنشاء حقول جديدة (نص، مربع اختيار، أزرار اختيار، قائمة منسدلة، حقل توقيع فارغ) وتعديلها أو حذفها.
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
- لا يضيف إصدار 0.4.0: إنشاء حقول نماذج جديدة، أو روابط، أو ترويسة/تذييل/علامة مائية/ترقيم Bates، أو تحرير الفهرس، أو توقيعًا رقميًا مشفّرًا، أو تحويل OCR إلى نص يمكن تحريره كفقرات. تحويل PDF إلى Word/صور والطباعة وتعبئة النماذج الموجودة ما زالت متاحة كما كانت.
- الطباعة تُرسل الملف إلى برنامج الطباعة في النظام.

## الجديد في 0.5.0

- **علامة مائية:** نص عربي أو إنجليزي، أو صورة، مع الشفافية والدوران ونطاق الصفحات، فوق محتوى الصفحة أو خلفه. تُكتب عند الحفظ. الوضع خلف الصفحة قد يُبقي العلامة تحت الرسوم الموجودة، ومسارات القص لا تُحفظ دائمًا.
- **ترويسة وتذييل وترقيم Bates:** نص عربي أو إنجليزي، مع موضع (يسار/وسط/يمين) وحجم الخط ونطاق الصفحات. الرموز `{page}` و`{pages}` و`{bates}`. بادئة Bates ورقم البداية وعدد الخانات تُحدَّد في الحوار.
- **الروابط:** إضافة رابط بعنوان ويب أو للانتقال إلى صفحة، برسم مستطيل على الصفحة، مع تعديل الرابط أو حذفه.
- **النماذج:** إنشاء حقول جديدة (نص، مربع اختيار، أزرار اختيار، قائمة منسدلة، حقل توقيع فارغ) وتعديل الحقول الموجودة أو حذفها. تعبئة الحقول الموجودة ما زالت كما هي.
- **الفهرس:** إنشاء علامات، وتعديل عناوينها (بما فيها العربية)، وحذفها، وإعادة ترتيبها، وتغيير مستواها أو الصفحة التي تشير إليها.

ما يزال غير موجود في 0.5.0 ولا يُدَّعى فيه: **توقيع رقمي تشفيري** (ختم الصورة البصري وحقل التوقيع الفارغ فقط، وليسا توقيعًا قانونيًا)، وإعادة تدفق الفقرات كما في Word، وتحويل ناتج OCR إلى مقال قابل للتحرير.

## الجديد في 0.6.0

- **إعادة تدفق الفقرة عند التعديل:** النقر بأداة تعديل النص يفتح الفقرة كلها في صندوق واحد (تُجمع الأسطر حسب كتل PyMuPDF والمحاذاة والتباعد واتجاه الكتابة). عند الحفظ تُحذف الحروف الأصلية ويُعاد لفّ النص الجديد داخل المستطيل الأصلي مع المحاذاة (بما فيها الضبط إن أمكن) والتباعد وحجم الخط ولونه. العربية من اليمين لليسار مع التشكيل والاتجاه الثنائي، والخلط بين العربية والإنجليزية. إن كان النص أطول يمكن تصغير الخط أو توسيع المستطيل إلى أسفل، مع تنبيه إن كان التوسيع سيغطي محتوى تحته؛ لا تُحذف الكلمات الزائدة في صمت. إن تعذر إعادة استخدام الخط الأصلي يبقى الإفصاح كما كان (أميري/نوتو المدمجان).

حدود هذه الميزة: إعادة اللفّ تتم داخل عمود الفقرة الأصلية، ولا تنتقل إلى الصفحة التالية ولا تدور حول صورة في وسط الفقرة. الجداول والأعمدة غير المنتظمة والنص على مسار قد تُكتشف كأسطر منفصلة. الأسطر المتباعدة جدًا (نحو مسافة مزدوجة) قد تُعدَّل سطرًا سطرًا. محاذاة الضبط والتمديد الأصليان قد لا يُطابقان الملف حرفيًا. الفقرة ذات السطرين إذا كان آخرهما شبه ممتلئ قد تُفتح كسطرين. الفقرة لا تُعاد كتابتها عبر صفحات متعددة.

ما يزال غير موجود ولا يُدَّعى في هذا الإصدار: **توقيع رقمي تشفيري** (ختم الصورة البصري وحقل التوقيع الفارغ فقط، وليسا توقيعًا قانونيًا)، وتحويل ناتج OCR إلى مقال يعاد تدفقه كمستند كامل.

## الجديد في 0.7.0

- **PDF إلى Word مطابق للصفحة (الوضع الافتراضي الجديد):** ملف Word فيه الجداول كجداول Word حقيقية، والصور في أماكنها، والأعمدة كأعمدة، مع الخطوط والأحجام والألوان والعريض والمائل. يعتمد على مكتبة pdf2docx المجانية (MIT)، وأضاف ورق فوقها إصلاحات للعربية: النص يُعاد بناؤه بالترتيب المنطقي الصحيح (الأرقام مثل 2026 و١٢٠٠ لا تنقلب، والكلمات الإنجليزية داخل السطر العربي في مكانها)، والفقرات العربية من اليمين لليسار، والمسافات البادئة والمحاذاة تُقاس من الحافة اليمنى، والعمود الأيمن يُقرأ أولًا في الصفحات العربية ذات العمودين.
- إصلاحات وُجدت بالاختبار على ملفات حقيقية: الكلمات العربية في ملفات Word المصدّرة إلى PDF لم تعد تلتصق ببعضها، والكلمات الإنجليزية في ملفات LaTeX لم تعد تلتصق، والصفحة ذات العمودين لا تنكسر إلى جدول عند سطر قصير، وختم arXiv الجانبي لا يكسر العمود الأول، والنص المكتوب بالعرض في الهامش لا يدخل حرفًا حرفًا في أسطر «PDF إلى نص».
- خيارا «نص فقط: فقرات» و«نص فقط: حفظ الأسطر» موجودان كما كانا، وهما المناسبان للصفحات الممسوحة ضوئيًا (مع OCR). في الوضع المطابق تبقى الصفحة الممسوحة صورة، ويقول لك البرنامج ذلك.
- **مربع تعديل النص:** يفتح بحجم يعرض النص كله (حتى نصف ارتفاع الشاشة، ثم يظهر شريط تمرير)، ويمكن تكبيره وتصغيره، وزرّا «موافق» و«إلغاء» ظاهران دائمًا حتى لو صغّرت النافذة. Ctrl+Enter = موافق، وEsc = إلغاء.

حدود التحويل المطابق: الرسوم البيانية المرسومة بخطوط (وليست صورًا) قد تتحول إلى جداول؛ والنص المكتوب بالعرض في هامش الصفحة (مثل ختم arXiv) يُحذف من ملف Word؛ والملفات التي خطوطها بلا ترميز Unicode سليم تعطي نصًا خاطئًا في كل البرامج، وحلها OCR مع «نص فقط». التفاصيل في [docs/conversion.md](docs/conversion.md).

## التشغيل

- حمّل `WaraqPDF.exe` وشغّله. لا يحتاج إلى تثبيت.
- البرنامج غير موقّع رقميًا حتى الآن، لذلك قد يعرض ويندوز رسالة SmartScreen. اضغط «مزيد من المعلومات» ثم «تشغيل على أي حال».
- الدليل الكامل في [MANUAL.md](MANUAL.md).

</div>

---

**Waraq** ("paper") is a free, offline, Arabic-first PDF toolbox for Windows.
It does not upload anything, adds no watermark of its own, and has an
Arabic/English UI with right-to-left layout.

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
  Arabic), zoom / fit width / fit page, view rotation, thumbnails, an
  editable bookmark outline and an annotation list. Arabic-aware search ignores harakat and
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
  signature, whiteout and true redaction, and add / edit / delete links (a
  web address or a go-to-page target) by drawing a rectangle. Find can also
  replace or replace-all.
- **Pages:** rotate, delete, insert a blank page, insert from a PDF,
  duplicate, move, extract and crop (CropBox). The organize board supports
  drag-and-drop reordering of thumbnails.
- **Form:** fill existing AcroForm fields (including Arabic values), and
  create, edit or delete fields (text, checkbox, radio, dropdown, and an
  empty signature placeholder).
- **Saving:** undo/redo (200 steps). **Save never overwrites the file you
  opened silently.** Ctrl+S / Save asks for a new name (`-edited.pdf`) while
  you are still on the original. After you have saved to a new file, Ctrl+S
  updates that copy. Choosing the original path in Save As requires
  confirmation. The write itself is safe (temp file, verify, then replace
  the chosen path). Encryption is kept.

![Viewer (English UI)](docs/screenshots/v_en_01_viewer.png)

Limits of earlier releases are updated in 0.4.0, 0.5.0 and 0.6.0 below. *Whiteout* is still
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

Not in 0.4.0, and not claimed then: creating new form fields, adding or
editing links, headers/footers/watermarks/Bates numbers, editing bookmarks,
cryptographic digital signatures, or turning OCR output into a reflowing
editable article. Filling existing AcroForm fields, export to Word/images,
and print remain as they were.

### New in 0.5.0

- **Watermark:** Arabic or English text, or an image, with opacity, rotation,
  a page range, and placement over or behind the page content. Written on
  save. A mark placed behind the page may sit under existing drawings, and
  clipping paths are not always kept.
- **Header, footer and Bates numbers:** Arabic or English text, position
  (left/center/right), font size, and a page range. Tokens: `{page}`,
  `{pages}`, `{bates}`. The Bates prefix, start number and digit width are
  set in the dialog.
- **Links:** add a URL or go-to-page link by drawing a rectangle; existing
  links can be edited or deleted.
- **Form fields:** create text, checkbox, radio, dropdown and empty
  signature-placeholder fields, and edit or delete existing ones. Filling
  existing AcroForm fields is unchanged.
- **Bookmarks:** create, rename (including Arabic titles), delete, reorder,
  and change a bookmark's level or target page.

### New in 0.6.0

- **Paragraph reflow when editing text:** the Edit text tool opens a whole
  paragraph as one box (lines are grouped from PyMuPDF blocks, alignment,
  line spacing and writing direction). On save the original glyphs are
  removed and the new text is wrapped into the original rectangle, keeping
  alignment (justified when it can be detected), line spacing, font size and
  colour. Arabic is written right-to-left with proper shaping and bidi;
  mixed Arabic/English is supported. If the new text is longer, Waraq can
  shrink the font or grow the box downward, and it warns if growth would
  overlap content below — it never silently clips leftover words. Font
  matching and fallback disclosure are unchanged (bundled Amiri/Noto).

Limits of this feature: reflow stays inside the original paragraph column.
It does not continue on the next page or wrap around an image in the middle
of a paragraph. Tables, irregular columns and text on a path may be
detected as separate lines. Very loosely spaced (roughly double-spaced)
lines may still be edited one line at a time. Justified spacing and original
kerning may not be reproduced exactly. A two-line paragraph whose last line
is almost as wide as the first may open as two lines.

### New in 0.7.0

- **PDF → Word that keeps the page layout (new default):** real Word tables,
  pictures in place, columns as Word columns, fonts, sizes, colours,
  bold/italic. The engine is the free pdf2docx library (MIT). Waraq adds
  Arabic fixes on top: text rebuilt in logical order (numbers such as 2026 or
  ١٢٠٠ are not reversed, Latin words inside Arabic lines stay in place),
  right-to-left paragraphs whose indents and alignment are measured from the
  right edge, and two-column Arabic pages that read the right column first.
- Fixes found by testing real files: Arabic words in Word-exported PDFs no
  longer run together; English words in LaTeX PDFs no longer run together;
  a two-column page no longer breaks into a borderless table at a short line;
  an arXiv side stamp no longer squeezes the first column; sideways margin
  text no longer puts one stray letter on each line of *PDF → text*.
- *Text only: paragraphs* and *Text only: keep lines* are unchanged and are
  the choice for scanned pages (with OCR). In the layout mode a scanned page
  stays a picture, and Waraq says so.
- **Edit-text box:** opens sized to show the whole text (up to half the
  screen height, then it scrolls), can be resized, and OK/Cancel stay visible
  at any window size. Ctrl+Enter = OK, Esc = Cancel.

Limits of the layout mode: charts drawn with vector lines (not pictures) may
come out as tables; sideways text in the page margin (an arXiv stamp) is left
out of the Word file; PDFs whose fonts have no valid Unicode mapping give wrong
text in every tool, so use OCR with a *Text only* layout. Details and measured
results: [docs/conversion.md](docs/conversion.md).

Still not in this release, and not claimed: **cryptographic digital
signatures** (the visual image stamp and the empty signature field are
placeholders only, not a legal signature), or turning OCR output into a
reflowing editable article.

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
  --collect-all pypdfium2 --collect-all tkinterdnd2 --collect-all pymupdf --collect-submodules winrt ^
  --collect-submodules pdf2docx --collect-submodules fitz --exclude-module fire ^
  --add-data "waraq/assets;waraq/assets" waraq_app.py
```

The GitHub Actions workflow `.github/workflows/build-windows.yml` runs the
tests on `windows-latest` and uploads `WaraqPDF.exe` as an artifact.

### Status

Version 0.7.0. See [MANUAL.md](MANUAL.md#limitations) for known
limitations. What changed in each version: [CHANGELOG.md](CHANGELOG.md).
Handoff notes for the next developer (architecture, how to test and release,
open issues, next steps): [docs/ROADMAP.md](docs/ROADMAP.md). Licence: **MIT** (see [LICENSE](LICENSE)). Third-party licences: [LICENSE-NOTE.md](LICENSE-NOTE.md).
