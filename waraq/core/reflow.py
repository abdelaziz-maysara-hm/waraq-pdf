"""Paragraph detection and wrap/rewrite for Waraq 0.6.0.

A paragraph is a run of lines that PyMuPDF already placed in one block,
or adjacent one-line blocks that share alignment, direction, type size and
line spacing and that look like a wrapped continuation (the previous line
fills the column). Independent short lines — even when they share a margin
and tight leading — stay separate.

On rewrite, logical text is wrapped to the original column, then each line
is shaped (arabic-reshaper + bidi) and drawn. Overflow never drops leftover
glyphs: the box may shrink the font, grow downward if there is room, or
grow only up to the next content and shrink to fit; a warning is recorded
if growth would overlap what sits below.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Iterable, List, Optional, Sequence, Tuple

import arabic_reshaper
from bidi.algorithm import get_display

from waraq.core.arabic import has_arabic
from waraq.core.inplace import (
    Color,
    Rect,
    _font_path,
    _pick_font_file,
    fitz_rect_to_pdf,
    pdf_rect_to_fitz,
)
from waraq.core.textsearch import readable

ALIGNMENTS = ("left", "center", "right", "justify")


@dataclass
class Paragraph:
    """One paragraph in PDF space (y-up)."""
    page: int
    rect: Rect
    text: str
    size: float
    color: Color = (0.0, 0.0, 0.0)
    family: str = "naskh"
    font_name: str = ""
    align: str = "left"
    leading: float = 16.0
    direction: str = "ltr"
    first_baseline: float = 0.0  # PDF y-up
    first_indent: float = 0.0
    line_rects: Tuple[Rect, ...] = field(default_factory=tuple)


def _shape_line(text: str) -> str:
    if not text:
        return text
    if has_arabic(text):
        return get_display(arabic_reshaper.reshape(text))
    return text


def _color_to_rgb(c) -> Color:
    if isinstance(c, (tuple, list)) and len(c) >= 3:
        vals = tuple(float(v) for v in c[:3])
        if max(vals) > 1.5:
            return tuple(v / 255.0 for v in vals)  # type: ignore[return-value]
        return vals  # type: ignore[return-value]
    if isinstance(c, int):
        return (((c >> 16) & 255) / 255.0, ((c >> 8) & 255) / 255.0, (c & 255) / 255.0)
    return (0.0, 0.0, 0.0)


def _family_from_font(name: str, text: str) -> str:
    key = (name or "").lower().replace(" ", "")
    if "notosans" in key and "arabic" not in key and not has_arabic(text):
        return "sans"
    return "naskh"


def _mode_edge(vals: Sequence[float], tol: float = 3.0) -> float:
    if not vals:
        return 0.0
    vals = sorted(float(v) for v in vals)
    best, best_n = vals[0], 0
    i = 0
    while i < len(vals):
        j = i + 1
        while j < len(vals) and vals[j] - vals[i] <= tol:
            j += 1
        if j - i >= best_n:
            cluster = vals[i:j]
            # Prefer the tighter, more populous cluster; on a tie, the later
            # (typically the shared margin) wins because we scan left-to-right
            # and overwrite when counts are equal or greater.
            best = cluster[len(cluster) // 2]
            best_n = j - i
        i = j
    return best


def _is_rtl_line(raw: str, bbox, right_margin_hint: Optional[float] = None) -> bool:
    text = readable(raw)
    if has_arabic(text):
        return True
    return False


def _line_records(page) -> List[dict]:
    import pymupdf as fitz

    h = float(page.rect.height)
    out: List[dict] = []
    for bi, block in enumerate(page.get_text("dict").get("blocks", []) or []):
        if block.get("type") != 0:
            continue
        for li, line in enumerate(block.get("lines", []) or []):
            spans = line.get("spans") or []
            raw = "".join(s.get("text") or "" for s in spans)
            if not raw.strip():
                continue
            bbox = fitz.Rect(line["bbox"])
            sizes = [float(s.get("size") or 0) for s in spans if s.get("size")]
            size = median(sizes) if sizes else max(8.0, bbox.height * 0.7)
            origin = None
            for s in spans:
                if s.get("origin"):
                    origin = s["origin"]
                    break
            color = _color_to_rgb(spans[0].get("color", 0) if spans else 0)
            font = (spans[0].get("font") or "") if spans else ""
            baseline_fitz = float(origin[1]) if origin else (bbox.y1 - size * 0.2)
            rec = {
                "block": bi,
                "li": li,
                "raw": raw,
                "text": readable(raw).strip(),
                "bbox": bbox,
                "pdf_rect": fitz_rect_to_pdf(bbox, h),
                "size": float(size),
                "color": color,
                "font": font,
                "baseline_fitz": baseline_fitz,
                "baseline_pdf": h - baseline_fitz,
            }
            rec["rtl"] = _is_rtl_line(raw, bbox)
            out.append(rec)
    out.sort(key=lambda r: (round(r["bbox"].y0, 1), r["bbox"].x0))
    return out


def _split_on_gaps(lines: List[dict]) -> List[List[dict]]:
    if not lines:
        return []
    if len(lines) == 1:
        return [lines]
    gaps = [lines[i + 1]["bbox"].y0 - lines[i]["bbox"].y1 for i in range(len(lines) - 1)]
    # Positive gap is white space between ink boxes; slight overlap is fine.
    pos = [g for g in gaps if g > 0] or [0.0]
    med = median(pos) if pos else 0.0
    size = median(L["size"] for L in lines) or 12.0
    chunks: List[List[dict]] = []
    cur = [lines[0]]
    for i, nxt in enumerate(lines[1:]):
        gap = lines[i + 1]["bbox"].y0 - lines[i]["bbox"].y1
        lead = nxt["baseline_fitz"] - lines[i]["baseline_fitz"]
        # A paragraph break is a gap clearly larger than the usual leading.
        if gap > max(1.8 * max(med, 0.5), 0.85 * size) and lead > 1.7 * size:
            chunks.append(cur)
            cur = [nxt]
        else:
            cur.append(nxt)
    chunks.append(cur)
    return chunks


def _can_merge(a: List[dict], b: List[dict]) -> bool:
    if not a or not b:
        return False
    last, first = a[-1], b[0]
    sa, sb = last["size"], first["size"]
    if min(sa, sb) <= 0 or abs(sa - sb) / max(sa, sb) > 0.2:
        return False
    size = (sa + sb) / 2.0
    # Vertical: next line should sit on single-spacing-ish leading.
    # Loose / double-spaced 1-line blocks (common in line-by-line
    # fixtures) stay separate; a typographic paragraph is tighter.
    gap = first["bbox"].y0 - last["bbox"].y1
    lead = first["baseline_fitz"] - last["baseline_fitz"]
    if lead <= 0 or lead > 1.85 * size:
        return False
    if gap > 0.85 * size:
        return False
    if len(a) >= 2:
        prev_lead = median(
            a[i + 1]["baseline_fitz"] - a[i]["baseline_fitz"] for i in range(len(a) - 1)
        )
        if abs(lead - prev_lead) > 0.45 * size:
            return False
    # Compatible column: a shared right edge (RTL or mixed) or a shared
    # left edge (LTR). An English last line of a mixed AR/EN paragraph
    # must still join if it sits on the same RTL right margin.
    slack_edge = 3.5
    right_aligned = abs(last["bbox"].x1 - first["bbox"].x1) <= slack_edge
    a_lefts = [L["bbox"].x0 for L in a]
    body_left = min(a_lefts)
    left_aligned = (
        abs(first["bbox"].x0 - body_left) <= slack_edge
        or abs(first["bbox"].x0 - last["bbox"].x0) <= slack_edge
    )
    rtlish = last["rtl"] or first["rtl"]
    if rtlish and not right_aligned:
        return False
    if not rtlish and not left_aligned:
        return False

    last_w = last["bbox"].x1 - last["bbox"].x0
    a_w = max(L["bbox"].x1 - L["bbox"].x0 for L in a)
    b_w = first["bbox"].x1 - first["bbox"].x0
    slack = max(14.0, 0.10 * max(a_w, b_w, 1.0))
    # The last line of `a` must already fill `a`'s own column, otherwise it
    # is a short line (end of a previous paragraph or a stand-alone line).
    if (a_w - last_w) > slack:
        return False
    if len(a) == 1 and b_w > a_w + slack:
        # Next line is wider: `a` was not a full line of this column.
        return False
    return True


def _merge_groups(groups: List[List[dict]]) -> List[List[dict]]:
    if not groups:
        return []
    groups = sorted(groups, key=lambda g: (g[0]["bbox"].y0, g[0]["bbox"].x0))
    merged: List[List[dict]] = [groups[0]]
    for g in groups[1:]:
        if _can_merge(merged[-1], g):
            merged[-1] = merged[-1] + g
        else:
            merged.append(g)
    return merged


def _alignment(lines: List[dict], col_x0: float, col_x1: float, rtl: bool) -> str:
    width = col_x1 - col_x0
    if width <= 1:
        return "right" if rtl else "left"
    body = lines
    last_w = lines[-1]["bbox"].x1 - lines[-1]["bbox"].x0
    if len(lines) >= 2 and last_w < 0.92 * width:
        body = lines[:-1]
    left_slacks = [L["bbox"].x0 - col_x0 for L in body]
    right_slacks = [col_x1 - L["bbox"].x1 for L in body]
    avg_l = sum(left_slacks) / len(body)
    avg_r = sum(right_slacks) / len(body)
    fullish = all((L["bbox"].x1 - L["bbox"].x0) >= 0.94 * width for L in body)
    # Need two already-full body lines; a single long line plus a short
    # last line is just a wrapped / ragged paragraph, not evidence of justify.
    if fullish and len(body) >= 2 and avg_l <= 3.5 and avg_r <= 3.5:
        return "justify"
    if avg_l <= 3.0 and avg_r > 8.0:
        return "left"
    if avg_r <= 3.0 and avg_l > 8.0:
        return "right"
    if abs(avg_l - avg_r) <= 6.0 and avg_l > 4.0:
        return "center"
    return "right" if rtl else "left"


def _paragraph_from_lines(page_no: int, lines: List[dict], page_height: float) -> Paragraph:
    rtl = sum(1 for L in lines if L["rtl"]) >= max(1, (len(lines) + 1) // 2)
    if rtl:
        col_x1 = _mode_edge([L["bbox"].x1 for L in lines], 3.0)
        col_x0 = min(L["bbox"].x0 for L in lines)
        # Keep a little padding if the mode is inside the ink.
        col_x1 = max(col_x1, max(L["bbox"].x1 for L in lines))
    else:
        col_x0 = _mode_edge([L["bbox"].x0 for L in lines], 3.0)
        col_x1 = max(L["bbox"].x1 for L in lines)
        col_x0 = min(col_x0, min(L["bbox"].x0 for L in lines))
    y0 = min(L["bbox"].y0 for L in lines)
    y1 = max(L["bbox"].y1 for L in lines)
    import pymupdf as fitz
    box = fitz.Rect(col_x0, y0, col_x1, y1)
    text = " ".join(L["text"] for L in lines if L["text"])
    size = median(L["size"] for L in lines)
    if len(lines) >= 2:
        leading = median(
            lines[i + 1]["baseline_fitz"] - lines[i]["baseline_fitz"]
            for i in range(len(lines) - 1)
        )
    else:
        leading = max(size * 1.3, lines[0]["bbox"].height)
    color = lines[0]["color"]
    font_name = lines[0]["font"]
    indent = 0.0
    if not rtl and len(lines) >= 2:
        body_left = min(L["bbox"].x0 for L in lines[1:])
        if lines[0]["bbox"].x0 > body_left + 4:
            indent = lines[0]["bbox"].x0 - body_left
            col_x0 = body_left
            box = fitz.Rect(col_x0, y0, col_x1, y1)
    elif rtl and len(lines) >= 2:
        body_right = max(L["bbox"].x1 for L in lines[1:])
        if body_right - lines[0]["bbox"].x1 > 4:
            indent = body_right - lines[0]["bbox"].x1
    align = _alignment(lines, box.x0, box.x1, rtl)
    return Paragraph(
        page=page_no,
        rect=fitz_rect_to_pdf(box, page_height),
        text=text,
        size=float(size),
        color=color,
        family=_family_from_font(font_name, text),
        font_name=font_name,
        align=align,
        leading=float(leading),
        direction="rtl" if rtl else "ltr",
        first_baseline=float(lines[0]["baseline_pdf"]),
        first_indent=float(indent),
        line_rects=tuple(L["pdf_rect"] for L in lines),
    )



def _fill_logical_text(pdf_bytes: bytes, page_no: int, lines: List[dict],
                       password: Optional[str] = None) -> None:
    """Overwrite line['text'] with pypdfium logical Unicode in each line box.

    PyMuPDF often returns Arabic presentation forms; visual_to_logical does
    not always invert those, but PDFium's text page does.
    """
    import pypdfium2 as pdfium
    from waraq.core import textsearch as TS

    if not lines:
        return
    doc = pdfium.PdfDocument(pdf_bytes, password=password)
    try:
        pg = doc[page_no]
        tp = pg.get_textpage()
        try:
            full = TS.page_text(tp)
            n = len(full)
            boxes = []
            for i in range(n):
                try:
                    boxes.append(tp.get_charbox(i))
                except Exception:
                    boxes.append(None)
            for rec in lines:
                l, b, r, t = rec["pdf_rect"]
                chars = []
                for i, ch in enumerate(full):
                    cb = boxes[i]
                    if not cb:
                        continue
                    cx, cy = (cb[0] + cb[2]) / 2.0, (cb[1] + cb[3]) / 2.0
                    if (l - 1.5) <= cx <= (r + 1.5) and (b - 1.5) <= cy <= (t + 1.5):
                        chars.append(ch)
                rec["text"] = " ".join(TS.readable("".join(chars)).split())
        finally:
            tp.close()
        pg.close()
    finally:
        doc.close()


def detect_paragraphs(pdf_bytes: bytes, page: int = 0,
                      password: Optional[str] = None) -> List[Paragraph]:
    """Return paragraphs on ``page`` (0-based) in PDF y-up coordinates."""
    import pymupdf as fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.needs_pass and password:
            if not doc.authenticate(password):
                raise ValueError("incorrect password")
        if page < 0 or page >= len(doc):
            return []
        pg = doc[page]
        lines = _line_records(pg)
        _fill_logical_text(pdf_bytes, page, lines, password)
        by_block: dict[int, List[dict]] = {}
        order: List[int] = []
        for ln in lines:
            if ln["block"] not in by_block:
                order.append(ln["block"])
                by_block[ln["block"]] = []
            by_block[ln["block"]].append(ln)
        groups: List[List[dict]] = []
        for bi in order:
            groups.extend(_split_on_gaps(by_block[bi]))
        groups = _merge_groups(groups)
        h = float(pg.rect.height)
        return [_paragraph_from_lines(page, g, h) for g in groups if g]
    finally:
        doc.close()


def paragraph_at(paragraphs: Sequence[Paragraph], x: float, y: float,
                 tol: float = 4.0) -> Optional[Paragraph]:
    """The paragraph under PDF-space point ``(x, y)`` (y-up), if any."""
    hits: List[Tuple[float, Paragraph]] = []
    for p in paragraphs:
        l, b, r, t = p.rect
        if (l - tol) <= x <= (r + tol) and (b - tol) <= y <= (t + tol):
            cx, cy = (l + r) / 2.0, (b + t) / 2.0
            d = (x - cx) ** 2 + (y - cy) ** 2
            hits.append((d, p))
            continue
        for lr in p.line_rects:
            l, b, r, t = lr
            if (l - tol) <= x <= (r + tol) and (b - tol) <= y <= (t + tol):
                hits.append((0.0, p))
                break
    if not hits:
        return None
    hits.sort(key=lambda it: it[0])
    return hits[0][1]


def text_in_rect(pdf_bytes: bytes, rect: Rect, page: int = 0,
                 password: Optional[str] = None) -> str:
    """Logical text whose character boxes fall inside ``rect`` (PDF y-up)."""
    import pypdfium2 as pdfium
    from waraq.core import textsearch as TS

    doc = pdfium.PdfDocument(pdf_bytes, password=password)
    try:
        pg = doc[page]
        tp = pg.get_textpage()
        try:
            full = TS.page_text(tp)
            l, b, r, t = rect
            chars = []
            for i, ch in enumerate(full):
                try:
                    cb = tp.get_charbox(i)
                except Exception:
                    continue
                cx, cy = (cb[0] + cb[2]) / 2.0, (cb[1] + cb[3]) / 2.0
                if (l - 1.5) <= cx <= (r + 1.5) and (b - 1.5) <= cy <= (t + 1.5):
                    chars.append(ch)
            return " ".join(TS.readable("".join(chars)).split())
        finally:
            tp.close()
        pg.close()
    finally:
        doc.close()


def measure_line(font, size: float, logical: str) -> float:
    visual = _shape_line(logical)
    return float(font.text_length(visual, fontsize=size)) if visual else 0.0


def wrap_text(text: str, font, size: float, width: float,
              first_indent: float = 0.0) -> List[str]:
    """Wrap logical ``text`` to ``width`` (first line may be narrower by indent)."""
    words = (text or "").split()
    if not words:
        return []
    lines: List[List[str]] = []
    cur: List[str] = []
    first = True

    def limit() -> float:
        w = width - (first_indent if first and not lines else 0.0)
        return max(8.0, w)

    def width_of(ws: List[str]) -> float:
        return measure_line(font, size, " ".join(ws))

    for w in words:
        if not cur:
            cur = [w]
            continue
        trial = cur + [w]
        if width_of(trial) <= limit() + 0.6:
            cur = trial
        else:
            lines.append(cur)
            first = False
            cur = [w]
    if cur:
        lines.append(cur)
    return [" ".join(ws) for ws in lines]


def content_limit_y(page, box, min_gap: float = 2.5) -> float:
    """Largest fitz y1 ``box`` can grow to without hitting other content.

    Content whose centroid lies inside ``box`` is treated as the paragraph
    itself and ignored. The page bottom minus a small margin is the cap.
    """
    import pymupdf as fitz

    limit = float(page.rect.y1) - 4.0
    target = fitz.Rect(box)
    for block in page.get_text("dict").get("blocks", []) or []:
        bb = fitz.Rect(block["bbox"])
        if bb.x1 <= target.x0 + 1 or bb.x0 >= target.x1 - 1:
            continue
        cx, cy = (bb.x0 + bb.x1) / 2.0, (bb.y0 + bb.y1) / 2.0
        if target.x0 <= cx <= target.x1 and target.y0 <= cy <= target.y1:
            continue
        overlap = bb & target
        if not overlap.is_empty and overlap.get_area() > 0.55 * min(bb.get_area() or 1, target.get_area() or 1):
            continue
        if bb.y0 >= target.y1 - 1.0:
            limit = min(limit, bb.y0 - min_gap)
        elif bb.y0 < target.y1 and bb.y1 > target.y1:
            # Already protrudes past the bottom; do not grow.
            limit = min(limit, target.y1)
    return max(limit, float(target.y1))


def spans_to_redact(page, hint, pad: float = 1.0):
    """Span boxes whose centroid falls inside the (padded) paragraph hint."""
    import pymupdf as fitz

    target = fitz.Rect(hint)
    padded = fitz.Rect(target.x0 - pad, target.y0 - pad, target.x1 + pad, target.y1 + pad)
    rects = []
    for block in page.get_text("dict").get("blocks", []) or []:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []) or []:
            for span in line.get("spans", []) or []:
                sb = fitz.Rect(span["bbox"])
                cx, cy = (sb.x0 + sb.x1) / 2.0, (sb.y0 + sb.y1) / 2.0
                if padded.x0 <= cx <= padded.x1 and padded.y0 <= cy <= padded.y1:
                    rects.append(sb)
    return rects or [padded]


def _font_metrics(font, size: float) -> Tuple[float, float]:
    # ascender is typically ~1.0, descender is negative.
    ascent = max(0.6, float(getattr(font, "ascender", 0.8) or 0.8)) * size
    descent = abs(min(-0.2, float(getattr(font, "descender", -0.25) or -0.25))) * size
    # Amiri reports a very deep descender; keep a usable but not huge ink box.
    descent = min(descent, 0.45 * size)
    return ascent, descent


def write_paragraph(page, box, text: str, font_file: Path, size: float,
                    color: Color = (0.0, 0.0, 0.0), align: str = "left",
                    leading: float = 0.0, overflow: str = "auto",
                    first_baseline: Optional[float] = None,
                    first_indent: float = 0.0,
                    fontname: str = "WQpara") -> dict:
    """Wrap and draw ``text`` into ``box`` (fitz, y-down). Never clips glyphs.

    Returns dict with warnings, used_size, used_rect, lines (logical).
    ``first_baseline`` is fitz y of the first baseline, if known.
    """
    import pymupdf as fitz

    warnings: List[str] = []
    text = " ".join((text or "").split())
    used_rect = fitz.Rect(box)
    if not text:
        return {"warnings": warnings, "used_size": size, "used_rect": used_rect, "lines": []}

    font = fitz.Font(fontfile=str(font_file))
    page.insert_font(fontname=fontname, fontfile=str(font_file))
    size = max(4.0, float(size) or 12.0)
    orig_size = size
    leading = float(leading) if leading and leading > 0 else size * 1.3
    orig_lead = leading
    align = align if align in ALIGNMENTS else ("right" if has_arabic(text) else "left")
    overflow = overflow if overflow in ("auto", "shrink", "grow") else "auto"
    width = max(8.0, used_rect.width)
    safe_y1 = content_limit_y(page, used_rect)
    color = color or (0.0, 0.0, 0.0)

    def layout(fs: float, lead: float, box_y1: float):
        ascent, descent = _font_metrics(font, fs)
        lines = wrap_text(text, font, fs, width, first_indent=first_indent)
        if not lines:
            return lines, used_rect.y0, lead, ascent, descent, 0.0
        lead = max(lead, ascent + descent + 0.4)
        if first_baseline and abs(fs - orig_size) < 0.05:
            base0 = float(first_baseline)
        else:
            base0 = used_rect.y0 + ascent
        # Keep the first baseline from running past the top.
        if base0 < used_rect.y0 + 0.5 * ascent:
            base0 = used_rect.y0 + ascent
        needed = base0 + max(0, len(lines) - 1) * lead + descent
        return lines, base0, lead, ascent, descent, needed

    def fits(needed: float, box_y1: float) -> bool:
        return needed <= box_y1 + 0.4

    lines, base0, lead, ascent, descent, needed = layout(size, leading, used_rect.y1)

    def shrink_to(box_y1: float) -> None:
        nonlocal size, leading, lines, base0, lead, ascent, descent, needed
        used = size
        lead_now = leading
        best = None
        while used >= 4.0:
            scale = used / orig_size
            lead_now = max(used * 1.05, orig_lead * scale)
            cand = layout(used, lead_now, box_y1)
            if fits(cand[5], box_y1):
                best = (used, lead_now, cand)
                break
            used -= 0.4
        if best is None:
            # Last resort: smallest size, still draw every line (no clip).
            used = 4.0
            lead_now = max(used * 1.05, orig_lead * (used / orig_size))
            cand = layout(used, lead_now, box_y1)
            warnings.append("overflow_forced")
            best = (used, lead_now, cand)
        size, leading, (lines, base0, lead, ascent, descent, needed) = best[0], best[1], best[2]
        if size + 0.05 < orig_size:
            warnings.append("overflow_shrunk")

    if not fits(needed, used_rect.y1):
        room = safe_y1 - used_rect.y1
        if overflow == "shrink":
            shrink_to(used_rect.y1)
        elif overflow == "grow":
            if needed <= safe_y1 + 0.4:
                used_rect.y1 = max(used_rect.y1, needed)
                warnings.append("overflow_grown")
            else:
                if room > 1.0:
                    used_rect.y1 = safe_y1
                    warnings.append("overflow_overlap")
                    warnings.append("overflow_grown")
                    if not fits(needed, used_rect.y1):
                        shrink_to(used_rect.y1)
                else:
                    warnings.append("overflow_overlap")
                    shrink_to(used_rect.y1)
        else:  # auto: grow when there is room, otherwise shrink
            if needed <= safe_y1 + 0.4:
                used_rect.y1 = max(used_rect.y1, needed)
                warnings.append("overflow_grown")
            else:
                if room > 1.0:
                    used_rect.y1 = safe_y1
                    warnings.append("overflow_overlap")
                    if not fits(needed, used_rect.y1):
                        shrink_to(used_rect.y1)
                else:
                    # No room to grow; shrink inside the original rect.
                    if safe_y1 <= used_rect.y1 + 0.5:
                        # Content sits immediately below.
                        warnings.append("overflow_overlap")
                    shrink_to(used_rect.y1)

    # Draw.
    n = len(lines)
    for i, logical in enumerate(lines):
        visual = _shape_line(logical)
        if not visual:
            continue
        y = base0 + i * lead
        w = measure_line(font, size, logical)
        x0 = used_rect.x0
        # First-line indent (LTR left / RTL right).
        indent = first_indent if i == 0 else 0.0
        if align == "left":
            x = x0 + indent
        elif align == "right":
            x = used_rect.x1 - w - indent
        elif align == "center":
            x = x0 + indent + (used_rect.width - indent - w) / 2.0
        else:  # justify
            words = logical.split()
            last_line = i == n - 1
            if last_line or len(words) < 2:
                x = x0 + indent if not has_arabic(logical) else (used_rect.x1 - w - indent)
                # Prefer the paragraph alignment for a short last line.
                if align == "justify":
                    if has_arabic(text):
                        x = used_rect.x1 - w
                    else:
                        x = x0
                page.insert_text(
                    (x, y), visual, fontname=fontname, fontsize=size, color=color,
                )
                continue
            # Distribute leftover space between words. Draw each word already
            # shaped on its own so mixed AR/EN stays readable; leftover is
            # applied as a constant gap in visual left-to-right order.
            inner_w = used_rect.width - indent
            # Shape the whole line, then split on spaces in visual order.
            vis_words = visual.split(" ")
            word_w = [float(font.text_length(vw, fontsize=size)) if vw else 0.0 for vw in vis_words]
            text_w = sum(word_w)
            spaces = max(1, len(vis_words) - 1)
            leftover = max(0.0, inner_w - text_w)
            gap = leftover / spaces
            space_w = float(font.text_length(" ", fontsize=size))
            cursor = x0 + indent
            for k, vw in enumerate(vis_words):
                if vw:
                    page.insert_text(
                        (cursor, y), vw, fontname=fontname, fontsize=size, color=color,
                    )
                cursor += word_w[k] + (space_w + gap if k < len(vis_words) - 1 else 0.0)
            continue
        page.insert_text((x, y), visual, fontname=fontname, fontsize=size, color=color)

    last_y = base0 + max(0, n - 1) * lead + descent
    used_rect.y1 = max(used_rect.y1, last_y)
    # Unique warnings, keep order.
    seen = set()
    uniq = []
    for w in warnings:
        if w not in seen:
            seen.add(w)
            uniq.append(w)
    return {
        "warnings": uniq,
        "used_size": size,
        "used_rect": used_rect,
        "lines": lines,
        "needed": needed,
    }


def make_sample_pdf(dest: Optional[Path] = None) -> bytes:
    """Build the AR/EN paragraph fixture used by unit tests and the GUI drive."""
    import pymupdf as fitz
    from waraq.core.fonts import assets_dir

    fonts = assets_dir() / "fonts"
    noto = fonts / "NotoSans-Regular.ttf"
    amiri = fonts / "Amiri-Regular.ttf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    en = (
        "Waraq English reflow sample begins here. This paragraph is several "
        "lines long so that wrapping can be checked after an edit. The original "
        "wording mentions lantern-oak uniquely."
    )
    en_just = (
        "Justified English sample paragraph fills each body line almost to the "
        "edges, except the last line which is shorter. Unique token: copper-quince."
    )
    ar = (
        "هذه فقرة عربية تجريبية لإعادة التدفق في برنامج ورق. تتكون من عدة أسطر "
        "حتى يمكن التحقق من ترتيب الكلمات بعد التعديل. الكلمة الفريدة هنا هي مشكاة-الزيتون."
    )
    mixed = (
        "برنامج Waraq يعمل offline ويخلط العربية with English inside one "
        "paragraph for mixed-script wrapping. Unique: MixedTokenX."
    )
    overflow_seed = (
        "Overflow seed starts here and already fills a few lines of this tight "
        "box so a longer edit must shrink. Unique: overflow-kestrel."
    )
    grow_seed = (
        "Grow seed starts here with two short lines only. Unique: grow-halyard."
    )

    # English left-aligned
    en_box = fitz.Rect(72, 60, 400, 150)
    write_paragraph(page, en_box, en, noto, 12, align="left", leading=16,
                    overflow="grow", fontname="WQen")
    page.insert_font(fontname="WQlbl", fontfile=str(noto))
    page.insert_text((72, 168), "BELOW-EN-MARKER", fontname="WQlbl", fontsize=10)

    # Arabic RTL
    ar_box = fitz.Rect(200, 200, 530, 310)
    write_paragraph(page, ar_box, ar, amiri, 14, align="right", leading=22,
                    overflow="grow", fontname="WQar")
    page.insert_font(fontname="WQarlbl", fontfile=str(amiri))
    # Label is Arabic, shape it.
    page.insert_text((330, 330), _shape_line("تحت-الفقرة-العربية"),
                     fontname="WQarlbl", fontsize=11)

    # Mixed
    mix_box = fitz.Rect(72, 360, 500, 440)
    write_paragraph(page, mix_box, mixed, amiri, 13, align="right", leading=20,
                    overflow="grow", fontname="WQmix")

    # Justified English
    just_box = fitz.Rect(72, 470, 420, 545)
    write_paragraph(page, just_box, en_just, noto, 12, align="justify", leading=16,
                    overflow="grow", fontname="WQjust")

    # Overflow seed: a few lines in a tight box, marker immediately below.
    ov_box = fitz.Rect(72, 580, 300, 628)
    write_paragraph(page, ov_box, overflow_seed, noto, 11, align="left", leading=15,
                    overflow="shrink", fontname="WQov")
    page.insert_text((72, 642), "BELOW-OVERFLOW-MARKER", fontname="WQlbl", fontsize=10)

    # Grow seed: plenty of empty space under it (page bottom is free).
    grow_box = fitz.Rect(72, 700, 320, 736)
    write_paragraph(page, grow_box, grow_seed, noto, 11, align="left", leading=15,
                    overflow="grow", fontname="WQgrow")

    data = doc.tobytes(deflate=True, garbage=3)
    if dest is not None:
        Path(dest).write_bytes(data)
    doc.close()
    return data
