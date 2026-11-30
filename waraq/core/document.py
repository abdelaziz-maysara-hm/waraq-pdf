"""The document behind the viewer / editor.

Pages are a list of immutable ``PageRef`` (which source page, extra
rotation, annotations).  Every edit replaces that list, so undo/redo are
just snapshots.  Rendering uses PDFium on the untouched source bytes;
editor annotations are drawn on top by the GUI and only written into a PDF
by ``save`` (pikepdf), as real PDF annotations.
"""
from __future__ import annotations

import io
import os
import uuid
import zlib
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import annots as A
from . import forms as F
from .errors import NeedsPasswordError, WaraqError, WrongPasswordError
from .geom import PageGeom
from .inplace import ImageEdit, InplaceResult, TextReplacement, apply_all, list_content_images as _list_images
from .marks import HeaderFooterSpec, WatermarkSpec, apply_marks
from .structure import Bookmark, FieldEdit, LinkEdit, apply_structure, list_links as _list_links


def _uid() -> str:
    return uuid.uuid4().hex[:10]


@dataclass(frozen=True)
class PageRef:
    src: str                     # source key ("main", "ins1", ...) or "blank"
    index: int = 0               # page index inside the source
    rot: int = 0                 # extra clockwise rotation saved with the file
    annots: Tuple[A.Annot, ...] = ()
    size: Tuple[float, float] = (595.0, 842.0)   # blank pages only
    uid: str = field(default_factory=_uid)


class Source:
    def __init__(self, key: str, path: Optional[str], raw: bytes, password: Optional[str]):
        self.key = key
        self.path = path
        self.raw = raw
        self.password = password
        self.encrypted = False
        self.render_bytes = raw
        self.pdf = None          # pypdfium2 document
        self.forms = False

    def open_pdfium(self, init_forms: bool = False):
        import pypdfium2 as pdfium

        try:
            self.pdf = pdfium.PdfDocument(self.render_bytes,
                                          password=None if self.render_bytes is not self.raw else self.password)
        except pdfium.PdfiumError as e:
            msg = str(e).lower()
            if "password" in msg:
                if self.password:
                    raise WrongPasswordError(str(self.path))
                raise NeedsPasswordError(str(self.path))
            raise WaraqError(f"Cannot open {self.path}: {e}", "bad_pdf", path=str(self.path))
        if init_forms:
            try:
                if self.pdf.get_formtype():
                    self.pdf.init_forms()
                    self.forms = True
            except Exception:
                self.forms = False

    def close(self):
        try:
            if self.pdf is not None:
                self.pdf.close()
        except Exception:
            pass
        self.pdf = None


def _open_pikepdf(raw: bytes, password: Optional[str], path):
    import pikepdf

    try:
        return pikepdf.open(io.BytesIO(raw), password=password or "")
    except pikepdf.PasswordError:
        if password:
            raise WrongPasswordError(str(path))
        raise NeedsPasswordError(str(path))
    except Exception as e:
        raise WaraqError(f"Not a valid PDF: {path} ({e})", "bad_pdf", path=str(path))


class Document:
    MAX_UNDO = 200

    def __init__(self, path, password: Optional[str] = None):
        self.path = str(path)
        p = Path(path)
        if not p.exists():
            raise WaraqError(f"File not found: {path}", "not_found", path=str(path))
        raw = p.read_bytes()
        if b"%PDF" not in raw[:2048]:
            raise WaraqError(f"Not a valid PDF: {path}", "bad_pdf", path=str(path))
        self.password = password
        main = Source("main", self.path, raw, password)
        pk = _open_pikepdf(raw, password, path)
        main.encrypted = bool(pk.is_encrypted)
        self.fields: List[F.Field] = []
        try:
            self.fields = F.list_fields(pk)
        except Exception:
            self.fields = []
        imported: Dict[int, List[A.Annot]] = {}
        for i, pg in enumerate(pk.pages):
            got = A.read_waraq_annotations(pg)
            if got:
                imported[i] = got
        if imported or main.encrypted:
            # PDFium renders a copy without Waraq's own annotations (they are
            # drawn - and edited - from the model) and without encryption.
            A.strip_waraq_annotations(pk)
            buf = io.BytesIO()
            pk.save(buf)
            main.render_bytes = buf.getvalue()
        n = len(pk.pages)
        pk.close()
        main.open_pdfium(init_forms=bool(self.fields))
        self.sources: Dict[str, Source] = {"main": main}
        self.pages: List[PageRef] = [PageRef("main", i, annots=tuple(imported.get(i, ()))) for i in range(n)]
        self.form_values: Dict[str, object] = {}
        self.content_edits: List[ImageEdit] = []
        self.watermark: Optional[WatermarkSpec] = None
        self.header_footer: Optional[HeaderFooterSpec] = None
        self.link_edits: List[LinkEdit] = []
        self.field_edits: List[FieldEdit] = []
        self.bookmarks: Optional[List[Bookmark]] = None  # None = leave existing outline
        self.last_inplace: Optional[InplaceResult] = None
        self._undo: List[tuple] = []
        self._redo: List[tuple] = []
        self.dirty = False
        self._tp_cache: "OrderedDict[Tuple[str, int], tuple]" = OrderedDict()
        self._text_cache: Dict[Tuple[str, int], str] = {}
        self._ins = 0
        self.listeners: List[Callable[[str], None]] = []

    # ------------------------------------------------------------------
    @property
    def name(self) -> str:
        return Path(self.path).name

    def __len__(self):
        return len(self.pages)

    def close(self):
        self._drop_textpages()
        for s in self.sources.values():
            s.close()

    def _notify(self, what: str):
        for cb in list(self.listeners):
            try:
                cb(what)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # geometry & rendering
    # ------------------------------------------------------------------
    def _src_page_info(self, ref: PageRef):
        if ref.src == "blank":
            return (0.0, 0.0, ref.size[0], ref.size[1]), 0
        pdf = self.sources[ref.src].pdf
        page = pdf[ref.index]
        try:
            box = page.get_bbox()
            rot = page.get_rotation()
        finally:
            page.close()
        return box, rot

    def page_box(self, i: int):
        """(crop box, total saved rotation) of page i."""
        ref = self.pages[i]
        box, rot = self._box_cache(ref)
        return box, (rot + ref.rot) % 360

    def _box_cache(self, ref: PageRef):
        key = (ref.src, ref.index) if ref.src != "blank" else ("blank", ref.uid)
        c = getattr(self, "_boxes", None)
        if c is None:
            c = self._boxes = {}
        if key not in c:
            c[key] = self._src_page_info(ref)
        return c[key]

    def geom(self, i: int, scale: float = 1.0, view_rot: int = 0) -> PageGeom:
        box, rot = self.page_box(i)
        return PageGeom(box[0], box[1], box[2], box[3], (rot + view_rot) % 360, scale)

    def display_size(self, i: int, view_rot: int = 0) -> Tuple[float, float]:
        """Page size in points as displayed (after rotation)."""
        return self.geom(i, 1.0, view_rot).display_size()

    def render(self, i: int, scale: float, view_rot: int = 0, draw_annots: bool = True):
        """PIL image of page i as stored (no editor annotations)."""
        from PIL import Image

        ref = self.pages[i]
        g = self.geom(i, scale, view_rot)
        w, h = g.display_size()
        if ref.src == "blank":
            return Image.new("RGB", (max(1, round(w)), max(1, round(h))), "white")
        src = self.sources[ref.src]
        page = src.pdf[ref.index]
        try:
            bm = page.render(scale=scale, rotation=(ref.rot + view_rot) % 360, draw_annots=draw_annots,
                             may_draw_forms=src.forms)
            img = bm.to_pil()
        finally:
            page.close()
        return img

    # ------------------------------------------------------------------
    # text
    # ------------------------------------------------------------------
    def _drop_textpages(self):
        for tp, pg in self._tp_cache.values():
            try:
                tp.close()
                pg.close()
            except Exception:
                pass
        self._tp_cache.clear()

    def textpage(self, i: int):
        ref = self.pages[i]
        if ref.src == "blank":
            return None
        key = (ref.src, ref.index)
        if key in self._tp_cache:
            self._tp_cache.move_to_end(key)
            return self._tp_cache[key][0]
        pg = self.sources[ref.src].pdf[ref.index]
        tp = pg.get_textpage()
        self._tp_cache[key] = (tp, pg)
        while len(self._tp_cache) > 24:
            _, (otp, opg) = self._tp_cache.popitem(last=False)
            try:
                otp.close()
                opg.close()
            except Exception:
                pass
        return tp

    def page_text(self, i: int) -> str:
        from .textsearch import page_text

        ref = self.pages[i]
        if ref.src == "blank":
            return ""
        key = (ref.src, ref.index)
        if key not in self._text_cache:
            self._text_cache[key] = page_text(self.textpage(i))
        return self._text_cache[key]

    def search_page(self, i: int, query: str):
        """List of matches on page i; each match is a list of PDF rects."""
        from .textsearch import find_all, range_rects

        tp = self.textpage(i)
        if tp is None:
            return []
        return [range_rects(tp, a, n) for a, n in find_all(self.page_text(i), query)]

    def outline(self):
        """[(level, title, page position or None)] for the bookmarks panel.

        Levels are 0-based, matching pypdfium. When the user has edited the
        outline in this session, that list is returned instead of the file's.
        """
        if self.bookmarks is not None:
            return [(max(0, lv - 1), title, page) for lv, title, page in self.bookmarks]
        out = []
        pos = {}
        for k, ref in enumerate(self.pages):
            if ref.src == "main" and ref.index not in pos:
                pos[ref.index] = k
        try:
            for item in self.sources["main"].pdf.get_toc(max_depth=12):
                idx = None
                try:
                    dest = item.get_dest()
                    idx = dest.get_index() if dest is not None else None
                except Exception:
                    idx = None
                out.append((item.level, item.get_title(), pos.get(idx) if idx is not None else None))
        except Exception:
            pass
        return out

    # ------------------------------------------------------------------
    # undo / redo
    # ------------------------------------------------------------------
    def _snapshot(self):
        return (tuple(self.pages), dict(self.form_values), tuple(self.content_edits),
                self.watermark, self.header_footer, tuple(self.link_edits),
                tuple(self.field_edits), None if self.bookmarks is None else list(self.bookmarks))

    def _push(self):
        self._undo.append(self._snapshot())
        if len(self._undo) > self.MAX_UNDO:
            self._undo.pop(0)
        self._redo.clear()
        self.dirty = True

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def _restore(self, snap):
        pages, vals, edits, wm, hf, links, fields, bms = snap
        self.pages = list(pages)
        self.form_values = vals
        self.content_edits = list(edits)
        self.watermark = wm
        self.header_footer = hf
        self.link_edits = list(links)
        self.field_edits = list(fields)
        self.bookmarks = None if bms is None else list(bms)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        snap = self._undo.pop()
        self._restore(snap)
        self.dirty = True
        self._notify("undo")
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        snap = self._redo.pop()
        self._restore(snap)
        self.dirty = True
        self._notify("redo")
        return True

    # ------------------------------------------------------------------
    # annotations
    # ------------------------------------------------------------------
    def add_annot(self, i: int, a: A.Annot) -> A.Annot:
        self._push()
        ref = self.pages[i]
        self.pages[i] = replace(ref, annots=ref.annots + (a,))
        self._notify("annots")
        return a

    def update_annot(self, i: int, a: A.Annot, record: bool = True):
        ref = self.pages[i]
        if record:
            self._push()
        self.pages[i] = replace(ref, annots=tuple(a if x.id == a.id else x for x in ref.annots))
        self._notify("annots")

    def remove_annot(self, i: int, annot_id: str):
        ref = self.pages[i]
        if not any(x.id == annot_id for x in ref.annots):
            return
        self._push()
        self.pages[i] = replace(ref, annots=tuple(x for x in ref.annots if x.id != annot_id))
        self._notify("annots")

    def add_annots_bulk(self, add: Dict[int, Sequence[A.Annot]]):
        """Add many annotations (on several pages) as one undo step."""
        if not add:
            return
        self._push()
        for i, items in add.items():
            ref = self.pages[i]
            self.pages[i] = replace(ref, annots=ref.annots + tuple(items))
        self._notify("annots")

    def find_annot(self, i: int, annot_id: str) -> Optional[A.Annot]:
        for a in self.pages[i].annots:
            if a.id == annot_id:
                return a
        return None

    def annot_count(self) -> int:
        return sum(len(p.annots) for p in self.pages)

    # ------------------------------------------------------------------
    # page operations
    # ------------------------------------------------------------------
    def rotate_pages(self, idx: Sequence[int], delta: int):
        self._push()
        for i in idx:
            r = self.pages[i]
            self.pages[i] = replace(r, rot=(r.rot + delta) % 360)
        self._notify("pages")

    def delete_pages(self, idx: Sequence[int]):
        keep = [p for k, p in enumerate(self.pages) if k not in set(idx)]
        if not keep:
            raise WaraqError("The result would have no pages", "no_pages")
        self._push()
        dropped = set(idx)
        inv = {}
        new_i = 0
        for old in range(len(keep) + len(dropped)):
            if old in dropped:
                continue
            inv[old] = new_i
            new_i += 1
        self.pages = keep
        self._remap_image_edits(lambda pg: inv.get(pg))
        self._remap_structure(lambda pg: inv.get(pg))
        self._notify("pages")

    def move_page(self, i: int, to: int):
        if i == to or not (0 <= to < len(self.pages)):
            return
        self._push()
        n = len(self.pages)
        order = list(range(n))
        order.insert(to, order.pop(i))
        inv = {old: new for new, old in enumerate(order)}
        p = self.pages.pop(i)
        self.pages.insert(to, p)
        self._remap_image_edits(lambda pg: inv.get(pg))
        self._remap_structure(lambda pg: inv.get(pg))
        self._notify("pages")

    def duplicate_page(self, i: int):
        self._push()
        p = self.pages[i]
        self.pages.insert(i + 1, replace(p, uid=_uid()))
        self._notify("pages")

    def insert_blank(self, at: int, size: Optional[Tuple[float, float]] = None):
        if size is None:
            if self.pages:
                k = min(max(at - 1, 0), len(self.pages) - 1)
                w, h = self.display_size(k)
                size = (w, h)
            else:
                size = (595.0, 842.0)
        self._push()
        self.pages.insert(at, PageRef("blank", 0, size=tuple(size)))
        self._notify("pages")

    def insert_pdf(self, at: int, path, password: Optional[str] = None) -> int:
        raw = Path(path).read_bytes()
        self._ins += 1
        key = f"ins{self._ins}"
        src = Source(key, str(path), raw, password)
        pk = _open_pikepdf(raw, password, path)
        src.encrypted = bool(pk.is_encrypted)
        if src.encrypted:
            buf = io.BytesIO()
            pk.save(buf)
            src.render_bytes = buf.getvalue()
        n = len(pk.pages)
        pk.close()
        src.open_pdfium()
        self.sources[key] = src
        self._push()
        for k in range(n):
            self.pages.insert(at + k, PageRef(key, k))
        self._notify("pages")
        return n

    # ------------------------------------------------------------------
    # forms
    # ------------------------------------------------------------------
    def field_value(self, name: str):
        if name in self.form_values:
            return self.form_values[name]
        for f in self.fields:
            if f.name == name:
                return f.value
        return None

    def set_field(self, name: str, value):
        if self.field_value(name) == value:
            return
        self._push()
        self.form_values[name] = value
        self._notify("forms")

    def widgets_on(self, i: int):
        """[(field, widget)] shown on page position i."""
        ref = self.pages[i]
        if ref.src != "main":
            return []
        out = []
        for f in self.fields:
            for w in f.widgets:
                if w.page == ref.index:
                    out.append((f, w))
        return out

    # ------------------------------------------------------------------
    # saving
    # ------------------------------------------------------------------
    def build(self, flatten: bool = False, page_positions: Optional[Sequence[int]] = None,
              redact_dpi: int = 200, progress: Optional[Callable[[int, int], None]] = None):
        """Return (pikepdf.Pdf, encryption) with every change applied."""
        import pikepdf

        main = self.sources["main"]
        pdf = _open_pikepdf(main.raw, main.password, self.path)
        A.strip_waraq_annotations(pdf)
        orig = list(pdf.pages)
        orig_annots = [list(pg.obj.get("/Annots", []) or []) for pg in orig]
        used = set()
        others = {}
        positions = list(range(len(self.pages))) if page_positions is None else list(page_positions)
        if self.form_values and page_positions is None:
            # fill before reordering: widgets are looked up through the page tree
            F.apply_values(pdf, self.form_values)
        while len(pdf.pages):
            del pdf.pages[-1]
        total = len(positions) * 2
        for k, pos in enumerate(positions):
            ref = self.pages[pos]
            if ref.src == "main":
                pdf.pages.append(orig[ref.index])
                if ref.index in used:
                    # a duplicated page is a copy that still shares the /Annots
                    # array of the first one; give it its own array
                    if orig_annots[ref.index] or "/Annots" in pdf.pages[-1].obj:
                        pdf.pages[-1].obj.Annots = pdf.make_indirect(pikepdf.Array(orig_annots[ref.index]))
                used.add(ref.index)
            elif ref.src == "blank":
                pdf.add_blank_page(page_size=ref.size)
            else:
                if ref.src not in others:
                    s = self.sources[ref.src]
                    others[ref.src] = _open_pikepdf(s.raw, s.password, s.path)
                pdf.pages.append(others[ref.src].pages[ref.index])
            page = pdf.pages[-1]
            if ref.rot:
                page.rotate(ref.rot, relative=True)
            for a in ref.annots:
                if a.kind == "textedit":
                    continue  # applied later as a true in-place replacement
                A.write_annotation(pdf, page, a)
            if progress:
                progress(k + 1, total)
        if flatten:
            pdf.flatten_annotations("all")
        redact_pages = [k for k, pos in enumerate(positions)
                        if any(a.kind == "redact" for a in self.pages[pos].annots)]
        if redact_pages:
            self._apply_redactions(pdf, positions, redact_pages, redact_dpi)
        if progress:
            progress(total, total)
        return pdf, others

    def _apply_redactions(self, pdf, positions, redact_pages, dpi):
        """True redaction: the page is replaced by an image of itself with black boxes,
        so the text and graphics underneath no longer exist in the file."""
        import pikepdf
        import pypdfium2 as pdfium
        from PIL import ImageDraw

        buf = io.BytesIO()
        pdf.save(buf)
        doc = pdfium.PdfDocument(buf.getvalue())
        has_forms = False
        try:
            if doc.get_formtype():
                doc.init_forms()
                has_forms = True
        except Exception:
            pass
        scale = dpi / 72.0
        removed = set()
        for k in redact_pages:
            pos = positions[k]
            pg = doc[k]
            box = pg.get_bbox()
            rot = pg.get_rotation()
            img = pg.render(scale=scale, may_draw_forms=has_forms).to_pil().convert("RGB")
            pg.close()
            g = PageGeom(box[0], box[1], box[2], box[3], rot, scale)
            dr = ImageDraw.Draw(img)
            for a in self.pages[pos].annots:
                if a.kind == "redact":
                    l, t, r, b = g.rect_to_screen(a.bounds())
                    dr.rectangle([l - 1, t - 1, r + 1, b + 1], fill=(0, 0, 0))
            dw, dh = g.display_size()
            wpt, hpt = dw / scale, dh / scale
            page = pdf.pages[k]
            for an in page.obj.get("/Annots", []) or []:
                try:
                    removed.add(an.objgen)
                except Exception:
                    pass
            im = pdf.make_stream(zlib.compress(img.tobytes(), 6))
            im.Type = pikepdf.Name.XObject
            im.Subtype = pikepdf.Name.Image
            im.Width, im.Height = img.width, img.height
            im.ColorSpace = pikepdf.Name.DeviceRGB
            im.BitsPerComponent = 8
            im.Filter = pikepdf.Name.FlateDecode
            for key in ("/Annots", "/CropBox", "/TrimBox", "/BleedBox", "/ArtBox", "/StructParents",
                        "/PieceInfo", "/Thumb", "/B", "/Group", "/Rotate", "/Metadata"):
                if key in page.obj:
                    del page.obj[key]
            page.obj.MediaBox = pikepdf.Array([0, 0, wpt, hpt])
            page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=im))
            page.obj.Contents = pdf.make_stream(f"q {wpt:.4f} 0 0 {hpt:.4f} 0 0 cm /Im0 Do Q".encode())
        doc.close()
        if removed and "/AcroForm" in pdf.Root:
            self._prune_fields(pdf.Root.AcroForm, removed)

    @staticmethod
    def _prune_fields(af, removed):
        import pikepdf

        def prune(arr):
            keep = pikepdf.Array()
            for f in arr:
                try:
                    if f.objgen in removed:
                        continue
                    if "/Kids" in f:
                        f.Kids = prune(f.Kids)
                        if len(f.Kids) == 0 and "/T" in f:
                            continue
                except Exception:
                    pass
                keep.append(f)
            return keep

        if "/Fields" in af:
            af.Fields = prune(af.Fields)


    def list_content_images(self, i: int) -> list:
        """Content-stream images on page i (PDF-space rects), from the source bytes."""
        ref = self.pages[i]
        if ref.src == "blank":
            return []
        src = self.sources[ref.src]
        data = src.render_bytes or src.raw
        return [im for im in _list_images(data, ref.index, src.password)]

    def list_paragraphs(self, i: int):
        """Detected paragraphs on page i (PDF-space y-up rects and logical text)."""
        from .reflow import detect_paragraphs
        ref = self.pages[i]
        if ref.src == "blank":
            return []
        src = self.sources[ref.src]
        data = src.render_bytes or src.raw
        return detect_paragraphs(data, ref.index, src.password)

    def paragraph_at(self, i: int, x: float, y: float, tol: float = 4.0):
        """Paragraph under PDF-space point (x, y), or None."""
        from .reflow import paragraph_at as _at
        return _at(self.list_paragraphs(i), x, y, tol)

    def add_image_edit(self, edit: ImageEdit):
        self._push()
        # Keep only the latest edit per (page, xref) so later ops do not
        # target an xref that an earlier delete/move already consumed.
        self.content_edits = [e for e in self.content_edits
                              if not (e.page == edit.page and e.xref == edit.xref)]
        self.content_edits.append(edit)
        self._notify("images")

    def set_watermark(self, spec: Optional[WatermarkSpec]):
        self._push()
        self.watermark = spec
        self._notify("marks")

    def set_header_footer(self, spec: Optional[HeaderFooterSpec]):
        self._push()
        self.header_footer = spec
        self._notify("marks")

    def add_link_edit(self, edit: LinkEdit):
        self._push()
        self.link_edits.append(edit)
        self._notify("links")

    def add_field_edit(self, edit: FieldEdit):
        self._push()
        self.field_edits.append(edit)
        self._notify("forms")

    def list_page_links(self, i: int) -> list:
        ref = self.pages[i]
        if ref.src == "blank":
            return []
        src = self.sources[ref.src]
        data = src.render_bytes or src.raw
        links = [lk for lk in _list_links(data, ref.index, src.password)]
        # Overlay queued edits for this output page.
        pending = [e for e in self.link_edits if e.page == i]
        if not pending:
            return links
        # Apply in order on a temporary copy of the list (rect identity).
        out = list(links)
        for e in pending:
            if e.action == "add":
                out.append({"index": -1, "kind": e.kind, "rect": e.rect,
                            "uri": e.uri, "dest_page": e.dest_page, "pending": True})
            elif e.action in ("update", "delete"):
                kept = []
                for lk in out:
                    same = all(abs(a - b) < 1.5 for a, b in zip(lk["rect"], e.orig_rect or e.rect))
                    if not same:
                        kept.append(lk)
                    elif e.action == "update":
                        kept.append({"index": lk.get("index", -1), "kind": e.kind, "rect": e.rect,
                                     "uri": e.uri, "dest_page": e.dest_page, "pending": True})
                out = kept
        return out

    def copy_bookmarks(self) -> List[Bookmark]:
        """Current outline as 1-based-level items, without marking it dirty."""
        if self.bookmarks is not None:
            return list(self.bookmarks)
        return [(lv + 1, title, page if page is not None else 0)
                for lv, title, page in self.outline()]

    def set_bookmarks(self, items: List[Bookmark]):
        self._push()
        self.bookmarks = list(items)
        self._notify("bookmarks")

    def _remap_structure(self, mapper):
        if self.link_edits:
            remapped = []
            for e in self.link_edits:
                np = mapper(e.page)
                if np is None:
                    continue
                dest = e.dest_page
                if e.kind == "goto":
                    nd = mapper(e.dest_page)
                    dest = e.dest_page if nd is None else nd
                remapped.append(LinkEdit(action=e.action, page=np, rect=e.rect, kind=e.kind,
                                         uri=e.uri, dest_page=dest, orig_rect=e.orig_rect))
            self.link_edits = remapped
        if self.field_edits:
            remapped = []
            for e in self.field_edits:
                np = mapper(e.page)
                if np is None:
                    continue
                remapped.append(FieldEdit(action=e.action, page=np, rect=e.rect, kind=e.kind,
                                          name=e.name, options=list(e.options), value=e.value,
                                          multiline=e.multiline, orig_rect=e.orig_rect,
                                          orig_name=e.orig_name))
            self.field_edits = remapped
        if self.bookmarks is not None:
            kept = []
            for lv, title, page in self.bookmarks:
                np = mapper(page)
                if np is None:
                    continue
                kept.append((lv, title, np))
            self.bookmarks = kept

    def _remap_image_edits(self, mapper):
        remapped = []
        for e in self.content_edits:
            np = mapper(e.page)
            if np is None:
                continue
            remapped.append(ImageEdit(page=np, xref=e.xref, action=e.action,
                                      new_rect=e.new_rect, image_path=e.image_path,
                                      orig_rect=e.orig_rect))
        self.content_edits = remapped

    def _collect_inplace(self, positions: Sequence[int]):
        """Map current-document edits onto output page indices."""
        text: list[TextReplacement] = []
        images: list[ImageEdit] = []
        loc = {pos: k for k, pos in enumerate(positions)}
        for pos, k in loc.items():
            for a in self.pages[pos].annots:
                if a.kind != "textedit":
                    continue
                text.append(TextReplacement(
                    page=k, rect=a.rect, new_text=a.text, size=a.size,
                    family=a.family or "naskh", color=a.color or (0, 0, 0),
                    mode=getattr(a, "mode", "line") or "line",
                    align=getattr(a, "align", "auto") or "auto",
                    leading=float(getattr(a, "leading", 0) or 0),
                    overflow=getattr(a, "overflow", "auto") or "auto",
                    first_baseline=float(getattr(a, "first_baseline", 0) or 0),
                    first_indent=float(getattr(a, "first_indent", 0) or 0),
                ))
        for ed in self.content_edits:
            if ed.page not in loc:
                continue
            images.append(ImageEdit(
                page=loc[ed.page], xref=ed.xref, action=ed.action,
                new_rect=ed.new_rect, image_path=ed.image_path,
                orig_rect=ed.orig_rect,
            ))
        return text, images

    def _collect_links(self, positions: Sequence[int]) -> List[LinkEdit]:
        loc = {pos: k for k, pos in enumerate(positions)}
        out = []
        for e in self.link_edits:
            if e.page not in loc:
                continue
            dest = loc[e.dest_page] if e.kind == "goto" and e.dest_page in loc else e.dest_page
            out.append(LinkEdit(action=e.action, page=loc[e.page], rect=e.rect, kind=e.kind,
                                uri=e.uri, dest_page=dest, orig_rect=e.orig_rect))
        return out

    def _collect_fields(self, positions: Sequence[int]) -> List[FieldEdit]:
        loc = {pos: k for k, pos in enumerate(positions)}
        out = []
        for e in self.field_edits:
            if e.page not in loc:
                continue
            out.append(FieldEdit(action=e.action, page=loc[e.page], rect=e.rect, kind=e.kind,
                                 name=e.name, options=list(e.options), value=e.value,
                                 multiline=e.multiline, orig_rect=e.orig_rect,
                                 orig_name=e.orig_name))
        return out

    def _collect_bookmarks(self, positions: Sequence[int]):
        if self.bookmarks is None:
            return None
        loc = {pos: k for k, pos in enumerate(positions)}
        out = []
        for lv, title, page in self.bookmarks:
            if page in loc:
                out.append((lv, title, loc[page]))
        return out

    def save(self, dst, flatten: bool = False, page_positions: Optional[Sequence[int]] = None,
             keep_password: bool = True, progress: Optional[Callable[[int, int], None]] = None) -> Path:
        """Write the edited document to ``dst`` safely.

        The new file is written next to the target, reopened and checked,
        and only then moved over the target in one step, so a crash or a
        full disk never leaves a half-written PDF (the original stays as it
        was).
        """
        import pikepdf
        import pypdfium2 as pdfium

        dst = Path(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        pdf, others = self.build(flatten=flatten, page_positions=page_positions, progress=progress)
        main = self.sources["main"]
        enc = False
        if keep_password and main.encrypted:
            enc = True   # keep the original password / permissions
        positions = list(range(len(self.pages))) if page_positions is None else list(page_positions)
        text_reps, img_edits = self._collect_inplace(positions)
        need_marks = self.watermark is not None or self.header_footer is not None
        need_struct = bool(self.link_edits or self.field_edits or self.bookmarks is not None)
        tmp = dst.with_name(dst.name + f".waraq-{os.getpid()}.tmp")
        try:
            if text_reps or img_edits or need_marks or need_struct:
                buf = io.BytesIO()
                pdf.save(buf)
                pdf.close()
                pdf = None
                data = buf.getvalue()
                if text_reps or img_edits:
                    result = apply_all(data, text_reps, img_edits, password=None)
                    self.last_inplace = result
                    data = result.pdf_bytes
                if need_marks:
                    data = apply_marks(data, watermark=self.watermark,
                                       header_footer=self.header_footer, password=None)
                if need_struct:
                    data = apply_structure(data, links=self._collect_links(positions),
                                           fields=self._collect_fields(positions),
                                           bookmarks=self._collect_bookmarks(positions),
                                           password=None)
                pdf = pikepdf.open(io.BytesIO(data))
            pdf.save(tmp, encryption=enc, object_stream_mode=pikepdf.ObjectStreamMode.generate)
            pdf.close()
            for o in others.values():
                o.close()
            expected = len(self.pages) if page_positions is None else len(page_positions)
            chk = pdfium.PdfDocument(str(tmp), password=main.password if enc else None)
            n = len(chk)
            p0 = chk[0]
            p0.render(scale=0.1).to_pil()
            p0.close()
            chk.close()
            if n != expected:
                raise WaraqError(f"Saved file has {n} pages, expected {expected}", "save_check")
            os.replace(tmp, dst)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except Exception:
                    pass
        if page_positions is None:
            self.dirty = False
        return dst
