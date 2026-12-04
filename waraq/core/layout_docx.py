"""PDF -> Word that keeps the page layout (tables, images, columns, fonts).

The layout engine is pdf2docx (MIT, Artifex).  On its own it writes Arabic
badly: PyMuPDF hands it glyphs in drawing order, so numbers come out
reversed (``٢٠٢٦`` -> ``٦٢٠٢``), Latin words inside Arabic jump to the wrong
place, harakat land on the wrong letter, and every paragraph is
left-to-right.  Waraq fixes that in two places:

1. **Text**: before pdf2docx builds its layout, every text block that has
   Arabic is rebuilt line by line with Waraq's own extractor (the one that
   scores CER 0.000-0.005 in ``docs/benchmark.md``): glyphs are sorted by x,
   marks attached to their base letter, word gaps restored, and the line is
   turned from visual into logical order.  Font, size, colour and
   bold/italic of each piece are kept.
2. **Direction**: when pdf2docx writes a paragraph whose text is Arabic,
   the paragraph and its runs are marked right-to-left (``w:bidi``,
   ``w:rtl``) and the indents/alignment are mirrored so the paragraph sits
   where it sat on the PDF page.  Two-column Arabic sections get a
   right-to-left section layout, so the right column is read first.

Scanned pages have no text layer; :func:`pdf_to_docx_layout` reports them so
the caller can fall back to OCR text.
"""
from __future__ import annotations

import contextlib
import logging
import re
import statistics
import threading
from pathlib import Path
from typing import Callable, List, Optional

from .arabic import has_arabic, is_arabic_char, visual_units_to_logical
from .errors import NeedsPasswordError, WaraqError, WrongPasswordError

_lock = threading.Lock()
_SETTINGS: dict = {}


class _G:
    """A PyMuPDF raw glyph shaped like the pdfminer char extract.py expects."""
    __slots__ = ("c", "x0", "x1", "y0", "y1", "size", "waraq_seq", "style", "span")

    def __init__(self, c, bbox, size, seq, style, span):
        self.c = c
        self.x0, self.y0, self.x1, self.y1 = bbox
        self.size = size
        self.waraq_seq = seq
        self.style = style
        self.span = span

    def get_text(self):
        return self.c


def _base_font(name):
    """Font name without the subset tag (``ABCDEF+``) or Word's ``+1`` suffix.

    Word/Acrobat often split one font into several subsets (``ArialUnicodeMS``
    for spaces and punctuation, ``ArialUnicodeMS+1`` for the Arabic letters).
    They are the same typeface and must not split a line into separate runs.
    """
    name = name or ""
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    return re.sub(r"\+\d+$", "", name)


def _style_key(span):
    return (_base_font(span.get("font")), round(span.get("size", 0), 1), span.get("flags", 0) & 0b10110,
            span.get("color", 0))


def _rows(glyphs):
    """Cluster glyphs into visual rows by vertical overlap (top -> bottom)."""
    gs = sorted(glyphs, key=lambda g: (g.y0 + g.y1) / 2)
    rows: List[list] = []
    for g in gs:
        for r in reversed(rows[-4:]):
            ry0 = min(x.y0 for x in r[:3]); ry1 = max(x.y1 for x in r[:3])
            ov = min(ry1, g.y1) - max(ry0, g.y0)
            if ov > 0.5 * min(ry1 - ry0, g.y1 - g.y0):
                r.append(g)
                break
        else:
            rows.append([g])
    return rows


def _segments(row, gap_factor=2.5):
    cs = sorted(row, key=lambda g: g.x0)
    size = statistics.median([g.size for g in cs]) or 10
    segs = [[cs[0]]]
    right = cs[0].x1
    for g in cs[1:]:
        if g.x0 - right > gap_factor * size:
            segs.append([g])
        else:
            segs[-1].append(g)
        right = max(right, g.x1)
    return segs


def _logical(glyphs, base):
    from .extract import _clean_arabic, _line_units

    units, _ = _line_units(glyphs)
    if not units:
        return ""
    raw = "".join(units)
    if not has_arabic(raw):
        return raw
    return _clean_arabic(visual_units_to_logical(units, base=base))


class _PdfminerChars:
    """Glyphs of one page as pdfminer reads them, in PyMuPDF (top-down) coordinates.

    pdfminer's glyph boxes and ToUnicode handling are what Waraq's Arabic
    extractor is tuned and benchmarked on (kashida, tanween, ligatures,
    unmapped shaping glyphs), so the text of each piece comes from here.
    PyMuPDF's own glyphs are only a fallback.
    """

    def __init__(self, chars, height):
        self.items = []
        for c in chars:
            y0, y1 = height - c.y1, height - c.y0
            self.items.append((c, (c.x0 + c.x1) / 2, (y0 + y1) / 2))
        self.used = set()

    def take(self, glyphs):
        x0 = min(g.x0 for g in glyphs); x1 = max(g.x1 for g in glyphs)
        y0 = min(g.y0 for g in glyphs); y1 = max(g.y1 for g in glyphs)
        size = max(g.size for g in glyphs)
        tol = 0.15 * size
        out = []
        for k, (c, cx, cy) in enumerate(self.items):
            if k in self.used:
                continue
            if x0 - tol <= cx <= x1 + tol and y0 - 0.5 * size <= cy <= y1 + 0.5 * size:
                out.append(c)
                self.used.add(k)
        return out


def _page_pdfminer_chars(path, password, pno):
    from pdfminer.high_level import extract_pages as pm_pages

    from .extract import _walk_chars

    for layout in pm_pages(str(path), password=password or "", page_numbers=[pno]):
        return _walk_chars(layout, [])
    return []


def _logical_from(run, provider, base):
    if provider is not None:
        pm = provider.take(run)
        if pm:
            t = _logical(pm, base)
            if t:
                return t
    return _logical(run, base)


def _style_runs(seg):
    """Contiguous (in x) pieces of one segment that share a text style."""
    cs = sorted(seg, key=lambda g: (g.x0 + g.x1) / 2)
    runs = [[cs[0]]]
    style = cs[0].style if cs[0].c.strip() else None     # style of the run's first visible glyph
    for g in cs[1:]:
        if not g.c.strip():
            runs[-1].append(g)                           # spaces never start a run
        elif style is None or g.style == style:
            runs[-1].append(g)
            style = g.style
        else:
            runs.append([g])
            style = g.style
    # glue tiny runs made only of marks/punctuation to the previous run
    out = []
    for r in runs:
        if out and all(not ch.isalnum() for g in r for ch in g.c):
            out[-1].extend(r)
        else:
            out.append(r)
    return out


def _span_dict(src_span, text, bbox, rtl):
    x0, y0, x1, y1 = bbox
    n = max(len(text), 1)
    w = (x1 - x0) / n
    chars = []
    for i, ch in enumerate(text):
        # RTL text: the first logical char is the rightmost one
        a = x1 - (i + 1) * w if rtl else x0 + i * w
        chars.append({"c": ch, "bbox": (a, y0, a + w, y1), "origin": (a, y1)})
    d = {k: v for k, v in src_span.items() if k not in ("chars", "text", "bbox")}
    d["bbox"] = (x0, y0, x1, y1)
    d["chars"] = chars
    return d


def fix_raw_blocks(blocks, page_rtl: bool, provider: Optional[_PdfminerChars] = None):
    """Rebuild Arabic text blocks of a PyMuPDF ``rawdict`` in logical order."""
    out = []
    for b in blocks:
        if b.get("type", 0) != 0:
            out.append(b)
            continue
        glyphs = []
        seq = 0
        horizontal = True
        for ln in b.get("lines", []):
            d = ln.get("dir", (1, 0))
            if abs(d[0] - 1) > 1e-3 or abs(d[1]) > 1e-3:
                horizontal = False
            for sp in ln.get("spans", []):
                st = _style_key(sp)
                for c in sp.get("chars", []):
                    glyphs.append(_G(c.get("c", ""), c["bbox"], sp.get("size", 10), seq, st, sp))
                    seq += 1
        if not horizontal or not any(is_arabic_char(g.c[:1] or " ") for g in glyphs):
            out.append(b)
            continue
        glyphs = [g for g in glyphs if g.y1 - g.y0 > 0.3]
        lines = []
        for row in _rows(glyphs):
            segs = _segments(row)
            for seg in segs:
                seg_ar = any(is_arabic_char(g.c[:1] or " ") for g in seg)
                base = "R" if (seg_ar and page_rtl) else None
                runs = _style_runs(seg)
                if len(runs) == 1:
                    pieces = [(runs[0], _logical_from(runs[0], provider, base))]
                else:
                    pieces = [(r, _logical_from(r, provider, base)) for r in runs]
                    if seg_ar:
                        pieces.reverse()          # logical order: right-most piece first
                spans = []
                for k, (r, text) in enumerate(pieces):
                    if not text:
                        continue
                    if spans and not text.startswith(" ") and not spans[-1]["chars"][-1]["c"].isspace():
                        prev = [g for g in pieces[k - 1][0] if g.c.strip()] or pieces[k - 1][0]
                        cur = [g for g in r if g.c.strip()] or r
                        gap = (min(g.x0 for g in prev) - max(g.x1 for g in cur)) if seg_ar else \
                              (min(g.x0 for g in cur) - max(g.x1 for g in prev))
                        if gap > 0.15 * r[0].size:
                            text = " " + text
                    bb = (min(g.x0 for g in r), min(g.y0 for g in r), max(g.x1 for g in r), max(g.y1 for g in r))
                    # the span that contributed most glyphs gives the style
                    src = max({id(g.span): g.span for g in r}.values(), key=lambda s: sum(1 for g in r if g.span is s))
                    spans.append(_span_dict(src, text, bb, seg_ar))
                if not spans:
                    continue
                if seg_ar and not spans[-1]["chars"][-1]["c"].isspace():
                    # pdf2docx joins wrapped lines without a separator; PDF lines usually carry it
                    last = spans[-1]
                    x0_, y0_, _, y1_ = last["bbox"]
                    last["chars"].append({"c": " ", "bbox": (x0_, y0_, x0_, y1_), "origin": (x0_, y1_)})
                bb = (min(s["bbox"][0] for s in spans), min(s["bbox"][1] for s in spans),
                      max(s["bbox"][2] for s in spans), max(s["bbox"][3] for s in spans))
                lines.append({"bbox": bb, "wmode": 0, "dir": (1.0, 0.0), "spans": spans, "waraq_rtl": seg_ar})
        if not lines:
            continue
        nb = dict(b)
        nb["lines"] = lines
        nb["bbox"] = (min(l["bbox"][0] for l in lines), min(l["bbox"][1] for l in lines),
                      max(l["bbox"][2] for l in lines), max(l["bbox"][3] for l in lines))
        out.append(nb)
    return out


def _page_is_rtl(blocks) -> bool:
    ar = la = 0
    for b in blocks:
        for ln in b.get("lines", []):
            for sp in ln.get("spans", []):
                for c in sp.get("chars", []):
                    ch = c.get("c", "")
                    if ch and is_arabic_char(ch[0]):
                        ar += 1
                    elif ch.isascii() and ch.isalpha():
                        la += 1
    return ar > 0 and ar >= 0.3 * (ar + la)


def _is_rtl_text(text: str) -> bool:
    """Paragraph direction by the first strong letter (Unicode bidi rule P2).

    Text without letters but with Arabic-Indic digits (a table cell "١٢٠٠")
    is treated as Arabic too.
    """
    for ch in text:
        if ch.isalpha():
            return is_arabic_char(ch)
    return any("\u0660" <= ch <= "\u0669" or "\u06f0" <= ch <= "\u06f9" for ch in text)


# ---------------------------------------------------------------- docx side
def _set_rtl_paragraph(p):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    ppr = p._p.get_or_add_pPr()
    if ppr.find(qn("w:bidi")) is None:
        # w:bidi must come early in pPr; after pStyle/keepNext... inserting after pStyle is safe
        bidi = OxmlElement("w:bidi")
        ps = ppr.find(qn("w:pStyle"))
        if ps is not None:
            ps.addnext(bidi)
        else:
            ppr.insert(0, bidi)
    # mirror indents: Word reads w:left/w:right of a bidi paragraph as start/end
    ind = ppr.find(qn("w:ind"))
    if ind is not None:
        l, r = ind.get(qn("w:left")), ind.get(qn("w:right"))
        for att, v in ((qn("w:left"), r), (qn("w:right"), l)):
            if v is None:
                if att in ind.attrib:
                    del ind.attrib[att]
            else:
                ind.set(att, v)
    jc = ppr.find(qn("w:jc"))
    if jc is not None:
        v = jc.get(qn("w:val"))
        # in a bidi paragraph "left" means the start (right) edge in Word and LibreOffice
        swap = {"left": "right", "right": "left", "start": "end", "end": "start"}
        if v in swap:
            jc.set(qn("w:val"), swap[v])
    # tab stops were measured from the left page edge; they are meaningless after mirroring
    tabs = ppr.find(qn("w:tabs"))
    if tabs is not None:
        ppr.remove(tabs)
    for r in p.runs:
        rpr = r._r.get_or_add_rPr()
        if rpr.find(qn("w:rtl")) is None:
            rpr.append(OxmlElement("w:rtl"))
        rf = rpr.find(qn("w:rFonts"))
        if rf is not None and rf.get(qn("w:ascii")) and not rf.get(qn("w:cs")):
            rf.set(qn("w:cs"), rf.get(qn("w:ascii")))
        sz = rpr.find(qn("w:sz"))
        if sz is not None and rpr.find(qn("w:szCs")) is None:
            szcs = OxmlElement("w:szCs")
            szcs.set(qn("w:val"), sz.get(qn("w:val")))
            sz.addnext(szcs)
        for tag in ("b", "i"):
            el = rpr.find(qn(f"w:{tag}"))
            cs = rpr.find(qn(f"w:{tag}Cs"))
            if el is None:
                continue
            if cs is None:
                cs = OxmlElement(f"w:{tag}Cs")
                el.addnext(cs)
            v = el.get(qn("w:val"))
            if v is not None:
                cs.set(qn("w:val"), v)


def _rtl_rows(block):
    """Right-to-left paragraph fixes before pdf2docx writes it.

    * pieces of one visual row: right piece first;
    * pdf2docx decides line breaks from the free space at the *right* end of a
      line, so every ragged Arabic line got a hard break and Word then wrapped
      it once more (a one-word line after each line).  Long lines lose the
      hard break and Word reflows the paragraph inside its width.
    """
    lines = list(block.lines)
    if len(lines) < 2:
        return
    width = max(block.bbox.width, 1)
    for ln in lines[:-1]:
        if ln.line_break and ln.bbox.width >= 0.6 * width:
            ln.line_break = 0
    rows, cur = [], [lines[0]]
    for ln in lines[1:]:
        a = cur[-1].bbox
        b = ln.bbox
        ov = min(a.y1, b.y1) - max(a.y0, b.y0)
        if ov > 0.5 * min(a.height, b.height) and not cur[-1].line_break:
            cur.append(ln)
        else:
            rows.append(cur)
            cur = [ln]
    rows.append(cur)
    if all(len(r) == 1 for r in rows):
        return
    new = []
    for r in rows:
        if len(r) > 1:
            brk = r[-1].line_break
            r = sorted(r, key=lambda l: -l.bbox.x1)
            for k, l in enumerate(r):
                l.tab_stop = 1 if k else 0
                l.line_break = 0
            r[-1].line_break = brk
        new.extend(r)
    block.lines._instances[:] = new


def _rtl_alignment(block, bbox, sep, left_thr, right_thr, center_thr):
    """Alignment and indents of a right-to-left paragraph, read from the right.

    pdf2docx measures paragraphs from the left: the ragged left edge of
    normal Arabic text makes it pick LEFT/JUSTIFY with a large hanging indent,
    and Word then pushes the lines off the page or wraps them early.  Here the
    start edge is the right one: the first-line indent is measured there and
    a ragged left edge gets no indent.  ``left_space``/``right_space`` stay in
    page (visual) terms; :func:`_set_rtl_paragraph` mirrors them later.
    """
    from pdf2docx.common.share import TextAlignment

    rows = block.lines.group_by_physical_rows()
    for row in rows:
        if any(row[i].bbox[0] - row[i - 1].bbox[2] >= sep for i in range(1, len(row))):
            return False                      # separate pieces in a row: keep pdf2docx's tab stops
    W = max(bbox[2] - bbox[0], 1)
    d_left = max(round(block.bbox[0] - bbox[0], 1), 0.0)
    d_right = max(round(bbox[2] - block.bbox[2], 1), 0.0)
    X0 = [min(l.bbox[0] for l in r) for r in rows]
    X1 = [max(l.bbox[2] for l in r) for r in rows]
    block.first_line_space = 0.0
    block.right_space = d_right
    if len(rows) == 1:
        if abs(d_left - d_right) / 2 < center_thr and d_left > 0.1 * W:
            block.alignment = TextAlignment.CENTER
            block.left_space = block.right_space = 0.0
        elif d_right <= 0.25 * W or d_right <= d_left:
            block.alignment = TextAlignment.RIGHT
            block.left_space = 0.0
        else:
            block.alignment = TextAlignment.LEFT
            block.left_space, block.right_space = d_left, 0.0
        return True
    r1 = X1[1:] if len(rows) >= 3 else X1        # the first line may be indented at the right
    l0 = X0[:-1]                                   # the last line is short at the left
    right_al = max(r1) - min(r1) <= right_thr
    left_al = max(l0) - min(l0) <= left_thr
    centers = [(a + b) / 2 for a, b in zip(X0, X1)]
    if right_al and left_al and len(l0) >= 2:
        block.alignment = TextAlignment.JUSTIFY
        block.left_space = max(d_left - 2.0, 0.0)
    elif max(centers) - min(centers) <= center_thr and not right_al:
        block.alignment = TextAlignment.CENTER
        block.left_space, block.right_space = max(d_left - 2.0, 0.0), max(d_right - 2.0, 0.0)
    elif left_al and not right_al:
        block.alignment = TextAlignment.LEFT
        block.left_space, block.right_space = d_left, 0.0
        return True
    else:
        block.alignment = TextAlignment.RIGHT
        # a ragged left edge is not an indent; keep one only for a clearly narrower box
        block.left_space = max(d_left - 0.1 * W, 0.0) if d_left > 0.3 * W else 0.0
    if len(rows) >= 2:
        fl = (max(r1) if len(rows) >= 3 else X1[1]) - X1[0]
        if abs(fl) > 1.5:
            # first line starts further left (indent) or further right (hanging)
            block.first_line_space = round(fl, 1)
            if fl < 0:                              # hanging: the other lines are indented
                block.right_space = d_right - fl
    return True


def _parse_section(self, **settings):
    """pdf2docx's ``RawPage.parse_section`` (MIT) with one change.

    pdf2docx drops back to one column when a row holds a short line in one
    column (the last line of a paragraph, or a right-aligned Arabic heading),
    which breaks a two-column page into pieces and can turn the rest into a
    borderless table.  Here such a row stays two-column when each part lies on
    its own side of the gutter already found above it.
    """
    from pdf2docx.common.Collection import Collection

    X0, Y0, X1, _ = self.working_bbox
    elements = Collection()
    elements.extend(self.blocks)
    elements.extend(self.shapes)
    if not elements:
        return
    lines = Collection()
    sections = []

    def close_section(num_col, elements, y_ref):
        if sections and sections[-1].num_cols == num_col == 1:
            column = sections[-1][0]
            column.union_bbox(elements)
            column.add_elements(elements)
        else:
            section = self._create_section(num_col, elements, (X0, X1), y_ref)
            if section:
                sections.append(section)

    def same_gutter(cols):
        prev = lines.group_by_columns()
        if len(prev) != 2:
            return False
        g0, g1 = prev[0].bbox[2], prev[1].bbox[0]
        return cols[0].bbox[2] <= g1 + 1.0 and cols[1].bbox[0] >= g0 - 1.0

    pre_num_col = 1
    current_num_col = 1
    y_ref = Y0
    for row in elements.group_by_rows():
        cols = row.group_by_columns()
        current_num_col = len(cols)
        if current_num_col > 2:
            current_num_col = 1
        elif current_num_col == 2:
            u0, v0, u1, v1 = cols[0].bbox
            m0, n0, m1, n1 = cols[1].bbox
            x0 = (u1 + m0) / 2.0
            c1, c2 = x0 - X0, X1 - x0
            w1, w2 = u1 - u0, m1 - m0
            f = 2.0
            if not 1 / f <= c1 / c2 <= f or w1 / c1 < 0.33 or w2 / c2 < 0.33:
                if not (pre_num_col == 2 and same_gutter(cols)):
                    current_num_col = 1
        if pre_num_col == 2 and current_num_col == 1:
            cols = lines.group_by_columns()
            pos = cols[0].bbox[2]
            if row.bbox[2] <= pos or row.bbox[0] > pos:
                current_num_col = 2
            else:
                x0, y0, x1, y1 = lines.bbox
                if y1 - y0 < settings["min_section_height"]:
                    pre_num_col = 1
        elif pre_num_col == 2 and current_num_col == 2:
            combine = Collection(lines)
            combine.extend(row)
            if len(combine.group_by_columns(sorted=False)) == 1:
                current_num_col = 1
        if current_num_col != pre_num_col:
            close_section(pre_num_col, lines, y_ref)
            if sections:
                y_ref = sections[-1][-1].bbox[3]
            lines = Collection(row)
            pre_num_col = current_num_col
        else:
            lines.extend(row)
    close_section(current_num_col, lines, y_ref)
    return sections


def merge_space_spans(blocks):
    """Glue whitespace-only spans to the span before them.

    Newer PyMuPDF returns each synthesized word space of a LaTeX/Ghostscript
    PDF (no space glyphs in the file) as its own span.  pdf2docx drops
    whitespace-only spans, so every word of such a line ran together
    ("bythenumberofstackedlayers").  Merged into the previous span the spaces
    survive.
    """
    n = 0
    for b in blocks:
        if b.get("type", 0) != 0:
            continue
        for ln in b.get("lines", []):
            spans = ln.get("spans", [])
            if len(spans) < 2:
                continue
            out = [spans[0]]
            for sp in spans[1:]:
                chars = sp.get("chars", [])
                prev = out[-1]
                if chars and prev.get("chars") and all(not c.get("c", "").strip() for c in chars):
                    prev["chars"] = list(prev["chars"]) + list(chars)
                    a, c = prev["bbox"], sp["bbox"]
                    prev["bbox"] = (min(a[0], c[0]), min(a[1], c[1]), max(a[2], c[2]), max(a[3], c[3]))
                    n += 1
                else:
                    out.append(sp)
            ln["spans"] = out
    return n


def drop_margin_stamps(blocks, width, height):
    """Remove rotated text that runs along the outer page margin.

    An arXiv-style stamp ("arXiv:1512.03385v1 [cs.CV] 10 Dec 2015") or a
    vertical "Draft" strip is drawn sideways in the margin; pdf2docx treats it
    as an extra column and squeezes the real first column into a strip a few
    letters wide.  Only narrow, tall, fully rotated blocks that lie in the
    outer 12% of the page are dropped; their count is reported.
    """
    keep, dropped = [], 0
    for b in blocks:
        lines = b.get("lines", []) if b.get("type", 0) == 0 else []
        if lines and all(abs(l.get("dir", (1, 0))[0]) < 0.2 for l in lines):
            x0, y0, x1, y1 = b["bbox"]
            if (x1 - x0) < 0.06 * width and (y1 - y0) > 0.2 * height and \
                    (x1 < 0.12 * width or x0 > 0.88 * width):
                dropped += 1
                continue
        keep.append(b)
    return keep, dropped


@contextlib.contextmanager
def _patched(state):
    from pdf2docx.layout.Section import Section
    from pdf2docx.page.RawPageFitz import RawPageFitz
    from pdf2docx.text.TextBlock import TextBlock

    orig_pre = RawPageFitz._preprocess_text
    orig_tb = TextBlock.make_docx
    orig_sec = Section.make_docx
    orig_hs = TextBlock.parse_horizontal_spacing
    from pdf2docx.page.RawPage import RawPage
    orig_ps = RawPage.parse_section

    def pre(self, **settings):
        blocks = orig_pre(self, **settings)
        try:
            state["space_spans"] += merge_space_spans(blocks)
            r = self.page_engine.rect
            blocks, n = drop_margin_stamps(blocks, r.width, r.height)
            state["margin_stamps"] += n
        except Exception:  # never lose a page over this
            logging.getLogger("waraq").debug("space merge failed", exc_info=True)
        rtl = _page_is_rtl(blocks)
        state["rtl_pages"] += int(rtl)
        if not any(is_arabic_char(c.get("c", " ")[:1] or " ") for b in blocks for l in b.get("lines", [])
                   for sp in l.get("spans", []) for c in sp.get("chars", [])):
            return blocks
        try:
            provider = None
            pg = self.page_engine
            if pg.rotation == 0 and pg.cropbox == pg.mediabox and state.get("src"):
                try:
                    provider = _PdfminerChars(
                        _page_pdfminer_chars(state["src"], state.get("password"), pg.number), pg.rect.height)
                except Exception:
                    provider = None
            return fix_raw_blocks(blocks, rtl, provider)
        except Exception:  # never lose a page over the Arabic fix
            logging.getLogger("waraq").exception("Arabic fix failed; page kept as pdf2docx read it")
            state["fix_errors"] += 1
            return blocks

    def hspacing(self, bbox, sep, wr, fr, lt, rt, ct):
        orig_hs(self, bbox, sep, wr, fr, lt, rt, ct)
        try:
            if self.is_horizontal_text and _is_rtl_text(self.text or "") and \
                    _rtl_alignment(self, bbox, sep, lt, rt, ct):
                self.lines.parse_line_break(bbox, wr, fr)
                self._waraq_rtl = True
        except Exception:  # keep pdf2docx's own spacing
            logging.getLogger("waraq").debug("rtl alignment failed", exc_info=True)

    def tb_make(self, p):
        rtl = _is_rtl_text(self.text or "")
        if rtl:
            _rtl_rows(self)
            from pdf2docx.common.share import TextAlignment

            if getattr(self, "_waraq_rtl", False):
                if self.first_line_space < 0:
                    # pdf2docx adds a hanging indent to the left indent, which becomes
                    # the end side once mirrored; _rtl_alignment already put it at the start
                    self.left_space += self.first_line_space
            elif self.alignment == TextAlignment.RIGHT:
                # right-aligned (normal) Arabic: the left edge is ragged, an indent
                # there only causes extra line breaks in Word
                self.left_space = 0.0
                if self.first_line_space < 0:
                    self.first_line_space = 0.0
        res = orig_tb(self, p)
        if rtl:
            _set_rtl_paragraph(p)
            state["rtl_paragraphs"] += 1
        return res

    def sec_make(self, doc):
        from docx.enum.text import WD_BREAK
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from pdf2docx.common.docx import set_columns

        txt = " ".join(t for c in self for b in c.blocks
                       for t in [getattr(b, "text", "")] if isinstance(t, str))
        rtl = _is_rtl_text(txt)
        sect = doc.sections[-1]
        sp = sect._sectPr
        bidi = sp.find(qn("w:bidi"))
        # the body sectPr is copied into the next section break, so clear what an earlier section set
        if bidi is not None and not (rtl and self.num_cols > 1):
            sp.remove(bidi)
        if self.num_cols < 2:
            return orig_sec(self, doc)
        if rtl:
            self._instances.reverse()        # right column first (reading order)
            sp.append(OxmlElement("w:bidi"))
            state["rtl_sections"] += 1
        widths = [c.bbox[2] - c.bbox[0] for c in self]
        if rtl:
            # Word numbers right-to-left columns from the right, LibreOffice from the
            # left; equal columns look the same in both
            widths = [sum(widths) / len(widths)] * len(widths)
        set_columns(sect, widths, self.space)
        # a column break, not a "next column" section break: Word and LibreOffice
        # both honour it, while LibreOffice ignores next-column section breaks
        for k, column in enumerate(self):
            if k:
                body = doc.element.body
                last = body[-2] if len(body) > 1 and body[-1].tag == qn("w:sectPr") else body[-1]
                if last.tag == qn("w:p"):
                    from docx.text.paragraph import Paragraph
                    par = Paragraph(last, doc._body)
                else:
                    par = doc.add_paragraph()
                par.add_run().add_break(WD_BREAK.COLUMN)
            column.make_docx(doc)

    RawPageFitz._preprocess_text = pre
    TextBlock.make_docx = tb_make
    Section.make_docx = sec_make
    TextBlock.parse_horizontal_spacing = hspacing
    RawPage.parse_section = _parse_section
    try:
        yield
    finally:
        RawPageFitz._preprocess_text = orig_pre
        TextBlock.make_docx = orig_tb
        Section.make_docx = orig_sec
        TextBlock.parse_horizontal_spacing = orig_hs
        RawPage.parse_section = orig_ps


@contextlib.contextmanager
def _small_glyphs():
    """Glyph boxes as tall as the font size, not the font's ascender/descender.

    Fonts such as Amiri declare a very tall line box (ascender 1.85 em); with
    those boxes pdf2docx writes an exact line height bigger than the table
    row, and Word/LibreOffice clip the cell text.
    """
    import pymupdf

    old = pymupdf.TOOLS.set_small_glyph_heights()
    pymupdf.TOOLS.set_small_glyph_heights(True)
    try:
        yield
    finally:
        pymupdf.TOOLS.set_small_glyph_heights(old)


def pdf_to_docx_layout(src, dst, password: Optional[str] = None, pages: Optional[List[int]] = None,
                       progress: Optional[Callable[[int, int], None]] = None) -> dict:
    """Convert ``src`` to ``dst`` keeping the layout.  ``pages`` are 0-based.

    Returns a small report: page count, Arabic pages, pages that look scanned.
    """
    import io

    import pymupdf
    from pdf2docx import Converter

    from .util import safe_write_bytes

    try:
        doc = pymupdf.open(str(src))
    except Exception as e:
        raise WaraqError(f"Not a valid PDF: {e}", "bad_pdf")
    if doc.needs_pass:
        if not password:
            raise NeedsPasswordError(str(src))
        if not doc.authenticate(password):
            raise WrongPasswordError(str(src))
    n = doc.page_count
    wanted = sorted(set(pages)) if pages is not None else list(range(n))
    scanned = []
    for i in wanted:
        pg = doc[i]
        if len(pg.get_text("text").strip()) < 15 and pg.get_images():
            scanned.append(i + 1)
    doc.close()

    state = {"src": str(src), "password": password, "rtl_pages": 0, "rtl_paragraphs": 0, "rtl_sections": 0, "fix_errors": 0, "space_spans": 0, "margin_stamps": 0}
    buf = io.BytesIO()
    log = logging.getLogger()
    old = log.level
    errors: List[str] = []

    class _Catch(logging.Handler):
        def emit(self, record):
            if record.levelno >= logging.ERROR:
                errors.append(record.getMessage())

    catch = _Catch()
    import warnings

    with _lock, _patched(state), warnings.catch_warnings(), _small_glyphs():
        warnings.simplefilter("ignore", FutureWarning)
        log.setLevel(logging.ERROR)
        log.addHandler(catch)
        try:
            cv = Converter(str(src), password=password)
            try:
                cv.convert(buf, pages=wanted, multi_processing=False, **_SETTINGS)
            finally:
                cv.close()
        except WaraqError:
            raise
        except Exception as e:
            raise WaraqError(f"Layout conversion failed: {e}", "convert_failed")
        finally:
            log.setLevel(old)
            log.removeHandler(catch)
    if errors:
        # pdf2docx skips a page it cannot build and only logs it; a missing page is worse than an error
        raise WaraqError("Layout conversion skipped a page: " + errors[0], "convert_failed")
    if progress:
        progress(len(wanted), len(wanted))
    safe_write_bytes(dst, buf.getvalue())
    state.pop("src", None); state.pop("password", None)
    return {"pages": len(wanted), "scanned_pages": scanned, **state}
