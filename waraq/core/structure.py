"""Links, form-field creation, and bookmarks for Waraq 0.5.0.

Applied with PyMuPDF on save, after in-place text/image edits. Link and
field identity after a rewrite falls back to the original rectangle (xrefs
often change). Signature fields created here are empty placeholders, not
cryptographic signatures.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from .inplace import fitz_rect_to_pdf, pdf_rect_to_fitz

Rect = Tuple[float, float, float, float]


@dataclass
class LinkEdit:
    action: str  # add | update | delete
    page: int
    rect: Rect
    kind: str = "uri"  # uri | goto
    uri: str = ""
    dest_page: int = 0  # 0-based
    orig_rect: Optional[Rect] = None


@dataclass
class FieldEdit:
    action: str  # add | update | delete
    page: int
    rect: Rect
    kind: str = "text"  # text | checkbox | radio | choice | signature
    name: str = ""
    options: List[str] = field(default_factory=list)
    value: object = ""
    multiline: bool = False
    orig_rect: Optional[Rect] = None
    orig_name: str = ""


# One bookmark: level is 1-based (PyMuPDF set_toc), page is 0-based.
Bookmark = Tuple[int, str, int]


def _page_height(page) -> float:
    return float(page.rect.height)


def list_links(pdf_bytes: bytes, page: int, password: Optional[str] = None) -> List[dict]:
    """Return links on ``page`` with PDF-space (y-up) rectangles."""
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
        for i, link in enumerate(pg.get_links() or []):
            kind = "uri" if link.get("kind") == fitz.LINK_URI else (
                "goto" if link.get("kind") == fitz.LINK_GOTO else "other"
            )
            box = link.get("from")
            if box is None:
                continue
            item = {
                "index": i,
                "kind": kind,
                "rect": fitz_rect_to_pdf(fitz.Rect(box), h),
                "uri": link.get("uri") or "",
                "dest_page": int(link["page"]) if link.get("page") is not None else 0,
            }
            out.append(item)
        return out
    finally:
        doc.close()


def _find_link(page, ed: LinkEdit, h: float):
    import pymupdf as fitz
    target = pdf_rect_to_fitz(ed.orig_rect or ed.rect, h)
    best = None
    best_score = 0.0
    for link in page.get_links() or []:
        box = link.get("from")
        if box is None:
            continue
        box = fitz.Rect(box)
        inter = box & target
        if inter.is_empty:
            continue
        union = box | target
        area = float(union.width * union.height) or 1.0
        score = float(inter.width * inter.height) / area
        if score > best_score:
            best_score = score
            best = link
    if best is not None and best_score >= 0.5:
        return best
    return None


def _link_dict(ed: LinkEdit, h: float):
    import pymupdf as fitz
    info = {
        "kind": fitz.LINK_URI if ed.kind == "uri" else fitz.LINK_GOTO,
        "from": pdf_rect_to_fitz(ed.rect, h),
    }
    if ed.kind == "uri":
        info["uri"] = ed.uri or ""
    else:
        info["page"] = int(ed.dest_page)
        info["to"] = fitz.Point(0, 0)
    return info


def apply_links(doc, edits: Sequence[LinkEdit]) -> int:
    applied = 0
    for ed in edits:
        if ed.page < 0 or ed.page >= len(doc):
            continue
        page = doc[ed.page]
        h = _page_height(page)
        if ed.action == "add":
            page.insert_link(_link_dict(ed, h))
            applied += 1
        elif ed.action in ("update", "delete"):
            found = _find_link(page, ed, h)
            if found is None:
                continue
            page.delete_link(found)
            if ed.action == "update":
                page.insert_link(_link_dict(ed, h))
            applied += 1
    return applied


_FIELD_TYPES = {
    "text": "PDF_WIDGET_TYPE_TEXT",
    "checkbox": "PDF_WIDGET_TYPE_CHECKBOX",
    "radio": "PDF_WIDGET_TYPE_RADIOBUTTON",
    "choice": "PDF_WIDGET_TYPE_COMBOBOX",
    "signature": "PDF_WIDGET_TYPE_SIGNATURE",
}


def _widgets(page):
    try:
        return list(page.widgets() or [])
    except Exception:
        return []


def _find_widget(page, ed: FieldEdit, h: float):
    import pymupdf as fitz
    name = ed.orig_name or ed.name
    cand = [w for w in _widgets(page) if (w.field_name or "") == name]
    if not cand and name:
        cand = _widgets(page)
    target = pdf_rect_to_fitz(ed.orig_rect or ed.rect, h)
    best = None
    best_score = 0.0
    for w in cand:
        box = fitz.Rect(w.rect)
        inter = box & target
        if inter.is_empty and (w.field_name or "") == name and len(cand) == 1:
            return w
        if inter.is_empty:
            continue
        union = box | target
        area = float(union.width * union.height) or 1.0
        score = float(inter.width * inter.height) / area
        if score > best_score:
            best_score = score
            best = w
    if best is not None and (best_score >= 0.4 or (best.field_name or "") == name):
        return best
    if len(cand) == 1 and (cand[0].field_name or "") == name:
        return cand[0]
    return None


def _configure_widget(w, ed: FieldEdit, fitz):
    w.rect = pdf_rect_to_fitz(ed.rect, w.rect.height if False else 0)  # placeholder, fixed below


def _make_widget(page, ed: FieldEdit, h: float):
    import pymupdf as fitz
    w = fitz.Widget()
    w.field_name = ed.name or "field"
    w.field_type = getattr(fitz, _FIELD_TYPES.get(ed.kind, "PDF_WIDGET_TYPE_TEXT"))
    w.rect = pdf_rect_to_fitz(ed.rect, h)
    w.text_fontsize = 11
    if ed.kind == "text":
        w.field_value = "" if ed.value is None else str(ed.value)
        if ed.multiline:
            try:
                w.field_flags = int(getattr(w, "field_flags", 0) or 0) | (1 << 12)
            except Exception:
                pass
    elif ed.kind == "checkbox":
        w.field_value = bool(ed.value)
    elif ed.kind == "choice":
        opts = [str(o) for o in (ed.options or []) if str(o).strip()]
        if opts:
            w.choice_values = opts
        if ed.value:
            w.field_value = str(ed.value)
        elif opts:
            w.field_value = opts[0]
    elif ed.kind == "radio":
        # field_value is the export name of this button, or "Off".
        export = (ed.options[0] if ed.options else ed.name) or "Yes"
        if ed.value in (True, export) or (isinstance(ed.value, str) and ed.value == export):
            w.field_value = export
        else:
            w.field_value = export  # each radio needs its own export; selection is "Off"/"value"
            # If this is the unselected button, still set an export then Off:
            try:
                w.button_caption = export
            except Exception:
                pass
            if not ed.value:
                w.field_value = "Off"
                # Keep a unique on-state by setting it first then Off is unreliable;
                # set field_value to the export name always for add of a group member
                # if options provided use each option as that button's value.
        if ed.options:
            w.field_value = ed.options[0] if ed.value in (True, ed.options[0], "") or ed.value == ed.options[0] else "Off"
            # Prefer explicit export:
            w.field_value = ed.options[0]
            if ed.value not in (True, ed.options[0]) and ed.value != ed.options[0]:
                # We'll add one widget per option in apply_fields instead.
                pass
    elif ed.kind == "signature":
        w.field_value = ""
    page.add_widget(w)
    return w


def apply_fields(doc, edits: Sequence[FieldEdit]) -> int:
    """Create, update or delete AcroForm widgets.

    A radio FieldEdit with several ``options`` adds one button per option
    under the same field name.
    """
    import pymupdf as fitz
    applied = 0
    for ed in edits:
        if ed.page < 0 or ed.page >= len(doc):
            continue
        page = doc[ed.page]
        h = _page_height(page)
        if ed.action == "add":
            if ed.kind == "radio" and len(ed.options or []) >= 2:
                # Lay the extra buttons out horizontally inside the given rect.
                l, b, r, t = ed.rect
                n = len(ed.options)
                width = (r - l) / n
                selected = str(ed.value) if ed.value not in (None, "", False, True) else ed.options[0]
                for i, opt in enumerate(ed.options):
                    slot = FieldEdit(
                        action="add", page=ed.page,
                        rect=(l + i * width, b, l + (i + 1) * width, t),
                        kind="radio", name=ed.name, options=[opt],
                        value=opt if opt == selected else "",
                    )
                    w = fitz.Widget()
                    w.field_name = ed.name
                    w.field_type = fitz.PDF_WIDGET_TYPE_RADIOBUTTON
                    w.rect = pdf_rect_to_fitz(slot.rect, h)
                    w.field_value = opt if opt == selected else "Off"
                    if w.field_value == "Off":
                        # Must still record the on-state name.
                        try:
                            w.field_value = opt
                            page.add_widget(w)
                            # turn off after creation if we can
                            created = _widgets(page)[-1]
                            created.field_value = "Off"
                            created.update()
                        except Exception:
                            page.add_widget(w)
                    else:
                        page.add_widget(w)
                applied += 1
                continue
            _make_widget(page, ed, h)
            applied += 1
        elif ed.action in ("update", "delete"):
            found = _find_widget(page, ed, h)
            if found is None:
                # delete by name across the page
                if ed.action == "delete":
                    name = ed.orig_name or ed.name
                    removed = 0
                    for w in list(_widgets(page)):
                        if (w.field_name or "") == name:
                            page.delete_widget(w)
                            removed += 1
                    if removed:
                        applied += 1
                continue
            if ed.action == "delete":
                name = found.field_name
                # delete every widget of a radio group on this page
                if ed.kind == "radio" or found.field_type == fitz.PDF_WIDGET_TYPE_RADIOBUTTON:
                    for w in list(_widgets(page)):
                        if w.field_name == name:
                            page.delete_widget(w)
                else:
                    page.delete_widget(found)
                applied += 1
            else:
                found.rect = pdf_rect_to_fitz(ed.rect, h)
                if ed.name:
                    found.field_name = ed.name
                if ed.kind == "text":
                    found.field_value = "" if ed.value is None else str(ed.value)
                elif ed.kind == "checkbox":
                    found.field_value = bool(ed.value)
                elif ed.kind == "choice" and ed.options:
                    found.choice_values = [str(o) for o in ed.options]
                    if ed.value:
                        found.field_value = str(ed.value)
                try:
                    found.update()
                except Exception:
                    pass
                applied += 1
    return applied


def apply_bookmarks(doc, toc: Sequence[Bookmark]) -> None:
    """Replace the document outline. ``page`` in each item is 0-based."""
    items = []
    n = len(doc)
    for level, title, page in toc:
        lvl = max(1, int(level))
        p1 = min(max(int(page) + 1, 1), n) if n else 1
        items.append([lvl, title or "", p1])
    # set_toc requires that a level does not jump by more than 1.
    cleaned = []
    prev = 0
    for lvl, title, p1 in items:
        if not cleaned:
            lvl = 1
        elif lvl > prev + 1:
            lvl = prev + 1
        cleaned.append([lvl, title, p1])
        prev = lvl
    doc.set_toc(cleaned)


def apply_structure(pdf_bytes: bytes,
                    links: Sequence[LinkEdit] = (),
                    fields: Sequence[FieldEdit] = (),
                    bookmarks: Optional[Sequence[Bookmark]] = None,
                    password: Optional[str] = None) -> bytes:
    import pymupdf as fitz
    if not links and not fields and bookmarks is None:
        return pdf_bytes
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.needs_pass and password:
            if not doc.authenticate(password):
                raise ValueError("incorrect password")
        if fields:
            apply_fields(doc, fields)
        if links:
            apply_links(doc, links)
        if bookmarks is not None:
            apply_bookmarks(doc, bookmarks)
        return doc.tobytes(deflate=True, garbage=3)
    finally:
        doc.close()
