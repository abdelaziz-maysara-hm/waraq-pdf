"""PDF -> Word that keeps the layout (pdf2docx + Waraq's Arabic fixes)."""
from docx import Document
from docx.oxml.ns import qn

from conftest import has_fixture
from make_convert_fixtures import AR_PAR, TABLE
from waraq.core.extract import extract_pages
from waraq.core.layout_docx import pdf_to_docx_layout

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _norm(s):
    return " ".join(s.split())


def _all_paragraphs(doc):
    yield from doc.paragraphs
    for t in doc.tables:
        for row in t.rows:
            for c in row.cells:
                yield from c.paragraphs


def test_arabic_report_keeps_table_image_and_text(fx, tmp_path):
    out = tmp_path / "r.docx"
    rep = pdf_to_docx_layout(fx / "convert_ar_report.pdf", out)
    assert rep["pages"] == 1 and rep["rtl_pages"] == 1 and rep["fix_errors"] == 0
    doc = Document(str(out))
    # a real Word table with every cell, numbers in the right digit order
    assert len(doc.tables) == 1
    cells = [[_norm(c.text) for c in r.cells] for r in doc.tables[0].rows]
    got = {v for row in cells for v in row}
    for row in TABLE:
        for v in row:
            assert v in got, (v, cells)
    # the photo is kept as an inline picture
    assert doc.inline_shapes and len(doc.inline_shapes) >= 1 or "graphicData" in doc.element.xml
    body = _norm(" ".join(p.text for p in doc.paragraphs))
    assert "تقرير المبيعات الربع سنوي ٢٠٢٦" in body
    assert "2026 و 15.5" in body
    assert _norm(AR_PAR)[:60] in body
    # Arabic paragraphs and runs are right-to-left
    ar = [p for p in _all_paragraphs(doc) if any("\u0600" <= ch <= "\u06ff" for ch in p.text)]
    assert ar and all(p._p.pPr is not None and p._p.pPr.find(qn("w:bidi")) is not None for p in ar)
    assert all(r._r.rPr is not None and r._r.rPr.find(qn("w:rtl")) is not None for p in ar for r in p.runs if r.text.strip())


def test_arabic_two_columns_read_right_column_first(fx, tmp_path):
    out = tmp_path / "c.docx"
    rep = pdf_to_docx_layout(fx / "convert_ar_columns.pdf", out)
    assert rep["rtl_sections"] >= 1
    doc = Document(str(out))
    text = "\n".join(p.text for p in doc.paragraphs)
    pos = [text.find(f"القسم {k}: موضوع مهم") for k in range(1, 5)]
    assert all(p >= 0 for p in pos) and pos == sorted(pos), pos
    xml = doc.element.xml
    assert 'w:num="2"' in xml and "<w:bidi/>" in xml.split("<w:body>")[1]
    # a column break, not a next-column section break
    assert 'w:type="column"' in xml


def test_text_extract_reads_columns_in_order(fx):
    pg = extract_pages(fx / "convert_ar_columns.pdf")[0]
    text = "\n".join(b.text for b in pg.blocks)
    pos = [text.find(f"القسم {k}: موضوع مهم") for k in range(1, 5)]
    assert all(p >= 0 for p in pos) and pos == sorted(pos), pos
    # no line mixes the two columns
    assert not any(l.count("القسم") > 1 for l in pg.lines())


def test_text_extract_does_not_split_tables_as_columns(fx):
    lines = extract_pages(fx / "convert_ar_report.pdf")[0].lines()
    i = lines.index("المنتج")
    assert lines[i:i + 4] == TABLE[0]
    assert lines[i + 4:i + 8] == TABLE[1]


def test_english_report_keeps_styles(fx, tmp_path):
    out = tmp_path / "e.docx"
    rep = pdf_to_docx_layout(fx / "convert_en_report.pdf", out)
    assert rep["rtl_pages"] == 0 and rep["rtl_paragraphs"] == 0
    doc = Document(str(out))
    assert len(doc.tables) == 1
    assert [_norm(c.text) for c in doc.tables[0].rows[2].cells] == ["Alexandria", "17", "540"]
    runs = [r for p in doc.paragraphs for r in p.runs if "Bold red note" in r.text]
    assert runs and runs[0].bold and str(runs[0].font.color.rgb) in ("BF0000", "C00000", "BE0000")
    assert "<w:bidi/>" not in doc.element.xml


def test_scanned_page_is_reported(fx, tmp_path):
    rep = pdf_to_docx_layout(fx / "arabic_scanned.pdf", tmp_path / "s.docx", pages=[0])
    assert rep["scanned_pages"] == [1]


def test_password_and_bad_pdf(fx, tmp_path):
    import pytest
    from waraq.core.errors import NeedsPasswordError, WaraqError, WrongPasswordError

    with pytest.raises(NeedsPasswordError):
        pdf_to_docx_layout(fx / "encrypted_user123.pdf", tmp_path / "x.docx")
    with pytest.raises(WrongPasswordError):
        pdf_to_docx_layout(fx / "encrypted_user123.pdf", tmp_path / "x.docx", password="nope")
    rep = pdf_to_docx_layout(fx / "encrypted_user123.pdf", tmp_path / "x.docx", password="user123", pages=[0, 1])
    assert rep["pages"] == 2 and (tmp_path / "x.docx").stat().st_size > 1000
    with pytest.raises(WaraqError):
        pdf_to_docx_layout(fx / "not_a_pdf.pdf", tmp_path / "y.docx")


def test_viewer_glyph_heights_restored(fx, tmp_path):
    import pymupdf
    pdf_to_docx_layout(fx / "convert_en_report.pdf", tmp_path / "e.docx")
    assert pymupdf.TOOLS.set_small_glyph_heights() is False


def test_writer_fixtures_if_present(fx, tmp_path):
    """LibreOffice-made Arabic (only where soffice exists): text matches the text extractor."""
    if not has_fixture("arabic_writer.pdf"):
        import pytest
        pytest.skip("no LibreOffice fixtures")
    out = tmp_path / "w.docx"
    pdf_to_docx_layout(fx / "arabic_writer.pdf", out, pages=[0])
    got = _norm(" ".join(p.text for p in Document(str(out)).paragraphs))
    want = [l for l in extract_pages(fx / "arabic_writer.pdf", pages=[0])[0].lines()]
    hits = sum(1 for l in want if _norm(l) in got)
    assert hits >= len(want) - 1, (hits, len(want))


def test_ragged_columns_stay_two_columns(fx, tmp_path):
    """A one-word last line beside a short heading must not end the columns."""
    out = tmp_path / "rag.docx"
    rep = pdf_to_docx_layout(fx / "convert_ar_columns_ragged.pdf", out)
    assert rep["rtl_sections"] == 1
    doc = Document(str(out))
    assert len(doc.tables) == 0 and len(doc.sections) <= 2
    text = "\n".join(p.text for p in doc.paragraphs)
    pos = [text.find(f"القسم {k}: موضوع مهم") for k in range(1, 5)]
    assert all(p >= 0 for p in pos) and pos == sorted(pos), pos


def test_rtl_paragraphs_have_no_hanging_indent(fx, tmp_path):
    """Right-aligned Arabic with a ragged left edge: measured from the right,
    so no huge hanging indent that pushes lines off the page."""
    out = tmp_path / "r.docx"
    pdf_to_docx_layout(fx / "convert_ar_report.pdf", out)
    doc = Document(str(out))
    for p in doc.paragraphs:
        ppr = p._p.pPr
        if ppr is None or ppr.find(qn("w:bidi")) is None:
            continue
        ind = ppr.find(qn("w:ind"))
        if ind is None:
            continue
        assert int(ind.get(qn("w:hanging")) or 0) < 400, ind.attrib
        # start (right) indent stays inside the text area
        assert int(ind.get(qn("w:left")) or 0) < 2000, ind.attrib


def _span(font, text, x0, size=12.0):
    chars, x = [], x0
    for ch in text:
        chars.append({"c": ch, "bbox": (x, 100, x + 5, 112), "origin": (x, 110)})
        x += 5
    return {"font": font, "size": size, "flags": 0, "color": 0, "bbox": (x0, 100, x, 112), "chars": chars}


def test_word_subset_fonts_keep_word_spaces():
    """Word exports put spaces in "ArialUnicodeMS" and letters in "ArialUnicodeMS+1"."""
    from waraq.core.layout_docx import _base_font, fix_raw_blocks

    assert _base_font("ArialUnicodeMS+1") == _base_font("ABCDEF+ArialUnicodeMS") == "ArialUnicodeMS"
    # visual (left-to-right on the page) order of "كتاب جديد": "جديد", space, "كتاب"
    from waraq.core.arabic import shape_for_display
    vis = shape_for_display("كتاب جديد")
    left, right = vis.split(" ")
    spans = [_span("ArialUnicodeMS+1", left, 100), _span("ArialUnicodeMS", " ", 100 + 5 * len(left)),
             _span("ArialUnicodeMS+1", right, 105 + 5 * len(left))]
    block = {"type": 0, "bbox": (100, 100, 200, 112),
             "lines": [{"bbox": (100, 100, 200, 112), "dir": (1, 0), "wmode": 0, "spans": spans}]}
    out = fix_raw_blocks([block], True)
    text = "".join(c["c"] for ln in out[0]["lines"] for sp in ln["spans"] for c in sp["chars"])
    assert _norm(text) == "كتاب جديد", text


def test_space_only_spans_are_merged():
    from waraq.core.layout_docx import merge_space_spans

    spans = [_span("Times", "by", 0), _span("Times", " ", 10), _span("Times", "the", 15)]
    block = {"type": 0, "lines": [{"spans": spans}]}
    assert merge_space_spans([block]) == 1
    texts = ["".join(c["c"] for c in s["chars"]) for s in block["lines"][0]["spans"]]
    assert texts == ["by ", "the"]


def test_margin_stamp_is_dropped_but_body_kept():
    from waraq.core.layout_docx import drop_margin_stamps

    stamp = {"type": 0, "bbox": (10, 200, 30, 600), "lines": [{"dir": (0, -1), "spans": []}]}
    body = {"type": 0, "bbox": (60, 100, 300, 120), "lines": [{"dir": (1, 0), "spans": []}]}
    side = {"type": 0, "bbox": (250, 200, 270, 300), "lines": [{"dir": (0, -1), "spans": []}]}
    keep, n = drop_margin_stamps([stamp, body, side], 612, 792)
    assert n == 1 and keep == [body, side]


def test_sideways_text_does_not_break_lines(tmp_path):
    """Rotated margin text is read on its own, not one letter per body line."""
    from reportlab.pdfgen import canvas

    pdf = tmp_path / "stamp.pdf"
    c = canvas.Canvas(str(pdf), pagesize=(612, 792))
    c.setFont("Helvetica", 11)
    body = [f"Body line number {k} of the main text column." for k in range(12)]
    for k, ln in enumerate(body):
        c.drawString(72, 700 - 16 * k, ln)
    c.saveState()
    c.translate(30, 500)
    c.rotate(90)
    c.setFont("Times-Roman", 20)
    c.drawString(0, 0, "arXiv:0000.00000v1 [cs.CV]")
    c.restoreState()
    c.showPage()
    c.save()
    lines = extract_pages(pdf)[0].lines()
    for ln in body:
        assert ln in lines, lines
    assert any("arXiv:0000.00000v1" in ln for ln in lines), lines
