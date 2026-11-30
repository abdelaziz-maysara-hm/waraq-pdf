"""Watermarks and header/footer/Bates numbering for Waraq 0.5.0.

Applied with PyMuPDF on save. Text is shaped with arabic-reshaper + bidi
(the same path as in-place text). Image watermarks may be rotated at any
angle and given an opacity; clipping and exact z-order of existing page
content are not guaranteed when the mark is placed behind the page.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Tuple
import io

from .inplace import _font_path, _has_arabic, _shape
from .util import flat_pages

Color = Tuple[float, float, float]


@dataclass
class WatermarkSpec:
    kind: str = "text"  # "text" | "image"
    text: str = ""
    image_path: Optional[str] = None
    opacity: float = 0.3
    rotation: float = 45.0
    pages: str = "all"
    overlay: bool = True  # True = over content, False = behind
    size: float = 48.0
    family: str = "naskh"
    color: Color = (0.45, 0.45, 0.45)


@dataclass
class HeaderFooterSpec:
    header: str = ""
    footer: str = ""
    header_pos: str = "center"  # left | center | right
    footer_pos: str = "center"
    size: float = 10.0
    family: str = "naskh"
    color: Color = (0.0, 0.0, 0.0)
    bates_start: int = 1
    bates_prefix: str = ""
    bates_digits: int = 6
    pages: str = "all"
    margin: float = 28.0


def format_mark(template: str, page: int, pages: int, bates: str) -> str:
    """Replace {page}, {pages} and {bates} in a header/footer template."""
    if not template:
        return ""
    return (template.replace("{page}", str(page))
                    .replace("{pages}", str(pages))
                    .replace("{bates}", bates))


def bates_number(index: int, spec: HeaderFooterSpec) -> str:
    n = int(spec.bates_start) + index
    width = max(1, int(spec.bates_digits) or 1)
    return f"{spec.bates_prefix or ''}{n:0{width}d}"


def _install_font(page, family: str, text: str, tag: str) -> str:
    path = _font_path(family, text)
    page.insert_font(fontname=tag, fontfile=str(path))
    return tag


def _align(value: str) -> int:
    import pymupdf as fitz
    if value == "left":
        return fitz.TEXT_ALIGN_LEFT
    if value == "right":
        return fitz.TEXT_ALIGN_RIGHT
    return fitz.TEXT_ALIGN_CENTER


def _place_line(page, text: str, band, pos: str, fontname: str, size: float,
                color: Color, overlay: bool) -> None:
    """Write a single line into ``band`` (a fitz.Rect)."""
    import pymupdf as fitz
    if not (text or "").strip():
        return
    shaped = _shape(text)
    align = _align(pos)
    if _has_arabic(text) and pos == "left":
        # Arabic default is right-aligned unless the user picked a side.
        align = fitz.TEXT_ALIGN_LEFT
    used = max(6.0, float(size))
    rc = page.insert_textbox(
        band, shaped, fontname=fontname, fontsize=used, color=color,
        align=align, overlay=overlay,
    )
    # If the band was tight, shrink until the line fits.
    while rc < 0 and used >= 6:
        used -= 0.5
        rc = page.insert_textbox(
            band, shaped, fontname=fontname, fontsize=used, color=color,
            align=align, overlay=overlay,
        )


def _apply_watermark(page, spec: WatermarkSpec, pno: int) -> None:
    import pymupdf as fitz
    from PIL import Image as PILImage

    r = page.rect
    opacity = min(1.0, max(0.05, float(spec.opacity)))
    if spec.kind == "image":
        if not spec.image_path or not Path(spec.image_path).is_file():
            raise ValueError("watermark image is missing")
        im = PILImage.open(spec.image_path).convert("RGBA")
        rot = float(spec.rotation) or 0.0
        if rot % 360:
            im = im.rotate(-rot, expand=True, resample=PILImage.BICUBIC)
        a = im.split()[3].point(lambda p, o=opacity: int(p * o))
        im.putalpha(a)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        pix = fitz.Pixmap(buf.getvalue())
        # Centre on the page, keep a margin.
        max_w, max_h = r.width * 0.7, r.height * 0.7
        scale = min(max_w / max(pix.width, 1), max_h / max(pix.height, 1), 1.0)
        w, h = pix.width * scale, pix.height * scale
        box = fitz.Rect(r.x0 + (r.width - w) / 2, r.y0 + (r.height - h) / 2,
                        r.x0 + (r.width + w) / 2, r.y0 + (r.height + h) / 2)
        page.insert_image(box, pixmap=pix, overlay=bool(spec.overlay))
        return

    text = (spec.text or "").strip()
    if not text:
        return
    fontname = _install_font(page, spec.family, text, f"WMfont{pno}")
    shaped = _shape(text)
    center = fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
    # A generous box so a rotated line can fit; shrink the size if needed.
    box = fitz.Rect(r.x0 + 24, r.y0 + 80, r.x1 - 24, r.y1 - 80)
    angle = float(spec.rotation) or 0.0
    morph = (center, fitz.Matrix(angle)) if angle % 360 else None
    used = max(8.0, float(spec.size) or 48.0)
    rc = -1
    while used >= 8:
        rc = page.insert_textbox(
            box, shaped, fontname=fontname, fontsize=used, color=spec.color,
            fill_opacity=opacity, stroke_opacity=opacity,
            align=fitz.TEXT_ALIGN_CENTER, overlay=bool(spec.overlay),
            morph=morph,
        )
        if rc >= 0:
            break
        used -= 2


def _apply_header_footer(page, spec: HeaderFooterSpec, page_1: int,
                         page_count: int, index_in_range: int) -> None:
    import pymupdf as fitz

    bates = bates_number(index_in_range, spec)
    header = format_mark(spec.header, page_1, page_count, bates)
    footer = format_mark(spec.footer, page_1, page_count, bates)
    if not header and not footer:
        return
    r = page.rect
    m = max(8.0, float(spec.margin) or 28.0)
    sample = header or footer
    fontname = _install_font(page, spec.family, sample, f"HFfont{page_1}")
    size = max(6.0, float(spec.size) or 10.0)
    # A band tall enough for Arabic descenders / marks.
    band_h = max(18.0, size * 1.8)
    if header:
        band = fitz.Rect(m, r.y0 + 6, r.x1 - m, r.y0 + 6 + band_h)
        _place_line(page, header, band, spec.header_pos, fontname, size,
                    spec.color, overlay=True)
    if footer:
        band = fitz.Rect(m, r.y1 - 6 - band_h, r.x1 - m, r.y1 - 6)
        _place_line(page, footer, band, spec.footer_pos, fontname, size,
                    spec.color, overlay=True)


def apply_marks(pdf_bytes: bytes, watermark: Optional[WatermarkSpec] = None,
                header_footer: Optional[HeaderFooterSpec] = None,
                password: Optional[str] = None) -> bytes:
    """Stamp watermarks and/or header/footer/Bates onto the chosen pages."""
    import pymupdf as fitz

    if watermark is None and header_footer is None:
        return pdf_bytes
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.needs_pass and password:
            if not doc.authenticate(password):
                raise ValueError("incorrect password")
        n = len(doc)
        wm_pages = set(flat_pages(watermark.pages, n) if watermark else [])
        hf_pages = list(flat_pages(header_footer.pages, n) if header_footer else [])
        hf_index = {pno: i for i, pno in enumerate(hf_pages)}
        for pno in range(n):
            page = doc[pno]
            if pno in wm_pages and watermark is not None:
                _apply_watermark(page, watermark, pno)
            if pno in hf_index and header_footer is not None:
                _apply_header_footer(page, header_footer, pno + 1, n, hf_index[pno])
        return doc.tobytes(deflate=True, garbage=3)
    finally:
        doc.close()
