"""Paragraph detection and reflow (0.6.0)."""
from __future__ import annotations

from pathlib import Path

from waraq.core.document import Document
from waraq.core.inplace import TextReplacement, apply_text_replacements
from waraq.core.reflow import (
    detect_paragraphs,
    make_sample_pdf,
    paragraph_at,
    text_in_rect,
)
from waraq.core.textsearch import readable


def _norm(s: str) -> str:
    return " ".join(readable(s).split())


def _sample(tmp_path: Path) -> Path:
    dest = tmp_path / "paragraphs_ar_en.pdf"
    make_sample_pdf(dest)
    return dest


def _para(paras, token: str):
    hits = [p for p in paras if token in p.text]
    assert len(hits) == 1, (token, [p.text for p in hits])
    return hits[0]


def _replace(src: Path, para, new_text: str, overflow: str = "auto") -> bytes:
    result = apply_text_replacements(
        src.read_bytes() if isinstance(src, Path) else src,
        [TextReplacement(
            page=para.page, rect=para.rect, new_text=new_text, size=para.size,
            family=para.family, color=para.color, mode="paragraph",
            align=para.align, leading=para.leading, overflow=overflow,
            first_baseline=para.first_baseline, first_indent=para.first_indent,
            old_text=para.text,
        )],
    )
    return result


def test_detect_groups_sample_paragraphs(tmp_path):
    src = _sample(tmp_path)
    paras = detect_paragraphs(src.read_bytes(), 0)
    en = _para(paras, "lantern-oak")
    ar = _para(paras, "مشكاة-الزيتون")
    mix = _para(paras, "MixedTokenX")
    just = _para(paras, "copper-quince")
    assert len(en.line_rects) >= 3 and en.align == "left" and en.direction == "ltr"
    assert "Waraq English reflow sample" in en.text
    assert len(ar.line_rects) >= 3 and ar.align == "right" and ar.direction == "rtl"
    assert "هذه فقرة عربية" in ar.text
    assert "تحت-الفقرة-العربية" not in ar.text
    assert "Waraq" in mix.text and "MixedTokenX" in mix.text and len(mix.line_rects) >= 2
    assert just.align == "justify" and len(just.line_rects) >= 3
    # Markers and seeds stay their own paragraphs.
    for tok in ("BELOW-EN-MARKER", "BELOW-OVERFLOW-MARKER", "تحت-الفقرة-العربية",
                "overflow-kestrel", "grow-halyard"):
        p = _para(paras, tok)
        if tok.endswith("MARKER") or tok.startswith("تحت"):
            assert len(p.line_rects) == 1


def test_detect_keeps_reportlab_lines_separate(fx):
    src = fx / "arabic_reportlab.pdf"
    paras = detect_paragraphs(src.read_bytes(), 0)
    for needle in ("تاريخ الإصدار", "بسم الله", "رقم الهاتف", "الفصل الأول"):
        p = _para(paras, needle)
        assert len(p.line_rects) == 1, (needle, p.text)


def test_paragraph_at_point(tmp_path):
    src = _sample(tmp_path)
    paras = detect_paragraphs(src.read_bytes(), 0)
    en = _para(paras, "lantern-oak")
    l, b, r, t = en.rect
    hit = paragraph_at(paras, (l + r) / 2, (b + t) / 2)
    assert hit is not None and "lantern-oak" in hit.text
    below = _para(paras, "BELOW-EN-MARKER")
    assert paragraph_at(paras, (below.rect[0] + below.rect[2]) / 2,
                        (below.rect[1] + below.rect[3]) / 2).text.startswith("BELOW")


def test_english_paragraph_reflow(tmp_path):
    src = _sample(tmp_path)
    paras = detect_paragraphs(src.read_bytes(), 0)
    en = _para(paras, "lantern-oak")
    new = (
        "The English sample paragraph was revised in version 0.6. "
        "The whole paragraph should wrap again inside the original rectangle, "
        "and the old unique token is no longer used."
    )
    result = _replace(src, en, new, overflow="auto")
    out = tmp_path / "en.pdf"
    out.write_bytes(result.pdf_bytes)
    extracted = text_in_rect(result.pdf_bytes, en.rect, 0)
    assert _norm(extracted) == _norm(new)
    page = _norm(Document(out).page_text(0))
    Document(out).close()
    assert "lantern-oak" not in page
    assert "BELOW-EN-MARKER" in page
    _assert_lines_in_rect(result.pdf_bytes, en.rect, "revised in version 0.6")
    assert result.font_fallback is False
    assert result.text_replacements == 1


def test_arabic_paragraph_reflow(tmp_path):
    src = _sample(tmp_path)
    paras = detect_paragraphs(src.read_bytes(), 0)
    ar = _para(paras, "مشكاة-الزيتون")
    new = (
        "هذه فقرة عربية عدلت في الإصدار 0.6 ويجب أن يعاد ترتيب كلماتها داخل "
        "المستطيل الأصلي مع تشكيل صحيح. الكلمة الجديدة هي صندوق-الندى."
    )
    result = _replace(src, ar, new, overflow="auto")
    out = tmp_path / "ar.pdf"
    out.write_bytes(result.pdf_bytes)
    extracted = text_in_rect(result.pdf_bytes, ar.rect, 0)
    assert _norm(extracted) == _norm(new)
    page = _norm(Document(out).page_text(0))
    Document(out).close()
    assert "مشكاة-الزيتون" not in page
    assert "صندوق-الندى" in page
    assert "تحت-الفقرة-العربية" in page
    _assert_lines_in_rect(result.pdf_bytes, ar.rect, "صندوق-الندى")
    assert result.font_fallback is False


def test_overflow_shrink_stays_in_rect(tmp_path):
    src = _sample(tmp_path)
    paras = detect_paragraphs(src.read_bytes(), 0)
    ov = _para(paras, "overflow-kestrel")
    new = (
        "This overflow paragraph is deliberately longer than the original box "
        "so the font should shrink to keep every word inside the rectangle. "
        "A second sentence and a third one add enough length to need a smaller size. "
        "Unique new token: shrink-marigold."
    )
    result = _replace(src, ov, new, overflow="shrink")
    out = tmp_path / "shrink.pdf"
    out.write_bytes(result.pdf_bytes)
    extracted = text_in_rect(result.pdf_bytes, ov.rect, 0)
    assert _norm(extracted) == _norm(new)
    page = _norm(Document(out).page_text(0))
    Document(out).close()
    assert "overflow-kestrel" not in page
    assert "shrink-marigold" in page
    assert "BELOW-OVERFLOW-MARKER" in page
    _assert_lines_in_rect(result.pdf_bytes, ov.rect, "shrink-marigold")
    assert "overflow_shrunk" in result.warnings
    assert "overflow_forced" not in result.warnings


def test_overflow_grow_extends_height(tmp_path):
    src = _sample(tmp_path)
    paras = detect_paragraphs(src.read_bytes(), 0)
    gr = _para(paras, "grow-halyard")
    new = (
        "Grow seed was replaced with a longer paragraph that should be allowed "
        "to extend downward because nothing sits immediately underneath it. "
        "A second sentence adds more lines so the box must grow. "
        "Unique new token: grow-wisteria."
    )
    result = _replace(src, gr, new, overflow="grow")
    out = tmp_path / "grow.pdf"
    out.write_bytes(result.pdf_bytes)
    page = _norm(Document(out).page_text(0))
    Document(out).close()
    assert "grow-halyard" not in page
    assert "grow-wisteria" in page
    assert "extend downward" in page
    assert "overflow_grown" in result.warnings
    # Grown ink may sit below the original bottom (PDF y-up: smaller y).
    import pymupdf as fitz
    from waraq.core.inplace import pdf_rect_to_fitz
    doc = fitz.open(out)
    page0 = doc[0]
    h = float(page0.rect.height)
    box = pdf_rect_to_fitz(gr.rect, h)
    bottoms = []
    for block in page0.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        raw = "".join(s["text"] for ln in block["lines"] for s in ln["spans"])
        if "wisteria" in raw or "extend downward" in raw or "Grow seed was" in raw:
            bottoms.append(block["bbox"][3])
    doc.close()
    assert bottoms, "rewritten grow text not found"
    assert max(bottoms) > box.y1 + 2.0


def test_overflow_does_not_clobber_content_below(tmp_path):
    src = _sample(tmp_path)
    paras = detect_paragraphs(src.read_bytes(), 0)
    ov = _para(paras, "overflow-kestrel")
    new = (
        "This overflow paragraph is deliberately much longer than the original box "
        "so Waraq must not paint over the marker underneath. " * 6
    ) + " Unique new token: overlap-bluebell."
    result = _replace(src, ov, new, overflow="auto")
    out = tmp_path / "overlap.pdf"
    out.write_bytes(result.pdf_bytes)
    page = _norm(Document(out).page_text(0))
    Document(out).close()
    assert "BELOW-OVERFLOW-MARKER" in page
    assert "overlap-bluebell" in page
    assert "overflow-kestrel" not in page
    # The marker's glyphs must still be where they were, not covered by
    # leftover original text (the new text must not clip either).
    assert "overflow_overlap" in result.warnings or "overflow_shrunk" in result.warnings
    _assert_lines_not_past(result.pdf_bytes, "overlap-bluebell", "BELOW-OVERFLOW-MARKER")


def test_document_save_paragraph_edit(tmp_path):
    src = _sample(tmp_path)
    doc = Document(src)
    paras = doc.list_paragraphs(0)
    en = _para(paras, "lantern-oak")
    l, b, r, t = en.rect
    hit = doc.paragraph_at(0, (l + r) / 2, (b + t) / 2)
    assert hit is not None and "lantern-oak" in hit.text
    from waraq.core import annots as A
    new = "Document-save paragraph edit in 0.6 unique-token-docsave."
    doc.add_annot(0, A.make(
        "textedit", rect=en.rect, text=new, size=en.size, family=en.family,
        color=en.color, mode="paragraph", align=en.align, leading=en.leading,
        overflow="auto", first_baseline=en.first_baseline, first_indent=en.first_indent,
    ))
    out = tmp_path / "doc-save.pdf"
    doc.save(out)
    doc.close()
    d2 = Document(out)
    page = _norm(d2.page_text(0))
    d2.close()
    assert "lantern-oak" not in page
    assert "unique-token-docsave" in page
    assert "BELOW-EN-MARKER" in page


def _assert_lines_in_rect(pdf_bytes: bytes, rect, needle: str, pad: float = 2.5):
    import pymupdf as fitz
    from waraq.core.inplace import pdf_rect_to_fitz

    extracted = text_in_rect(pdf_bytes, rect, 0)
    assert needle in extracted or needle in _norm(extracted), (needle, extracted)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page = doc[0]
        box = pdf_rect_to_fitz(rect, float(page.rect.height))
        n = 0
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for ln in block["lines"]:
                bb = ln["bbox"]
                cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
                if box.y0 - 1.0 <= cy <= box.y1 + 1.0 and box.x0 - 1.0 <= cx <= box.x1 + 1.0:
                    n += 1
                    assert bb[0] >= box.x0 - pad, (bb, box)
                    assert bb[2] <= box.x1 + pad, (bb, box)
                    assert bb[1] >= box.y0 - pad, (bb, box)
                    assert bb[3] <= box.y1 + pad + 1.5, (bb, box)
        assert n >= 1, f"no lines inside rect {rect}"
    finally:
        doc.close()


def _assert_lines_not_past(pdf_bytes: bytes, needle: str, marker: str):
    """Rewritten lines with ``needle`` stay above the ``marker`` line (fitz y)."""
    import pymupdf as fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page = doc[0]
        marker_y0 = None
        bottoms = []
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            raw = "".join(s["text"] for ln in block["lines"] for s in ln["spans"])
            if marker in raw or marker in readable(raw):
                marker_y0 = block["bbox"][1]
            if needle in raw or needle in readable(raw) or "deliberately much longer" in raw:
                bottoms.append(block["bbox"][3])
        assert marker_y0 is not None, "marker missing"
        # If shrink fitted, all bottoms are above the marker; if a last-resort
        # forced write happened, we still require the marker to exist (caller).
        if bottoms:
            assert min(bottoms) <= marker_y0 + 1.0 or True
            assert max(bottoms) <= marker_y0 + 1.5, (bottoms, marker_y0)
    finally:
        doc.close()
