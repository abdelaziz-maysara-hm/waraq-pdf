"""True in-place content edits for Waraq (0.4.0 line replace, 0.6.0 paragraph reflow).

Text replacement removes the original glyphs (PyMuPDF text-only redaction)
and writes the new text into the page. It does not leave the old string
hiding under a white box.

Fonts: when the original font's name (subset prefix stripped) matches a
bundled family (Amiri, Noto Sans / Noto Sans Arabic), the bundled file is
used. Exact reuse of a subset-only embedded font is often impossible, and
any other typeface falls back to a bundled font; callers must surface that.

``insert_htmlbox`` was evaluated for Arabic and produced incorrect
ToUnicode mappings, so insertion uses ``insert_textbox`` with Waraq's
existing Arabic reshaping (arabic-reshaper + bidi).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple
import io
import re
import tempfile

import arabic_reshaper
from bidi.algorithm import get_display

from waraq.core.fonts import assets_dir

Color = Tuple[float, float, float]
Rect = Tuple[float, float, float, float]  # PDF space, y-up: l, b, r, t

_SUBSET = re.compile(r"^[A-Z]{6}\+")

# Bundled file stem / PDF font name fragments we treat as an equivalent.
_BUNDLED = {
    "amiri": "Amiri-Regular.ttf",
    "amiri-regular": "Amiri-Regular.ttf",
    "notosansarabic": "NotoSansArabic-Regular.ttf",
    "noto sans arabic": "NotoSansArabic-Regular.ttf",
    "notosans": "NotoSans-Regular.ttf",
    "noto sans": "NotoSans-Regular.ttf",
}


def _has_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" or "\u0750" <= ch <= "\u077F" for ch in text)


def _shape(text: str) -> str:
    if not text:
        return text
    if _has_arabic(text):
        return get_display(arabic_reshaper.reshape(text))
    return text


def _font_path(family: str, text: str) -> Path:
    fonts = assets_dir() / "fonts"
    if family == "sans" and not _has_arabic(text):
        return fonts / "NotoSans-Regular.ttf"
    if family == "sans" and _has_arabic(text):
        # Noto Sans Arabic has no Latin; Amiri covers mixed lines.
        return fonts / "Amiri-Regular.ttf"
    return fonts / "Amiri-Regular.ttf"


def _strip_subset(name: str) -> str:
    name = (name or "").strip()
    return _SUBSET.sub("", name)


def _bundled_for_font_name(name: str) -> Optional[Path]:
    key = _strip_subset(name).lower().replace(" ", "")
    for frag, fname in _BUNDLED.items():
        if frag.replace(" ", "") in key:
            p = assets_dir() / "fonts" / fname
            if p.is_file():
                return p
    return None


def pdf_rect_to_fitz(rect: Rect, page_height: float):
    import pymupdf as fitz
    l, b, r, t = rect
    return fitz.Rect(float(l), float(page_height) - float(t),
                     float(r), float(page_height) - float(b))


def fitz_rect_to_pdf(rect, page_height: float) -> Rect:
    return (float(rect.x0), float(page_height) - float(rect.y1),
            float(rect.x1), float(page_height) - float(rect.y0))


@dataclass
class TextReplacement:
    page: int
    rect: Rect
    new_text: str
    size: float = 12.0
    family: str = "naskh"
    color: Color = (0.0, 0.0, 0.0)
    old_text: str = ""
    mode: str = "line"  # "line" | "paragraph"
    align: str = "auto"  # left, center, right, justify, auto
    leading: float = 0.0
    overflow: str = "auto"  # auto, shrink, grow
    first_baseline: float = 0.0  # PDF y-up, 0 = derive
    first_indent: float = 0.0


@dataclass
class ImageEdit:
    """An edit to an existing content-stream image (not a Waraq image annot)."""
    page: int
    xref: int
    action: str  # "delete" | "replace" | "move"
    new_rect: Optional[Rect] = None  # PDF space, for move
    image_path: Optional[str] = None  # for replace
    orig_rect: Optional[Rect] = None  # PDF space, identity if xrefs change on save


@dataclass
class InplaceResult:
    pdf_bytes: bytes
    font_fallback: bool = False
    warnings: List[str] = field(default_factory=list)
    text_replacements: int = 0
    image_edits: int = 0


def _page_height(page) -> float:
    return float(page.rect.height)


def _intersecting_span_rects(page, hint, pad: float = 1.0):
    """Return boxes to redact for ``hint``.

    Only spans on the same line (real vertical overlap) are used. Each box
    is clipped to the padded hint so a word-level replace does not swallow
    the rest of a long span. If no span overlaps, the padded hint is used.
    """
    import pymupdf as fitz
    target = fitz.Rect(hint)
    padded = fitz.Rect(target.x0 - pad, target.y0 - pad,
                       target.x1 + pad, target.y1 + pad)
    rects = []
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                sb = fitz.Rect(span["bbox"])
                overlap = sb & padded
                if overlap.is_empty:
                    continue
                # Ignore a touch of the next/previous line.
                min_h = min(sb.height, padded.height) or 1.0
                if overlap.height < 2.0 and overlap.height < 0.3 * min_h:
                    continue
                rects.append(overlap)
    return rects or [padded]


def _pick_font_file(page, hint, family: str, text: str) -> Tuple[Path, bool]:
    """Return (font file, is_fallback)."""
    bundled = _font_path(family, text)
    import pymupdf as fitz
    target = fitz.Rect(hint)
    names = []
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if fitz.Rect(span["bbox"]).intersects(target):
                    names.append(span.get("font") or "")
    for name in names:
        match = _bundled_for_font_name(name)
        if match is not None:
            return match, False
    if names:
        return bundled, True
    return bundled, False


def apply_text_replacements(pdf_bytes: bytes, replacements: Sequence[TextReplacement],
                            password: Optional[str] = None) -> InplaceResult:
    """Remove the original text and write ``new_text`` in its place."""
    import pymupdf as fitz

    if not replacements:
        return InplaceResult(pdf_bytes=pdf_bytes)

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    if doc.needs_pass and password:
        if not doc.authenticate(password):
            doc.close()
            raise ValueError("incorrect password")
    warnings: List[str] = []
    font_fallback = False
    applied = 0
    by_page: dict[int, List[TextReplacement]] = {}
    for rep in replacements:
        by_page.setdefault(rep.page, []).append(rep)

    try:
        for pno, reps in by_page.items():
            if pno < 0 or pno >= len(doc):
                warnings.append(f"page {pno + 1} does not exist")
                continue
            page = doc[pno]
            h = _page_height(page)
            jobs = []
            for rep in reps:
                hint = pdf_rect_to_fitz(rep.rect, h)
                if getattr(rep, "mode", "line") == "paragraph":
                    from waraq.core.reflow import spans_to_redact
                    rects = spans_to_redact(page, hint)
                else:
                    rects = _intersecting_span_rects(page, hint)
                union = rects[0]
                for r in rects[1:]:
                    union |= r
                # A little padding so descenders / marks are included.
                union = fitz.Rect(union.x0 - 1.0, union.y0 - 1.0,
                                  union.x1 + 1.0, union.y1 + 1.0)
                font_file, fb = _pick_font_file(page, hint, rep.family, rep.new_text)
                font_fallback = font_fallback or fb
                if fb:
                    warnings.append(
                        f"page {pno + 1}: original font could not be reused; "
                        f"used {font_file.stem}"
                    )
                jobs.append((union, rep, font_file))
            for union, rep, _ff in jobs:
                annot = page.add_redact_annot(union, fill=False, cross_out=False)
                # add_redact_annot may still set a default fill; clear it.
                try:
                    annot.set_colors(stroke=None, fill=None)
                    annot.update()
                except Exception:
                    pass
            page.apply_redactions(images=0, graphics=0, text=0)
            for union, rep, font_file in jobs:
                if not (rep.new_text or "").strip():
                    applied += 1
                    continue
                fontname = f"WQ{pno}_{applied}"
                if getattr(rep, "mode", "line") == "paragraph":
                    from waraq.core.reflow import write_paragraph
                    box = pdf_rect_to_fitz(rep.rect, h)
                    base = None
                    if getattr(rep, "first_baseline", 0):
                        base = h - float(rep.first_baseline)
                    align = (rep.align or "auto")
                    if align == "auto":
                        align = "right" if _has_arabic(rep.new_text) else "left"
                    info = write_paragraph(
                        page, box, rep.new_text, font_file,
                        size=max(4.0, float(rep.size) or 12.0),
                        color=rep.color or (0, 0, 0),
                        align=align,
                        leading=float(rep.leading or 0),
                        overflow=rep.overflow or "auto",
                        first_baseline=base,
                        first_indent=float(getattr(rep, "first_indent", 0) or 0),
                        fontname=fontname,
                    )
                    warnings.extend(info.get("warnings") or [])
                    applied += 1
                    continue
                page.insert_font(fontname=fontname, fontfile=str(font_file))
                shaped = _shape(rep.new_text)
                size = max(4.0, float(rep.size) or 12.0)
                box = fitz.Rect(union)
                # Give the box a little extra width so RTL lines fit.
                if box.x1 < page.rect.x1 - 8:
                    box.x1 = min(page.rect.x1 - 4, box.x1 + 12)
                color = rep.color or (0, 0, 0)
                align = fitz.TEXT_ALIGN_RIGHT if _has_arabic(rep.new_text) else fitz.TEXT_ALIGN_LEFT
                rc = -1
                used = size
                while used >= 4:
                    rc = page.insert_textbox(
                        box, shaped, fontname=fontname, fontsize=used,
                        color=color, align=align,
                    )
                    if rc >= 0:
                        break
                    used -= 0.5
                if rc < 0:
                    warnings.append(f"page {pno + 1}: new text did not fit the original box")
                applied += 1
        out = doc.tobytes(deflate=True, garbage=3)
    finally:
        doc.close()
    return InplaceResult(
        pdf_bytes=out,
        font_fallback=font_fallback,
        warnings=warnings,
        text_replacements=applied,
    )


def list_content_images(pdf_bytes: bytes, page: int, password: Optional[str] = None) -> List[dict]:
    """Return content-stream images on ``page`` with PDF-space (y-up) bboxes."""
    import pymupdf as fitz
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.needs_pass and password:
            doc.authenticate(password)
        if page < 0 or page >= len(doc):
            return []
        pg = doc[page]
        h = _page_height(pg)
        out = []
        for info in pg.get_image_info(xrefs=True):
            bbox = info.get("bbox")
            if not bbox:
                continue
            r = fitz.Rect(bbox)
            out.append({
                "xref": int(info.get("xref") or 0),
                "rect": fitz_rect_to_pdf(r, h),
                "width": int(info.get("width") or 0),
                "height": int(info.get("height") or 0),
                "cs": info.get("cs") or "",
            })
        return out
    finally:
        doc.close()



def _resolve_image_xref(pg, ed, h) -> Optional[int]:
    """Find the image to edit after a rewrite that may have changed xrefs."""
    import pymupdf as fitz
    infos = list(pg.get_image_info(xrefs=True))
    xrefs = {int(info.get("xref") or 0) for info in infos}
    if ed.xref and ed.xref in xrefs:
        return ed.xref
    if not ed.orig_rect:
        return None
    target = pdf_rect_to_fitz(ed.orig_rect, h)
    best = None
    best_score = 0.0
    for info in infos:
        bbox = info.get("bbox")
        if not bbox:
            continue
        box = fitz.Rect(bbox)
        inter = box & target
        if inter.is_empty:
            continue
        union = box | target
        area = float(union.get_area() or union.width * union.height or 1.0)
        score = float(inter.get_area() if hasattr(inter, "get_area") else inter.width * inter.height) / area
        if score > best_score:
            best_score = score
            best = int(info.get("xref") or 0)
    if best is not None and best_score >= 0.5:
        return best
    return None


def apply_image_edits(pdf_bytes: bytes, edits: Sequence[ImageEdit],
                      password: Optional[str] = None) -> InplaceResult:
    import pymupdf as fitz

    if not edits:
        return InplaceResult(pdf_bytes=pdf_bytes)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    if doc.needs_pass and password:
        if not doc.authenticate(password):
            doc.close()
            raise ValueError("incorrect password")
    warnings: List[str] = []
    applied = 0
    try:
        for ed in edits:
            if ed.page < 0 or ed.page >= len(doc):
                warnings.append(f"page {ed.page + 1} does not exist")
                continue
            pg = doc[ed.page]
            h = _page_height(pg)
            xref = _resolve_image_xref(pg, ed, h)
            if xref is None:
                warnings.append(f"image {ed.xref} not found on page {ed.page + 1}")
                continue
            if ed.action == "delete":
                try:
                    pg.delete_image(xref)
                    applied += 1
                except Exception as exc:
                    warnings.append(f"could not delete image {xref}: {exc}")
            elif ed.action == "replace":
                if not ed.image_path:
                    warnings.append("replace image is missing a file")
                    continue
                try:
                    # Keep the current bbox if no new_rect is given.
                    box = None
                    for info in pg.get_image_info(xrefs=True):
                        if int(info.get("xref") or 0) == xref:
                            box = fitz.Rect(info["bbox"])
                            break
                    if ed.new_rect:
                        box = pdf_rect_to_fitz(ed.new_rect, h)
                    if box is None:
                        warnings.append(f"image {xref} not found on page {ed.page + 1}")
                        continue
                    pg.delete_image(xref)
                    pg.insert_image(box, filename=ed.image_path)
                    applied += 1
                except Exception as exc:
                    warnings.append(f"could not replace image {xref}: {exc}")
            elif ed.action == "move":
                if not ed.new_rect:
                    warnings.append("move image is missing a rectangle")
                    continue
                try:
                    # Extract pixmap, delete, reinsert at the new rect.
                    pix = fitz.Pixmap(doc, xref)
                    dest = pdf_rect_to_fitz(ed.new_rect, h)
                    pg.delete_image(xref)
                    pg.insert_image(dest, pixmap=pix)
                    applied += 1
                except Exception as exc:
                    warnings.append(f"could not move image {xref}: {exc}")
            else:
                warnings.append(f"unknown image action {ed.action!r}")
        out = doc.tobytes(deflate=True, garbage=3)
    finally:
        doc.close()
    return InplaceResult(pdf_bytes=out, warnings=warnings, image_edits=applied)


def apply_all(pdf_bytes: bytes, text: Sequence[TextReplacement] = (),
              images: Sequence[ImageEdit] = (),
              password: Optional[str] = None) -> InplaceResult:
    """Apply image edits first (they use xrefs), then text replacements."""
    warnings: List[str] = []
    fb = False
    img_n = 0
    txt_n = 0
    data = pdf_bytes
    if images:
        r = apply_image_edits(data, images, password)
        data = r.pdf_bytes
        warnings.extend(r.warnings)
        img_n = r.image_edits
    if text:
        r = apply_text_replacements(data, text, password)
        data = r.pdf_bytes
        warnings.extend(r.warnings)
        fb = r.font_fallback
        txt_n = r.text_replacements
    return InplaceResult(
        pdf_bytes=data,
        font_fallback=fb,
        warnings=warnings,
        text_replacements=txt_n,
        image_edits=img_n,
    )
