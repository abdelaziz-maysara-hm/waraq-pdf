"""True in-place text and image edits (0.4.0)."""
from __future__ import annotations

from pathlib import Path

from waraq.core.document import Document
from waraq.core.inplace import (
    ImageEdit,
    TextReplacement,
    apply_all,
    apply_image_edits,
    apply_text_replacements,
    fitz_rect_to_pdf,
    list_content_images,
    pdf_rect_to_fitz,
)


def _phone_rect(doc: Document):
    hits = doc.search_page(0, "رقم الهاتف")
    assert hits, "fixture should contain رقم الهاتف"
    # union of hit rects, expanded to the rest of the line via line_at midpoint
    from waraq.core import textsearch as TS
    r0 = hits[0][0]
    mid_x = (r0[0] + r0[2]) / 2
    mid_y = (r0[1] + r0[3]) / 2
    tp = doc.textpage(0)
    line = TS.line_at(tp, mid_x, mid_y)
    rects = TS.range_rects(tp, line[0], line[1]) if line else [r0]
    l = min(r[0] for r in rects)
    b = min(r[1] for r in rects)
    r = max(r[2] for r in rects)
    t = max(r[3] for r in rects)
    return (l, b, r, t)


def test_pdf_fitz_rect_roundtrip():
    h = 842.0
    rect = (100.0, 200.0, 300.0, 250.0)
    back = fitz_rect_to_pdf(pdf_rect_to_fitz(rect, h), h)
    assert all(abs(a - b) < 1e-6 for a, b in zip(rect, back))


def test_arabic_inplace_removes_original(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    doc = Document(src)
    rect = _phone_rect(doc)
    old = doc.page_text(0)
    assert "رقم الهاتف" in old
    nearby = "بسم الله الرحمن الرحيم"
    assert nearby in old
    doc.close()

    new = "رقم الجوال – تحرير 0.4"
    result = apply_text_replacements(
        src.read_bytes(),
        [TextReplacement(page=0, rect=rect, new_text=new, size=16, family="naskh",
                         old_text="رقم الهاتف")],
    )
    out = tmp_path / "edited.pdf"
    out.write_bytes(result.pdf_bytes)
    d2 = Document(out)
    text = d2.page_text(0)
    d2.close()
    assert "رقم الهاتف" not in text
    assert "0100" not in text and "4567" not in text
    assert "رقم الجوال" in text
    assert "تحرير 0.4" in text
    assert nearby in text
    # Equivalent bundled Amiri should not be flagged as a fallback.
    assert result.font_fallback is False
    assert result.text_replacements == 1


def test_english_inplace(tmp_path):
    import pymupdf as fitz
    src = tmp_path / "en.pdf"
    d = fitz.open()
    page = d.new_page()
    page.insert_font(fontname="F0", fontfile=str(
        Path("/workspace/apps/waraq-pdf/waraq/assets/fonts/NotoSans-Regular.ttf")
    ))
    page.insert_textbox(fitz.Rect(72, 72, 400, 120), "The quick brown fox",
                        fontname="F0", fontsize=14)
    d.save(src)
    d.close()

    # PDF-space rect for that line: y-up conversion from the fitz box
    # We stored y-down (72,72)-(400,120) on a default A4 842 page.
    from waraq.core.inplace import fitz_rect_to_pdf
    rect = fitz_rect_to_pdf(type("R", (), {"x0": 72, "y0": 72, "x1": 400, "y1": 120})(), 842)
    # simpler: use Document search
    doc = Document(src)
    hits = doc.search_page(0, "quick brown")
    assert hits
    r = hits[0][0]
    # expand to the line
    from waraq.core import textsearch as TS
    tp = doc.textpage(0)
    mid = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
    line = TS.line_at(tp, mid[0], mid[1])
    rects = TS.range_rects(tp, line[0], line[1])
    rect = (min(x[0] for x in rects), min(x[1] for x in rects),
            max(x[2] for x in rects), max(x[3] for x in rects))
    doc.close()

    result = apply_text_replacements(
        src.read_bytes(),
        [TextReplacement(page=0, rect=rect, new_text="The slow green fox", size=14, family="sans")],
    )
    out = tmp_path / "en-edited.pdf"
    out.write_bytes(result.pdf_bytes)
    text = Document(out).page_text(0)
    assert "quick brown" not in text
    assert "slow green fox" in text


def test_empty_new_text_deletes_original(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    rect = _phone_rect(Document(src))
    result = apply_text_replacements(
        src.read_bytes(),
        [TextReplacement(page=0, rect=rect, new_text="", size=16)],
    )
    text = Document(_write(tmp_path, result)).page_text(0)
    assert "رقم الهاتف" not in text
    assert "بسم الله" in text


def _write(tmp_path, result) -> Path:
    p = tmp_path / "out.pdf"
    p.write_bytes(result.pdf_bytes)
    return p


def test_delete_and_replace_content_image(fx, tmp_path):
    # photos or images fixture
    candidates = [
        fx / "photos_large.pdf",
        *(fx.glob("images/*.pdf") if (fx / "images").is_dir() else []),
    ]
    src = None
    for c in candidates:
        if c.is_file():
            imgs = list_content_images(c.read_bytes(), 0)
            if imgs:
                src = c
                break
    if src is None:
        # Build a one-page PDF with the signature image.
        import pymupdf as fitz
        src = tmp_path / "with-image.pdf"
        d = fitz.open()
        page = d.new_page()
        page.insert_image(fitz.Rect(100, 100, 300, 250), filename=str(fx / "signature.jpg"))
        page.insert_font(fontname="F0", fontfile=str(
            Path("/workspace/apps/waraq-pdf/waraq/assets/fonts/NotoSans-Regular.ttf")
        ))
        page.insert_textbox(fitz.Rect(72, 400, 400, 440), "Caption under the photo",
                            fontname="F0", fontsize=12)
        d.save(src)
        d.close()

    images = list_content_images(src.read_bytes(), 0)
    assert images, "expected at least one content image"
    xref = images[0]["xref"]
    deleted = apply_image_edits(src.read_bytes(), [ImageEdit(page=0, xref=xref, action="delete")])
    after = list_content_images(deleted.pdf_bytes, 0)
    assert all(im["xref"] != xref for im in after) or len(after) < len(images)
    assert deleted.image_edits == 1

    # Replace on a fresh copy
    sig = fx / "signature.jpg"
    if not sig.is_file():
        return
    images = list_content_images(src.read_bytes(), 0)
    xref = images[0]["xref"]
    replaced = apply_image_edits(
        src.read_bytes(),
        [ImageEdit(page=0, xref=xref, action="replace", image_path=str(sig))],
    )
    assert replaced.image_edits == 1
    assert list_content_images(replaced.pdf_bytes, 0)


def test_apply_all_text_and_images(fx, tmp_path):
    import pymupdf as fitz
    src = tmp_path / "both.pdf"
    d = fitz.open()
    page = d.new_page()
    page.insert_image(fitz.Rect(100, 100, 260, 220), filename=str(fx / "signature.jpg"))
    page.insert_font(fontname="F0", fontfile=str(
        Path("/workspace/apps/waraq-pdf/waraq/assets/fonts/NotoSans-Regular.ttf")
    ))
    page.insert_textbox(fitz.Rect(72, 400, 400, 440), "Caption under the photo",
                        fontname="F0", fontsize=12)
    d.save(src)
    d.close()

    imgs = list_content_images(src.read_bytes(), 0)
    doc = Document(src)
    hits = doc.search_page(0, "Caption")
    r = hits[0][0]
    doc.close()
    result = apply_all(
        src.read_bytes(),
        text=[TextReplacement(page=0, rect=r, new_text="New caption", size=12, family="sans")],
        images=[ImageEdit(page=0, xref=imgs[0]["xref"], action="delete")],
    )
    out = _write(tmp_path, result)
    text = Document(out).page_text(0)
    assert "Caption under" not in text
    assert "New caption" in text
    assert result.image_edits == 1


def test_document_save_applies_true_textedit(fx, tmp_path):
    import shutil
    from waraq.core import annots as A
    src = tmp_path / "src.pdf"
    shutil.copy(fx / "arabic_reportlab.pdf", src)
    orig = src.read_bytes()
    doc = Document(src)
    rect = _phone_rect(doc)
    doc.add_annot(0, A.make("textedit", rect=rect, text="رقم الجوال – حفظ 0.4",
                            size=16, family="naskh", color=(0, 0, 0)))
    out = tmp_path / "saved.pdf"
    doc.save(out)
    doc.close()
    assert src.read_bytes() == orig
    text = Document(out).page_text(0)
    assert "رقم الهاتف" not in text
    assert "رقم الجوال" in text
    assert "حفظ 0.4" in text
    assert "بسم الله" in text


def test_replaces_only_one_occurrence_on_repeated_page(fx, tmp_path):
    """The 240p book repeats the first page body; only the targeted copy is edited."""
    src = fx / "arabic_book_240p.pdf"
    doc = Document(src)
    text = doc.page_text(0)
    assert text.count("رقم الهاتف") == 2
    rect = _phone_rect(doc)  # first hit / its line
    doc.close()
    result = apply_text_replacements(
        src.read_bytes(),
        [TextReplacement(page=0, rect=rect, new_text="هاتف الدعم", size=18, family="naskh")],
    )
    out = tmp_path / "one.pdf"
    out.write_bytes(result.pdf_bytes)
    new = Document(out).page_text(0)
    assert "هاتف الدعم" in new
    assert new.count("رقم الهاتف") == 1
    # Neighbouring words on the unedited copy stay put.
    assert "تاريخ الإصدار" in new


def test_image_delete_finds_image_if_xref_changed(fx, tmp_path):
    src = fx / "photos_large.pdf"
    imgs = list_content_images(src.read_bytes(), 0)
    assert imgs
    real = imgs[0]
    result = apply_image_edits(
        src.read_bytes(),
        [ImageEdit(page=0, xref=real["xref"] + 999, action="delete", orig_rect=real["rect"])],
    )
    assert result.image_edits == 1
    leftover = [im for im in list_content_images(result.pdf_bytes, 0)
                if im.get("width", 0) > 2 and im.get("height", 0) > 2]
    assert leftover == []
