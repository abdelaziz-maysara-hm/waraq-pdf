"""The tool pages."""
from __future__ import annotations

import tempfile
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageOps

from . import i18n
from .base import Panel, anchor, far_side, justify, side
from .i18n import t, ui
from ..core import compress, images, pages, render, security, sign
from ..core.errors import WaraqError
from ..core.util import human_size

PDF_TYPES = [("PDF", "*.pdf")]
IMG_TYPES = [("Images", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp")]


def _stem(p):
    return Path(p).stem


# ==========================================================================
class FileList(ctk.CTkFrame):
    """Ordered list of files with add / remove / up / down."""

    def __init__(self, panel, types, add_key="add_files", height=220):
        super().__init__(panel.body, fg_color="transparent")
        self.panel, self.types = panel, types
        self.files = []
        self.selected = None
        bar = panel.row(self)
        panel.button(bar, add_key, self._browse)
        panel.button(bar, "up", lambda: self.move(-1))
        panel.button(bar, "down", lambda: self.move(1))
        panel.button(bar, "remove", self.remove)
        panel.button(bar, "clear", self.clear)
        self.box = ctk.CTkScrollableFrame(self, height=height)
        self.box.pack(fill="both", expand=True, pady=4)
        self.pack(fill="both", expand=True)

    def _browse(self):
        ps = filedialog.askopenfilenames(filetypes=list(self.types) + [("*", "*.*")])
        self.add(ps)

    def add(self, paths):
        for p in paths:
            self.files.append(str(p))
        self.refresh()

    def remove(self):
        if self.selected is not None and self.selected < len(self.files):
            self.files.pop(self.selected)
            self.selected = None
            self.refresh()

    def clear(self):
        self.files, self.selected = [], None
        self.refresh()

    def move(self, d):
        i = self.selected
        if i is None or not 0 <= i + d < len(self.files):
            return
        self.files[i], self.files[i + d] = self.files[i + d], self.files[i]
        self.selected = i + d
        self.refresh()

    def select(self, i):
        self.selected = i
        self.refresh()

    def refresh(self):
        for w in self.box.winfo_children():
            w.destroy()
        for i, p in enumerate(self.files):
            sel = i == self.selected
            b = ctk.CTkButton(self.box, text=f"{i + 1}.  {Path(p).name}", anchor=anchor(),
                              font=self.panel.font, height=28,
                              fg_color=("#3a7ebf", "#1f538d") if sel else "transparent",
                              text_color=("gray10", "gray90"), hover_color=("gray75", "gray30"),
                              command=lambda i=i: self.select(i))
            b.pack(fill="x", pady=1)


# ==========================================================================
class MergePanel(Panel):
    title_key = "tool_merge"

    def build(self):
        self.list = FileList(self, PDF_TYPES)
        r = self.row()
        self.button(r, "run_merge", self.run, primary=True)

    def run(self, out=None):
        files = self.list.files
        if not files:
            return self.set_status(t("need_two"), error=True)
        pw = {}
        for f in files:
            ok, p = self.password_for(f)
            if not ok:
                return
            if p is not None:
                pw[f] = p
        out = out or self.ask_save("merged.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        self.run_task(lambda prog: pages.merge(files, out, passwords=pw),
                      lambda n: self.saved(out, t("files_n", n=len(files), p=n)))


# ==========================================================================
class SplitPanel(Panel):
    title_key = "tool_split"

    def build(self):
        self.file = self.file_row()
        self.mode = ctk.StringVar(value="each")
        for key, val in (("split_each", "each"), ("split_every", "every"), ("split_ranges", "ranges"),
                         ("split_extract", "extract")):
            r = self.row(pady=2)
            ctk.CTkRadioButton(r, text=t(key), variable=self.mode, value=val, font=self.font).pack(side=side())
        r = self.row()
        self.label(r, "n_pages")
        self.every = self.entry(r, 60)
        self.every.insert(0, "2")
        self.label(r, "ranges")
        self.ranges = self.entry(r, 220, "pages_hint")
        r = self.row()
        self.button(r, "run_split", self.run, primary=True)

    def run(self, out_dir=None):
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        out_dir = out_dir or self.ask_dir()
        if not out_dir:
            return
        mode, rng = self.mode.get(), self.ranges.get().strip() or None
        try:
            every = int(self.every.get() or 1)
        except ValueError:
            every = 1
        self.run_task(lambda prog: pages.split(src, out_dir, mode, rng, every, pw),
                      lambda paths: self.saved(out_dir, t("files_n", n=len(paths), p="-")))


# ==========================================================================
class OrganizePanel(Panel):
    """Thumbnails: click to select, rotate / delete / move, then save."""
    title_key = "tool_organize"
    THUMB = 130

    def build(self):
        self.file = self.file_row(on_change=lambda p: self.load())
        bar = self.row()
        self.button(bar, "load_pages", self.load)
        self.button(bar, "select_all", self.select_all)
        bar = self.row(pady=2)
        self.button(bar, "rot_left", lambda: self.rotate(-90))
        self.button(bar, "rot_right", lambda: self.rotate(90))
        self.button(bar, "del_page", self.delete)
        self.button(bar, "move_prev", lambda: self.move(-1))
        self.button(bar, "move_next", lambda: self.move(1))
        self.button(bar, "insert_blank", self.insert_blank)
        self.button(bar, "insert_pdf", self.insert_pdf)
        self.button(bar, "extract_sel", self.extract)
        self.button(bar, "crop_page", self.crop)
        hint = ctk.CTkLabel(self.body, text=t("org_drag_hint"), font=self.font,
                            text_color="gray55")
        hint.pack(anchor="e" if i18n.is_rtl() else "w", pady=(2, 0))
        self.grid_box = ctk.CTkScrollableFrame(self.body, height=360)
        self.grid_box.pack(fill="both", expand=True, pady=4)
        r = self.row()
        self.button(r, "save_as", self.save, primary=True)
        self.pw = None
        self.thumbs = []     # PIL images by source key (src, index)
        self.thumb_key = {}  # (source, index) -> PIL
        self.ops = []        # list of dicts: index, rot, crop, source
        self.sel = set()
        self._ctk_images = []
        self._drag = None    # {start, pos, tile}

    def load(self, path=None):
        src = path or self.file.get()
        if path:
            self.file.set_path(path)
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        self.pw = pw

        def work(prog):
            th = render.thumbnails(src, self.THUMB, pw, prog)
            return th, pages.effective_rotations(src, pw)

        def done(res):
            self.thumbs, _rots = res
            self.thumb_key = {(None, i): im for i, im in enumerate(self.thumbs)}
            self.ops = [{"index": i, "rot": 0, "crop": None, "source": None}
                        for i in range(len(self.thumbs))]
            self.sel = set()
            self.redraw()
            self.set_status(t("files_n", n=1, p=len(self.ops)))

        self.run_task(work, done)

    def _thumb_for(self, op):
        key = (op["source"], op["index"])
        if op["index"] == -1:
            im = Image.new("RGB", (self.THUMB, int(self.THUMB * 1.4)), "#f3f3f3")
            return im
        im = self.thumb_key.get(key)
        if im is None and op["source"]:
            try:
                ths = render.thumbnails(op["source"], self.THUMB, None)
                for i, img in enumerate(ths):
                    self.thumb_key[(op["source"], i)] = img
                im = self.thumb_key.get(key)
            except Exception:
                im = Image.new("RGB", (self.THUMB, self.THUMB), "#ddd")
        return im or Image.new("RGB", (self.THUMB, self.THUMB), "#ddd")

    def redraw(self):
        for w in self.grid_box.winfo_children():
            w.destroy()
        self._ctk_images = []
        cols = 5
        self._tiles = []
        for pos, op in enumerate(self.ops):
            im = self._thumb_for(op)
            rot = op["rot"]
            if rot:
                im = im.rotate(-rot, expand=True)
            im = ImageOps.expand(im, border=1, fill="#888888")
            cimg = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
            self._ctk_images.append(cimg)
            selected = pos in self.sel
            tile = ctk.CTkFrame(self.grid_box, border_width=3,
                                border_color="#2fa4ff" if selected else ("gray80", "gray25"))
            r, c = divmod(pos, cols)
            if i18n.is_rtl():
                c = cols - 1 - c
            tile.grid(row=r, column=c, padx=6, pady=6, sticky="n")
            lab = ctk.CTkLabel(tile, image=cimg, text="")
            lab.pack(padx=6, pady=(6, 2))
            if op["index"] == -1:
                cap_txt = t("pg_insert_blank") if "pg_insert_blank" in i18n.STRINGS or True else "blank"
                try:
                    cap_txt = t("insert_blank")
                except Exception:
                    cap_txt = "blank"
            elif op["source"]:
                cap_txt = Path(op["source"]).name + f" #{op['index'] + 1}"
            else:
                cap_txt = t("page_n", n=op["index"] + 1)
            if rot:
                cap_txt += f"  {rot}°"
            if op.get("crop"):
                cap_txt += "  ✂"
            cap = ctk.CTkLabel(tile, text=cap_txt, font=self.font)
            cap.pack(pady=(0, 4))
            for w in (tile, lab, cap):
                w.bind("<Button-1>", lambda e, p=pos: self._press(e, p))
                w.bind("<B1-Motion>", lambda e, p=pos: self._motion(e, p))
                w.bind("<ButtonRelease-1>", lambda e, p=pos: self._release(e, p))
            self._tiles.append(tile)

    def _press(self, e, pos):
        self._drag = {"start": pos, "moved": False, "x": e.x_root, "y": e.y_root}

    def _motion(self, e, pos):
        if not self._drag:
            return
        if abs(e.x_root - self._drag["x"]) + abs(e.y_root - self._drag["y"]) > 8:
            self._drag["moved"] = True

    def _drop_index(self, e):
        # nearest tile by root coordinates
        best, best_d = None, 10**9
        for i, tile in enumerate(getattr(self, "_tiles", [])):
            try:
                x = tile.winfo_rootx() + tile.winfo_width() / 2
                y = tile.winfo_rooty() + tile.winfo_height() / 2
            except Exception:
                continue
            d = (e.x_root - x) ** 2 + (e.y_root - y) ** 2
            if d < best_d:
                best, best_d = i, d
        return best

    def _release(self, e, pos):
        drag = self._drag
        self._drag = None
        if drag and drag.get("moved"):
            dest = self._drop_index(e)
            if dest is not None and dest != drag["start"]:
                op = self.ops.pop(drag["start"])
                self.ops.insert(dest, op)
                self.sel = {dest}
                self.redraw()
                return
        self.toggle(pos)

    def toggle(self, pos):
        self.sel.symmetric_difference_update({pos})
        self.redraw()

    def select_all(self):
        self.sel = set(range(len(self.ops)))
        self.redraw()

    def rotate(self, d):
        for p in self.sel:
            self.ops[p]["rot"] = (self.ops[p]["rot"] + d) % 360
        self.redraw()

    def delete(self):
        self.ops = [o for p, o in enumerate(self.ops) if p not in self.sel]
        self.sel = set()
        self.redraw()

    def move(self, d):
        if len(self.sel) != 1:
            return
        p = next(iter(self.sel))
        q = p + d
        if 0 <= q < len(self.ops):
            self.ops[p], self.ops[q] = self.ops[q], self.ops[p]
            self.sel = {q}
            self.redraw()

    def insert_blank(self):
        at = (max(self.sel) + 1) if self.sel else len(self.ops)
        self.ops.insert(at, {"index": -1, "rot": 0, "crop": None, "source": None})
        self.sel = {at}
        self.redraw()

    def insert_pdf(self):
        path = filedialog.askopenfilename(filetypes=PDF_TYPES)
        if not path:
            return
        try:
            n = pages.page_count(path)
        except Exception as exc:
            return self.set_status(str(exc), error=True)
        at = (max(self.sel) + 1) if self.sel else len(self.ops)
        new = [{"index": i, "rot": 0, "crop": None, "source": path} for i in range(n)]
        self.ops[at:at] = new
        self.sel = set(range(at, at + n))
        self.redraw()

    def extract(self, out=None):
        if not self.sel:
            return self.set_status(t("err_no_pages"), error=True)
        src = self.file.get()
        out = out or self.ask_save(_stem(src) + "-extract.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        ops = [self._to_pageop(self.ops[p]) for p in sorted(self.sel)]
        self.run_task(lambda prog: pages.organize(src, out, ops, self.pw),
                      lambda n: self.saved(out, t("files_n", n=1, p=n)))

    def crop(self):
        if len(self.sel) != 1:
            return self.set_status(t("org_drag_hint"), error=True)
        pos = next(iter(self.sel))
        op = self.ops[pos]
        im = self._thumb_for(op)
        win = ctk.CTkToplevel(self)
        win.title(t("crop_title"))
        win.geometry("420x520")
        ctk.CTkLabel(win, text=t("crop_note"), wraplength=380, font=self.font).pack(padx=12, pady=8)
        # margins as percentages of width/height
        vars_ = {k: ctk.DoubleVar(value=0) for k in ("l", "r", "b", "t")}
        preview = ctk.CTkLabel(win, text="")
        preview.pack(pady=6)
        state = {"cimg": None}

        def refresh(*_):
            w, h = im.size
            l = int(w * vars_["l"].get() / 100)
            r = int(w * (1 - vars_["r"].get() / 100))
            top = int(h * vars_["t"].get() / 100)
            bot = int(h * (1 - vars_["b"].get() / 100))
            if r - l < 8 or bot - top < 8:
                return
            cropped = im.crop((l, top, r, bot))
            cropped = ImageOps.expand(cropped, border=1, fill="#2fa4ff")
            state["cimg"] = ctk.CTkImage(light_image=cropped, dark_image=cropped, size=cropped.size)
            preview.configure(image=state["cimg"])

        for key, label in (("t", "↑"), ("l", "←"), ("r", "→"), ("b", "↓")):
            row = ctk.CTkFrame(win, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=2)
            ctk.CTkLabel(row, text=label, width=24).pack(side="left")
            ctk.CTkSlider(row, from_=0, to=40, variable=vars_[key], command=refresh).pack(
                side="left", fill="x", expand=True)
        refresh()

        def apply():
            # Convert percent margins on the thumbnail to a PDF crop box.
            # We don't have the exact page size here; use a typical box from
            # the source when available, else scale from the thumb aspect.
            src = op["source"] or self.file.get()
            try:
                box = pages.info(src, self.pw if not op["source"] else None)
                # info() may not include crop; fall back
                wpt, hpt = 595.0, 842.0
            except Exception:
                wpt, hpt = 595.0, 842.0
            try:
                from ..core.pages import open_reader
            except Exception:
                open_reader = None
            try:
                rdr = pages.open_reader(src, self.pw if not op["source"] else None) if hasattr(pages, 'open_reader') else None
            except Exception:
                rdr = None
            # Use mediabox of that page when we can
            wpt, hpt = 595.0, 842.0
            try:
                from waraq.core.util import open_reader as _or
                rdr = _or(src, self.pw if not op["source"] else None)
                idx = 0 if op["index"] < 0 else op["index"]
                mb = rdr.pages[idx].mediabox
                wpt, hpt = float(mb.width), float(mb.height)
            except Exception:
                pass
            l = wpt * vars_["l"].get() / 100
            rgt = wpt * (1 - vars_["r"].get() / 100)
            top = hpt * (1 - vars_["t"].get() / 100)
            bot = hpt * vars_["b"].get() / 100
            op["crop"] = (l, bot, rgt, top)
            win.destroy()
            self.redraw()

        ctk.CTkButton(win, text=t("crop_apply"), command=apply).pack(pady=10)

    def _to_pageop(self, op):
        return pages.PageOp(op["index"], op["rot"], op.get("crop"), op.get("source"))

    def save(self, out=None):
        src = self.file.get()
        if not self.ops:
            return self.set_status(t("err_no_pages"), error=True)
        out = out or self.ask_save(_stem(src) + "-organized.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        ops = [self._to_pageop(o) for o in self.ops]
        self.run_task(lambda prog: pages.organize(src, out, ops, self.pw),
                      lambda n: self.saved(out, t("files_n", n=1, p=n)))


# ==========================================================================
class ImagesPanel(Panel):
    title_key = "tool_images"

    def build(self):
        tabs = ctk.CTkSegmentedButton(self.body, values=[t("img_to_pdf"), t("pdf_to_img")],
                                      command=self._switch, font=self.font)
        tabs.pack(anchor=anchor(), pady=4)
        tabs.set(t("img_to_pdf"))
        self.tabs = tabs
        self.a = ctk.CTkFrame(self.body, fg_color="transparent")
        self.b = ctk.CTkFrame(self.body, fg_color="transparent")
        # images -> pdf
        body = self.body
        self.body = self.a
        self.list = FileList(self, IMG_TYPES, "add_images", height=180)
        r = self.row()
        self.label(r, "page_size")
        self.size = ctk.CTkOptionMenu(r, values=[t("size_fit"), "A4", "Letter"], font=self.font, width=150)
        self.size.pack(side=side(), padx=4)
        self.label(r, "margin")
        self.margin = self.entry(r, 60)
        self.margin.insert(0, "0")
        r = self.row()
        self.button(r, "make_pdf", self.to_pdf, primary=True)
        # pdf -> images
        self.body = self.b
        self.file = self.file_row()
        r = self.row()
        self.label(r, "dpi")
        self.dpi = ctk.CTkOptionMenu(r, values=["100", "150", "200", "300"], font=self.font, width=90)
        self.dpi.set("150")
        self.dpi.pack(side=side(), padx=4)
        self.label(r, "format")
        self.fmt = ctk.CTkOptionMenu(r, values=["png", "jpg"], font=self.font, width=90)
        self.fmt.pack(side=side(), padx=4)
        self.label(r, "pages_opt")
        self.pg = self.entry(r, 140, "pages_hint")
        r = self.row()
        self.button(r, "export_images", self.to_images, primary=True)
        self.body = body
        self.a.pack(fill="both", expand=True)

    def _switch(self, value):
        self.a.pack_forget()
        self.b.pack_forget()
        (self.a if value == t("img_to_pdf") else self.b).pack(fill="both", expand=True)

    def to_pdf(self, out=None):
        files = self.list.files
        if not files:
            return self.set_status(t("need_two"), error=True)
        out = out or self.ask_save("images.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        size = {0: "fit", 1: "a4", 2: "letter"}[[t("size_fit"), "A4", "Letter"].index(self.size.get())]
        try:
            margin = float(self.margin.get() or 0)
        except ValueError:
            margin = 0
        self.run_task(lambda prog: images.images_to_pdf(files, out, size, margin),
                      lambda n: self.saved(out, t("files_n", n=1, p=n)))

    def to_images(self, out_dir=None):
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        out_dir = out_dir or self.ask_dir()
        if not out_dir:
            return
        dpi, fmt, pg = int(self.dpi.get()), self.fmt.get(), self.pg.get().strip() or None
        self.run_task(lambda prog: render.pdf_to_images(src, out_dir, dpi, fmt, pg, pw, progress=prog),
                      lambda ps: self.saved(out_dir, t("files_n", n=len(ps), p=len(ps))))


# ==========================================================================
class CompressPanel(Panel):
    title_key = "tool_compress"

    def build(self):
        self.file = self.file_row()
        self.preset = ctk.StringVar(value="balanced")
        r = self.row()
        self.label(r, "preset")
        for key in ("light", "balanced", "strong"):
            rr = self.row(pady=2)
            ctk.CTkRadioButton(rr, text=t("p_" + key), variable=self.preset, value=key,
                               font=self.font).pack(side=side(), padx=20)
        r = self.row()
        self.button(r, "run_compress", self.run, primary=True)
        self.result = ctk.CTkLabel(self.body, text="", font=self.app.title_font)
        self.result.pack(anchor=anchor(), pady=10)

    def run(self, out=None):
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        out = out or self.ask_save(_stem(src) + "-small.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        preset = self.preset.get()

        def done(res):
            if res.kept_original:
                self.result.configure(text="")
                self.saved(out, t("compress_none"))
            else:
                self.result.configure(text=t("compress_result", before=human_size(res.before),
                                             after=human_size(res.after), pct=round(res.saved_ratio * 100)))
                self.saved(out)
            self.last_result = res

        self.run_task(lambda prog: compress.compress(src, out, preset, pw, progress=prog), done)


# ==========================================================================
class ConvertPanel(Panel):
    """PDF -> Word/TXT with an Arabic-correct preview before saving."""
    title_key = "tool_convert"

    def build(self):
        self.file = self.file_row()
        r = self.row()
        self.label(r, "ocr_mode")
        self.ocr_opts = {t("ocr_auto"): "auto", t("ocr_no"): "no", t("ocr_force"): "force"}
        self.ocr = ctk.CTkOptionMenu(r, values=list(self.ocr_opts), font=self.font, width=180)
        self.ocr.pack(side=side(), padx=4)
        r = self.row()            # own row: the Extract button must not be clipped
        self.label(r, "layout")
        self.layout_opts = {t("layout_keep"): "keep", t("layout_par"): "paragraphs", t("layout_lines"): "lines"}
        self.layout = ctk.CTkOptionMenu(r, values=list(self.layout_opts), font=self.font, width=280)
        self.layout.pack(side=side(), padx=4)
        self.button(r, "extract", self.extract, primary=True)
        ctk.CTkLabel(self.body, text=t("preview"), font=self.bold).pack(anchor=anchor(), pady=(8, 2))
        self.text = ctk.CTkTextbox(self.body, height=300, font=self.app.text_font, wrap="word")
        self.text.pack(fill="both", expand=True)
        tb = self.text._textbox
        tb.tag_configure("rtl", justify="right")
        tb.tag_configure("ltr", justify="left")
        tb.tag_configure("page", justify="center", foreground="#7a8899")
        r = self.row()
        self.save_docx_btn = self.button(r, "save_docx", self.save_docx, primary=True, state="disabled")
        self.save_txt_btn = self.button(r, "save_txt", self.save_txt, state="disabled")
        self.pages = None

    def extract(self, path=None):
        if path:
            self.file.set_path(path)
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        mode = self.ocr_opts.get(self.ocr.get(), "auto")

        def work(prog):
            from ..core.extract import extract_pages
            from ..core import ocr as ocrmod

            pgs = extract_pages(src, password=pw, progress=prog)
            need = pgs if mode == "force" else [p for p in pgs if p.needs_ocr] if mode == "auto" else []
            info = {"ocr": 0, "scanned": len([p for p in pgs if p.needs_ocr])}
            if need:
                try:
                    eng = ocrmod.get_engine("auto")
                except WaraqError:
                    if mode == "force":
                        raise
                    return pgs, info
                spec = ",".join(str(p.number) for p in need)
                res = ocrmod.ocr_to_pages(src, engine=eng, pages=spec, password=pw, progress=prog)
                by = {}
                for p, o in zip(need, res):
                    o.number = p.number
                    by[p.number] = o
                pgs = [by.get(p.number, p) for p in pgs]
                info["ocr"] = len(need)
            return pgs, info

        self.run_task(work, self._show)

    def _show(self, res):
        self.pages, info = res
        tb = self.text._textbox
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        layout = self.layout_opts.get(self.layout.get(), "keep")
        for p in self.pages:
            if len(self.pages) > 1:
                tb.insert("end", f"— {p.number} —\n", "page")
            for b in p.blocks:
                chunks = [l.text for l in b.lines] if layout == "lines" else [b.text]
                for c in chunks:
                    tb.insert("end", ui(c) + "\n", "rtl" if b.rtl else "ltr")
                tb.insert("end", "\n")
        self.text.configure(state="disabled")
        self.save_docx_btn.configure(state="normal")
        self.save_txt_btn.configure(state="normal")
        if info["ocr"]:
            self.set_status(t("scanned_note", n=info["ocr"]))
        elif info["scanned"]:
            self.set_status(t("scanned_no_ocr", n=info["scanned"]), error=True)
        else:
            self.set_status(t("done"))

    def save_docx(self, out=None):
        from ..core.extract import save_docx

        if not self.pages:
            return
        out = out or self.ask_save(_stem(self.file.get()) + ".docx", ".docx", [("Word", "*.docx")])
        if not out:
            return
        layout = self.layout_opts.get(self.layout.get(), "keep")
        if layout == "keep" and self.ocr_opts.get(self.ocr.get(), "auto") == "force":
            layout = "paragraphs"        # forced OCR has no layout to keep: same as the CLI
        if layout == "keep":
            from ..core.layout_docx import pdf_to_docx_layout

            src = self.file.get()
            pw = self.app.passwords.get(str(src))

            def done(rep):
                extra = t("layout_saved", pages=rep["pages"], rtl=rep["rtl_paragraphs"])
                if rep["scanned_pages"]:
                    extra += "\n" + t("layout_scanned", n=len(rep["scanned_pages"]))
                self.saved(out, extra)
                self.last_report = rep

            self.run_task(lambda prog: pdf_to_docx_layout(src, out, password=pw, progress=prog), done)
            return
        self.run_task(lambda prog: save_docx(self.pages, out, layout=layout), lambda r: self.saved(out))

    def save_txt(self, out=None):
        from ..core.extract import save_txt

        if not self.pages:
            return
        out = out or self.ask_save(_stem(self.file.get()) + ".txt", ".txt", [("Text", "*.txt")])
        if not out:
            return
        self.run_task(lambda prog: save_txt(self.pages, out), lambda r: self.saved(out))


# ==========================================================================
class OcrPanel(Panel):
    title_key = "tool_ocr"

    def build(self):
        from ..core import ocr as ocrmod

        self.file = self.file_row()
        r = self.row()
        self.label(r, "ocr_engine")
        try:
            eng = ocrmod.get_engine("auto")
            msg, err = t("ocr_status_ok", name=eng.name), False
            self.engine_name = eng.name
        except WaraqError:
            msg, err = t("ocr_status_missing"), True
            self.engine_name = None
        self.engine_label = ctk.CTkLabel(r, text=msg, font=self.font, wraplength=520, justify=justify(),
                                         text_color=("#b00020", "#ff6b6b") if err else None)
        self.engine_label.pack(side=side())
        r = self.row()
        self.button(r, "run_ocr", self.run, primary=True)
        self.search_btn = self.button(r, "searchable", self.searchable)
        if not ocrmod.TesseractEngine().available():
            self.search_btn.configure(state="disabled")
        self.text = ctk.CTkTextbox(self.body, height=300, font=self.app.text_font, wrap="word")
        self.text.pack(fill="both", expand=True, pady=6)
        self.text._textbox.tag_configure("rtl", justify="right")
        r = self.row()
        self.save_btn = self.button(r, "save_txt", self.save_txt, state="disabled")
        self.result = None

    def run(self, path=None):
        from ..core import ocr as ocrmod

        if path:
            self.file.set_path(path)
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return

        def done(texts):
            self.result = texts
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            for i, tx in enumerate(texts, 1):
                for line in tx.splitlines():
                    self.text._textbox.insert("end", ui(line) + "\n", "rtl")
                self.text._textbox.insert("end", "\n")
            self.text.configure(state="disabled")
            self.save_btn.configure(state="normal")
            self.set_status(t("done"))

        self.run_task(lambda prog: ocrmod.ocr_pdf(src, password=pw, progress=prog), done)

    def save_txt(self, out=None):
        if not self.result:
            return
        out = out or self.ask_save(_stem(self.file.get()) + "-ocr.txt", ".txt", [("Text", "*.txt")])
        if out:
            Path(out).write_text("\n\n".join(self.result) + "\n", encoding="utf-8-sig")
            self.saved(out)

    def searchable(self, out=None):
        from ..core import ocr as ocrmod

        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        out = out or self.ask_save(_stem(src) + "-searchable.pdf", ".pdf", PDF_TYPES)
        if out:
            self.run_task(lambda prog: ocrmod.make_searchable(src, out, password=pw, progress=prog),
                          lambda n: self.saved(out))


# ==========================================================================
class SignPanel(Panel):
    title_key = "tool_sign"
    POSITIONS = ["bottom-right", "bottom-left", "bottom-center", "top-right", "top-left", "top-center", "center"]

    def build(self):
        self.file = self.file_row()
        self.image = self.file_row("sig_image", "sig", IMG_TYPES)
        r = self.row()
        self.label(r, "sig_text")
        self.text = ctk.CTkEntry(r, width=300, font=self.font, justify=justify())
        self.text.pack(side=side(), padx=4)
        r = self.row()
        self.label(r, "sig_pages")
        self.page_opts = {t("pg_last"): "last", t("pg_first"): "first", t("pg_all"): "all"}
        self.pg = ctk.CTkOptionMenu(r, values=list(self.page_opts), font=self.font, width=130)
        self.pg.pack(side=side(), padx=4)
        self.label(r, "position")
        self.pos_opts = {t("pos_" + p): p for p in self.POSITIONS}
        self.pos = ctk.CTkOptionMenu(r, values=list(self.pos_opts), font=self.font, width=150)
        self.pos.pack(side=side(), padx=4)
        r = self.row()
        self.label(r, "width_pt")
        self.width = ctk.CTkSlider(r, from_=40, to=400, number_of_steps=36, width=200)
        self.width.set(150)
        self.width.pack(side=side(), padx=4)
        self.white = ctk.CTkCheckBox(r, text=t("remove_white"), font=self.font)
        self.white.select()
        self.white.pack(side=side(), padx=12)
        r = self.row()
        self.button(r, "preview_btn", self.preview)
        self.button(r, "run_sign", self.run, primary=True)
        self.prev = ctk.CTkLabel(self.body, text="")
        self.prev.pack(pady=6)
        self._img = None

    def _kw(self):
        return dict(image=self.image.get() or None, text=self.text.get().strip() or None,
                    pages=self.page_opts.get(self.pg.get(), "last"),
                    position=self.pos_opts.get(self.pos.get(), "bottom-right"),
                    width=float(self.width.get()), remove_white=bool(self.white.get()))

    def preview(self):
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        kw = self._kw()

        def work(prog):
            tmp = Path(tempfile.mkdtemp()) / "p.pdf"
            pl = sign.stamp(src, tmp, password=pw, **kw)
            doc = render.open_pdfium(tmp, pw)
            im = render.render_page(doc, pl[0].page - 1, dpi=72, max_px=330)
            doc.close()
            return im

        def done(im):
            im = ImageOps.expand(im, border=1, fill="#888888")
            self._img = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
            self.prev.configure(image=self._img)
            self.set_status(t("done"))

        self.run_task(work, done)

    def run(self, out=None):
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        ok, pw = self.password_for(src)
        if not ok:
            return
        out = out or self.ask_save(_stem(src) + "-signed.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        kw = self._kw()
        self.run_task(lambda prog: sign.stamp(src, out, password=pw, **kw), lambda pl: self.saved(out))


# ==========================================================================
class SecurityPanel(Panel):
    title_key = "tool_security"

    def build(self):
        self.file = self.file_row()
        tabs = ctk.CTkSegmentedButton(self.body, values=[t("add_pw"), t("remove_pw")], command=self._switch,
                                      font=self.font)
        tabs.set(t("add_pw"))
        tabs.pack(anchor=anchor(), pady=6)
        self.a = ctk.CTkFrame(self.body, fg_color="transparent")
        self.b = ctk.CTkFrame(self.body, fg_color="transparent")
        body = self.body
        self.body = self.a
        r = self.row(); self.label(r, "new_pw"); self.pw1 = self.entry(r, 220, show="•")
        r = self.row(); self.label(r, "confirm_pw"); self.pw2 = self.entry(r, 220, show="•")
        r = self.row()
        self.allow_print = ctk.CTkCheckBox(r, text=t("allow_print"), font=self.font); self.allow_print.select()
        self.allow_print.pack(side=side(), padx=4)
        self.allow_copy = ctk.CTkCheckBox(r, text=t("allow_copy"), font=self.font); self.allow_copy.select()
        self.allow_copy.pack(side=side(), padx=12)
        r = self.row(); self.button(r, "run_protect", self.protect, primary=True)
        self.body = self.b
        r = self.row(); self.label(r, "current_pw"); self.pw_cur = self.entry(r, 220, show="•")
        r = self.row(); self.button(r, "run_unlock", self.unlock, primary=True)
        self.body = body
        ctk.CTkLabel(self.body, text=t("pw_note"), font=self.font, text_color="gray55",
                     wraplength=600, justify=justify()).pack(anchor=anchor(), side="bottom", pady=8)
        self.a.pack(fill="x")

    def _switch(self, v):
        self.a.pack_forget(); self.b.pack_forget()
        (self.a if v == t("add_pw") else self.b).pack(fill="x")

    def protect(self, out=None):
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        p1, p2 = self.pw1.get(), self.pw2.get()
        if p1 != p2:
            return self.set_status(t("pw_mismatch"), error=True)
        ok, cur = self.password_for(src)
        if not ok:
            return
        out = out or self.ask_save(_stem(src) + "-protected.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        ap, ac = bool(self.allow_print.get()), bool(self.allow_copy.get())
        self.run_task(lambda prog: security.protect(src, out, p1, allow_print=ap, allow_copy=ac,
                                                    current_password=cur), lambda r: self.saved(out))

    def unlock(self, out=None):
        src = self.file.get()
        if not src:
            return self.set_status(t("need_file"), error=True)
        pw = self.pw_cur.get()
        out = out or self.ask_save(_stem(src) + "-unlocked.pdf", ".pdf", PDF_TYPES)
        if not out:
            return
        self.run_task(lambda prog: security.unlock(src, out, pw), lambda r: self.saved(out))


PANELS = [
    ("merge", MergePanel), ("split", SplitPanel), ("organize", OrganizePanel), ("images", ImagesPanel),
    ("compress", CompressPanel), ("convert", ConvertPanel), ("ocr", OcrPanel), ("sign", SignPanel),
    ("security", SecurityPanel),
]
