"""Editor behaviour for 0.3.0: save must not overwrite the original silently,
and saved output is checked with PyMuPDF as well as pikepdf."""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
import pikepdf
import pytest

from waraq.core import annots as A
from waraq.core import textsearch as TS
from waraq.core.document import Document
from waraq.core.util import same_pdf_path


AR_TEXT = "مربع نص عربي — تحرير 0.3"
EN_TEXT = "English text box — editor 0.3"
NOTE_TEXT = "ملاحظة لاصقة"
REDACT_WORD = "الفصل الأول"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_same_pdf_path(tmp_path):
    a = tmp_path / "a.pdf"
    a.write_bytes(b"%PDF-1.4\n")
    assert same_pdf_path(a, tmp_path / "a.pdf")
    assert same_pdf_path(str(a), a)
    assert not same_pdf_path(a, tmp_path / "b.pdf")
    assert not same_pdf_path(a, None)
    assert not same_pdf_path(a, {"text": "nope"})


def test_save_leaves_original_bytes(fx, tmp_path):
    """Document.save to a different path must not touch the source file."""
    src = tmp_path / "original.pdf"
    shutil.copy(fx / "arabic_reportlab.pdf", src)
    before = _sha(src)
    doc = Document(src)
    doc.add_annot(0, A.make("freetext", rect=(40, 700, 300, 640), text=AR_TEXT, size=16, family="naskh"))
    out = Path(doc.save(tmp_path / "edited.pdf"))
    doc.close()
    assert out.is_file() and out != src
    assert _sha(src) == before
    assert _sha(out) != before


def _build_editor_sample(src: Path, dst: Path, image_bytes: bytes):
    work = src.parent / "opened.pdf"
    shutil.copy(src, work)
    doc = Document(work)
    txt = doc.page_text(0)
    hits = list(TS.find_all(txt, "برنامج ورق"))
    assert hits, "expected Arabic phrase in the fixture"
    quads = TS.range_rects(doc.textpage(0), hits[0][0], hits[0][1])
    doc.add_annot(0, A.make("highlight", quads=tuple(quads), rect=quads[0]))
    doc.add_annot(0, A.make("freetext", rect=(40, 760, 300, 690), text=AR_TEXT, size=16, family="naskh"))
    doc.add_annot(0, A.make("freetext", rect=(320, 760, 555, 690), text=EN_TEXT, size=18, family="sans",
                            color=(0.55, 0.05, 0.05)))
    doc.add_annot(0, A.make("note", rect=(40, 800, 62, 822), text=NOTE_TEXT))
    doc.add_annot(0, A.make("ink", strokes=(((60, 110), (140, 90), (220, 70)),)))
    doc.add_annot(0, A.make("rect", rect=(40, 320, 140, 400)))
    doc.add_annot(0, A.make("ellipse", rect=(160, 320, 250, 400)))
    doc.add_annot(0, A.make("image", rect=(350, 380, 520, 500), image=image_bytes))
    pos = txt.find("رقم الهاتف")
    if pos >= 0:
        rr = TS.range_rects(doc.textpage(0), pos, len("رقم الهاتف"))[0]
        doc.add_annot(0, A.make("whiteout", rect=rr))
    txt1 = doc.page_text(1)
    rpos = txt1.find(REDACT_WORD)
    assert rpos >= 0
    rr = TS.range_rects(doc.textpage(1), rpos, len(REDACT_WORD))
    box = (min(r[0] for r in rr) - 2, min(r[1] for r in rr) - 2,
           max(r[2] for r in rr) + 2, max(r[3] for r in rr) + 2)
    doc.add_annot(1, A.make("redact", rect=box))
    # move + undo should leave the Arabic box where it started
    ft = [a for a in doc.pages[0].annots if a.kind == "freetext" and a.text == AR_TEXT][0]
    before = ft.bounds()
    doc.update_annot(0, ft.moved(-24, -18))
    doc.undo()
    assert doc.find_annot(0, ft.id).bounds() == before
    # add and delete a throwaway rectangle
    doomed = A.make("rect", rect=(400, 140, 470, 200))
    doc.add_annot(0, doomed)
    doc.remove_annot(0, doomed.id)
    out = Path(doc.save(dst))
    doc.close()
    return work, out


def test_editor_output_verified_with_pymupdf(fx, tmp_path):
    src = tmp_path / "source.pdf"
    shutil.copy(fx / "arabic_reportlab.pdf", src)
    before = _sha(src)
    from io import BytesIO
    from PIL import Image
    buf = BytesIO()
    Image.open(fx / "signature.jpg").convert("RGBA").save(buf, format="PNG")
    work, out = _build_editor_sample(src, tmp_path / "edited.pdf", buf.getvalue())
    assert _sha(src) == before
    assert _sha(work) == before
    _assert_pymupdf(out)


def _assert_pymupdf(path: Path):
    doc = fitz.open(path)
    assert doc.page_count >= 2
    page0 = doc[0]
    pairs = []
    annot = page0.first_annot
    while annot is not None:
        typ = annot.type
        name = typ[1] if isinstance(typ, tuple) else str(typ)
        content = (annot.info or {}).get("content") or ""
        pairs.append((name.lstrip("/"), content))
        annot = annot.next
    names = {n for n, _ in pairs}
    blob = "\n".join(c for _, c in pairs)
    for need in ("Highlight", "FreeText", "Ink", "Square", "Circle", "Text", "Stamp"):
        assert need in names, names
    assert AR_TEXT in blob, blob
    assert EN_TEXT in blob, blob
    assert NOTE_TEXT in blob, blob

    doc.close()
    # PyMuPDF often returns Arabic in visual/presentation form; use Waraq's
    # extractor for a logical-text check of whiteout vs redact.
    wdoc = Document(path)
    assert "رقم الهاتف" in wdoc.page_text(0)
    assert REDACT_WORD not in wdoc.page_text(1)
    wdoc.close()

    # Independent pikepdf check of the official subtypes
    pdf = pikepdf.open(path)
    subs = [str(a.Subtype) for a in (pdf.pages[0].obj.get("/Annots") or [])]
    for need in ("/Highlight", "/FreeText", "/Ink", "/Square", "/Circle", "/Text", "/Stamp"):
        assert need in subs, subs
    pdf.close()
