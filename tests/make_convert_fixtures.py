"""PDFs for the layout-keeping PDF -> Word tests (made with ReportLab, so
they can be built on the Windows CI runner without LibreOffice).

* convert_ar_report.pdf  - Arabic title, justified paragraphs, a ruled 4x5
  table with Arabic-Indic numbers and a mixed "حقائب Laptop" cell, a photo
  with a caption.
* convert_ar_columns.pdf - Arabic title over two right-to-left columns
  (the right column is read first).
* convert_en_report.pdf  - English heading, table, photo, a bold red run.
* convert_ar_columns_ragged.pdf - two right-to-left columns where the short
  last line of a right-column paragraph sits on the same row as a short
  heading in the left column (pdf2docx used to give up the columns there).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FONTS = ROOT / "waraq" / "assets" / "fonts"

TABLE = [["المنتج", "الربع الأول", "الربع الثاني", "الإجمالي"],
         ["أقلام", "١٢٠٠", "١٣٥٠", "٢٥٥٠"],
         ["دفاتر", "٨٠٠", "٩٥٠", "١٧٥٠"],
         ["حقائب Laptop", "٣٠٠", "٤١٠", "٧١٠"],
         ["الإجمالي", "٢٣٠٠", "٢٧١٠", "٥٠١٠"]]

AR_PAR = ("تعد صيغة PDF من أكثر صيغ الملفات انتشارا في العالم، إذ يستخدمها الطلاب والموظفون "
          "يوميا لتبادل المستندات والكتب والنماذج الحكومية، ولذلك يحتاج المستخدم العربي إلى "
          "تحويل دقيق يحافظ على ترتيب الحروف والأرقام مثل 2026 و 15.5 في مكانها الصحيح.")


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name, f in (("Amiri", "Amiri-Regular.ttf"), ("NotoSans", "NotoSans-Regular.ttf")):
        try:
            pdfmetrics.getFont(name)
        except KeyError:
            pdfmetrics.registerFont(TTFont(name, str(FONTS / f)))


def _wrap_rtl(c, text, font, size, width):
    """Greedy word wrap on logical text, each line drawn right-aligned (visual order)."""
    words = text.split()
    lines, cur = [], []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and c.stringWidth(trial, font, size) > width:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines


def _draw_rtl_par(c, text, x_right, y, width, font="Amiri", size=13, lead=24):
    from waraq.core.arabic import shape_for_display

    for ln in _wrap_rtl(c, text, font, size, width):
        c.setFont(font, size)
        c.drawRightString(x_right, y, shape_for_display(ln))
        y -= lead
    return y


def make_ar_report(path: Path, image: Path):
    from reportlab.pdfgen import canvas
    from waraq.core.arabic import shape_for_display

    _fonts()
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.setFillColorRGB(0.12, 0.31, 0.47)
    c.setFont("Amiri", 22)
    c.drawRightString(540, 780, shape_for_display("تقرير المبيعات الربع سنوي ٢٠٢٦"))
    c.setFillColorRGB(0, 0, 0)
    y = _draw_rtl_par(c, AR_PAR, 540, 740, 485)
    # ruled table, right-to-left columns: first logical column on the right
    top = y - 16
    colw, rowh = 120, 26
    x_right = 540
    for r, row in enumerate(TABLE):
        for k, val in enumerate(row):
            x1 = x_right - k * colw
            x0 = x1 - colw
            yy = top - r * rowh
            c.rect(x0, yy - rowh, colw, rowh, stroke=1, fill=0)
            c.setFont("Amiri", 12)
            c.drawCentredString((x0 + x1) / 2, yy - rowh + 8, shape_for_display(val))
    y = top - len(TABLE) * rowh - 20
    c.drawImage(str(image), 197, y - 150, width=200, height=150)
    c.setFont("Amiri", 11)
    c.drawCentredString(297, y - 170, shape_for_display("شكل ١: صورة توضيحية من فرع القاهرة"))
    c.showPage()
    c.save()


def make_ar_columns(path: Path):
    from reportlab.pdfgen import canvas
    from waraq.core.arabic import shape_for_display

    _fonts()
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.setFont("Amiri", 22)
    c.drawCentredString(297, 790, shape_for_display("نشرة ورق الشهرية"))
    colw, gap = 235, 25
    right_x = 555
    left_x = right_x - colw - gap
    secs = [f"القسم {k}: موضوع مهم" for k in range(1, 5)]
    # right column: sections 1-2, left column: sections 3-4 (reading order 1,2,3,4)
    for x, pair in ((right_x, secs[:2]), (left_x, secs[2:])):
        y = 740
        for s in pair:
            c.setFont("Amiri", 15)
            c.drawRightString(x, y, shape_for_display(s))
            y = _draw_rtl_par(c, AR_PAR, x, y - 26, colw, size=12, lead=21) - 16
    c.showPage()
    c.save()


def make_ar_columns_ragged(path: Path):
    from reportlab.pdfgen import canvas
    from waraq.core.arabic import shape_for_display

    _fonts()
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.setFont("Amiri", 22)
    c.drawCentredString(297, 790, shape_for_display("نشرة ورق الشهرية"))
    colw, gap = 235, 25
    right_x = 555
    left_x = right_x - colw - gap
    secs = [f"القسم {k}: موضوع مهم" for k in range(1, 5)]
    # a paragraph whose last line is a single word
    words = AR_PAR.split()
    par = AR_PAR
    for n in range(len(words), 5, -1):
        par = " ".join(words[:n])
        if len(_wrap_rtl(c, par, "Amiri", 12, colw)[-1].split()) == 1:
            break
    lines = _wrap_rtl(c, par, "Amiri", 12, colw)
    # right column: section 1 and 2
    y = 740
    rows = []
    for s in secs[:2]:
        c.setFont("Amiri", 15)
        c.drawRightString(right_x, y, shape_for_display(s))
        y = _draw_rtl_par(c, par, right_x, y - 26, colw, size=12, lead=21)
        rows.append(y + 21)                 # baseline of the paragraph's last (short) line
        y -= 16
    # left column: section 3, a shorter paragraph, then section 4's heading on
    # the same row as the last line of section 1 in the right column
    c.setFont("Amiri", 15)
    c.drawRightString(left_x, 740, shape_for_display(secs[2]))
    short = " ".join(AR_PAR.split()[:12])
    _draw_rtl_par(c, short, left_x, 714, colw, size=12, lead=21)
    c.setFont("Amiri", 15)
    c.drawRightString(left_x, rows[0], shape_for_display(secs[3]))
    _draw_rtl_par(c, AR_PAR, left_x, rows[0] - 26, colw, size=12, lead=21)
    assert len(lines) >= 3
    c.showPage()
    c.save()


def make_en_report(path: Path, image: Path):
    from reportlab.pdfgen import canvas

    _fonts()
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.setFont("Helvetica-Bold", 22)
    c.setFillColorRGB(0.12, 0.31, 0.47)
    c.drawString(55, 780, "Quarterly Operations Review")
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica", 11)
    y = 750
    for ln in ["This report summarises the operations of the Cairo and Alexandria offices.",
               "It includes a table of key figures, a photo, and a short note."]:
        c.drawString(55, y, ln)
        y -= 16
    rows = [["Office", "Staff", "Tickets closed"], ["Cairo", "42", "1,310"],
            ["Alexandria", "17", "540"], ["Total", "59", "1,850"]]
    top = y - 14
    for r, row in enumerate(rows):
        for k, val in enumerate(row):
            x0 = 55 + k * 160
            c.rect(x0, top - (r + 1) * 22, 160, 22)
            c.setFont("Helvetica-Bold" if r == 0 else "Helvetica", 11)
            c.drawString(x0 + 6, top - (r + 1) * 22 + 7, val)
    y = top - len(rows) * 22 - 20
    c.drawImage(str(image), 55, y - 150, width=200, height=150)
    y -= 180
    c.setFont("Helvetica-Bold", 11)
    c.setFillColorRGB(0.75, 0, 0)
    c.drawString(55, y, "Bold red note:")
    w = c.stringWidth("Bold red note: ", "Helvetica-Bold", 11)
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica", 11)
    c.drawString(55 + w, y, "budget figures are provisional.")
    c.showPage()
    c.save()


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    img = out / "images" / "landscape.jpg"
    if not img.is_file():
        from PIL import Image

        img.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (400, 300), (40, 120, 200)).save(img)
    make_ar_report(out / "convert_ar_report.pdf", img)
    make_ar_columns(out / "convert_ar_columns.pdf")
    make_ar_columns_ragged(out / "convert_ar_columns_ragged.pdf")
    make_en_report(out / "convert_en_report.pdf", img)


if __name__ == "__main__":
    main(ROOT / "tests" / "_fixtures")
