"""Small modal dialogs used by the viewer/editor."""
from __future__ import annotations

import customtkinter as ctk

from . import i18n
from .i18n import t


def work_area(win):
    """(x0, y0, x1, y1) of the screen area not covered by the taskbar."""
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    import sys
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
                if r.right > r.left and r.bottom > r.top:
                    return r.left, r.top, r.right, r.bottom
        except Exception:
            pass
    return 0, 0, sw, sh


def _decoration(win):
    """Height of the window frame (title bar + borders) in pixels."""
    try:
        d = win.winfo_rooty() - win.winfo_y()
        if win.winfo_ismapped() and 0 < d < 120:
            return d + 8          # + bottom border
    except Exception:
        pass
    return 40


def _center(win, master):
    try:
        win.update_idletasks()
        # an unmapped window reports 1x1; use the size we asked for
        ww, wh = getattr(win, "_waraq_px", None) or (max(win.winfo_width(), win.winfo_reqwidth()),
                                                      max(win.winfo_height(), win.winfo_reqheight()))
        x = master.winfo_rootx() + (master.winfo_width() - ww) // 2
        y = master.winfo_rooty() + (master.winfo_height() - wh) // 3
        # keep the whole dialog (and its OK/Cancel row) on the screen
        ax0, ay0, ax1, ay1 = work_area(win)            # stay above the taskbar
        x = max(ax0, min(x, ax1 - ww))
        # geometry "+x+y" places the outer frame; the title bar and borders sit
        # on top of the client height, so leave room for them as well
        deco = _decoration(win)
        y = max(ay0, min(y, ay1 - wh - deco))
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
    except Exception:
        pass


class TextDialog(ctk.CTkToplevel):
    """Multi-line text entry with a live preview rendered exactly like the PDF output.

    (Tk on Linux cannot shape Arabic while typing; the preview shows the
    real result.)"""

    def __init__(self, master, app, text="", size=14.0, family="naskh", title_key="text_title",
                 box=(240, 80), overflow="auto", show_overflow=False):
        super().__init__(master)
        self.app = app
        self.title(i18n.raw(title_key))
        self.result = None
        self.size_v = size
        self.family = family
        self.box = box
        self._job = None
        self._img = None
        rtl = i18n.is_rtl()
        side = "right" if rtl else "left"
        # Packing order matters: Tk shrinks the widgets packed *last* when the
        # window is too small, so the OK/Cancel row and the options are packed
        # first at the bottom and the text box last.  The buttons therefore stay
        # visible at any window size; the text box gets the remaining space and
        # scrolls.
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=14, pady=(6, 14))
        far = "left" if rtl else "right"
        self.ok_btn = ctk.CTkButton(btns, text=t("ok"), width=100, command=self._ok, font=app.app_font)
        self.ok_btn.pack(side=far, padx=4)
        self.cancel_btn = ctk.CTkButton(btns, text=t("cancel"), width=100, fg_color="gray40",
                                        command=self.destroy, font=app.app_font)
        self.cancel_btn.pack(side=far, padx=4)
        self.prev = ctk.CTkLabel(self, text="", fg_color="white", corner_radius=4, width=440, height=90)
        self.prev.pack(side="bottom", padx=14, pady=4)
        ctk.CTkLabel(self, text=t("text_preview"), font=app.app_font, text_color="gray55").pack(
            side="bottom", anchor="e" if rtl else "w", padx=14, pady=(8, 0))
        self.overflow = overflow if overflow in ("auto", "shrink", "grow") else "auto"
        self.ov_menu = None
        if show_overflow:
            ov_row = ctk.CTkFrame(self, fg_color="transparent")
            ov_row.pack(side="bottom", fill="x", padx=14, pady=(6, 0))
            ctk.CTkLabel(ov_row, text=t("overflow_label"), font=app.app_font).pack(side=side, padx=4)
            self.ov_opts = {
                t("overflow_auto"): "auto",
                t("overflow_shrink"): "shrink",
                t("overflow_grow"): "grow",
            }
            self.ov_menu = ctk.CTkOptionMenu(ov_row, values=list(self.ov_opts), width=260,
                                             font=app.app_font)
            inv = {v: k for k, v in self.ov_opts.items()}
            self.ov_menu.set(inv.get(self.overflow, t("overflow_auto")))
            self.ov_menu.pack(side=side, padx=4)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(side="bottom", fill="x", padx=14)
        ctk.CTkLabel(row, text=t("font_size"), font=app.app_font).pack(side=side, padx=4)
        self.size_menu = ctk.CTkOptionMenu(row, values=[str(s) for s in (8, 10, 12, 14, 16, 18, 20, 24, 28, 36, 48)],
                                           width=70, command=lambda v: self._changed(), font=app.app_font)
        self.size_menu.set(str(int(size)) if float(size).is_integer() else str(size))
        self.size_menu.pack(side=side, padx=4)
        ctk.CTkLabel(row, text=t("font_family"), font=app.app_font).pack(side=side, padx=4)
        self.fam_opts = {t("font_naskh"): "naskh", t("font_sans"): "sans"}
        self.fam_menu = ctk.CTkOptionMenu(row, values=list(self.fam_opts), width=140,
                                          command=lambda v: self._changed(), font=app.app_font)
        self.fam_menu.set([k for k, v in self.fam_opts.items() if v == family][0])
        self.fam_menu.pack(side=side, padx=4)
        tw, th = self._fit_text_box(text)
        self.tb = ctk.CTkTextbox(self, width=tw, height=th, font=app.text_font, wrap="word")
        self.tb.pack(side="top", padx=14, pady=(14, 6), fill="both", expand=True)
        if text:
            self.tb.insert("1.0", text)
        try:
            self.tb._textbox.tag_configure("rtl", justify="right")
            if rtl:
                self.tb._textbox.tag_add("rtl", "1.0", "end")
        except Exception:
            pass
        self.tb.bind("<KeyRelease>", lambda e: self._changed())
        self.bind("<Control-Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self._changed()
        self.resizable(True, True)
        self._fit_window()
        _center(self, master)
        self.after(60, self._focus)
        # once the window is on screen Tk knows the real wrap width: fit again
        self.after(150, lambda: (self._fit_window(), _center(self, master)))

    # sizing ---------------------------------------------------------------
    def _scaling(self):
        try:
            from customtkinter import ScalingTracker
            return ScalingTracker.get_widget_scaling(self) or 1.0
        except Exception:
            return 1.0

    def _fit_text_box(self, text):
        """Text box size (CTk units) that shows the whole text when the screen allows.

        Width grows with the longest line up to 70 % of the screen; height
        follows the wrapped line count up to about half the screen (the rest
        scrolls).  Never smaller than the old 440 x 120 box.
        """
        import math
        import tkinter.font as tkfont

        sc = self._scaling()
        sw = self.winfo_screenwidth() / sc
        sh = self.winfo_screenheight() / sc
        try:
            f = self.app.text_font
            fnt = tkfont.Font(family=f.cget("family"), size=f.cget("size"))
            # CTkFont sizes are unscaled; measure() returns pixels at scale 1 for them
            line_h = fnt.metrics("linespace") * 1.25
            measure = fnt.measure
        except Exception:
            line_h, measure = 24.0, (lambda s: 9 * len(s))
        paras = (text or "").split("\n") or [""]
        longest = max((measure(p) for p in paras), default=0)
        width = int(min(max(440, longest / 2.5 + 40, 640 if len(text or "") > 120 else 440), sw * 0.65))
        avail = max(width - 30, 100)
        lines = sum(max(1, math.ceil(measure(p) / avail)) for p in paras) + 1
        height = int(min(max(120, lines * line_h + 16), sh * 0.5))
        return width, height

    def _fit_window(self):
        """Grow the text box to the real wrapped line count, then fit the window.

        Tk itself counts the display lines (``count -displaylines``), so the
        estimate in ``_fit_text_box`` only has to get the width right.  The
        window never exceeds the screen and the buttons always stay inside it.
        """
        try:
            sc = self._scaling()
            ax0, ay0, ax1, ay1 = work_area(self)
            sw, sh = ax1 - ax0, ay1 - ay0
            tk_text = self.tb._textbox
            import tkinter.font as tkfont
            fnt = tkfont.Font(font=tk_text.cget("font"))
            line_px = fnt.metrics("linespace") + int(tk_text.cget("spacing1") or 0) + int(tk_text.cget("spacing3") or 0)
            for _ in range(2):
                self.update_idletasks()
                n = tk_text.count("1.0", "end", "displaylines")
                n = (n[0] if isinstance(n, tuple) else n) or 1
                need_px = (n + 2) * line_px + 24
                cap_px = int(sh * 0.5)
                self.tb.configure(height=max(120, min(need_px, cap_px)) / sc)
            self.update_idletasks()
            w = min(self.winfo_reqwidth(), int(sw * 0.9))
            h = min(self.winfo_reqheight(), int(sh * 0.9) - _decoration(self))
            rest = self.winfo_reqheight() - self.tb.winfo_reqheight()
            self.minsize(min(w, int(480 * sc)), min(h, rest + int(80 * sc)))
            self.geometry(f"{int(w / sc)}x{int(h / sc)}")
            self._waraq_px = (w, h)
        except Exception:
            pass

    def _focus(self):
        try:
            self.grab_set()
            self.tb.focus_set()
        except Exception:
            pass

    def get_text(self):
        return self.tb.get("1.0", "end").rstrip("\n")

    def _changed(self):
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(150, self._render)

    def _render(self):
        self._job = None
        try:
            import pypdfium2 as pdfium
            from ..core.textlayout import text_box_pdf

            w, h = self.box
            data = text_box_pdf(w, h, self.get_text(), family=self.fam_opts.get(self.fam_menu.get(), "naskh"),
                                size=float(self.size_menu.get()))
            doc = pdfium.PdfDocument(data)
            pg = doc[0]
            sc = min(1.6, 430 / max(w, 1))
            im = pg.render(scale=sc).to_pil()
            pg.close()
            doc.close()
            if im.height > 160:
                im = im.crop((0, 0, im.width, 160))
            self._img = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
            self.prev.configure(image=self._img)
        except Exception:
            pass

    def _ok(self):
        overflow = self.overflow
        if self.ov_menu is not None:
            overflow = self.ov_opts.get(self.ov_menu.get(), self.overflow)
        self.result = {"text": self.get_text(), "size": float(self.size_menu.get()),
                       "family": self.fam_opts.get(self.fam_menu.get(), "naskh"),
                       "overflow": overflow}
        self.destroy()


class AskDialog(ctk.CTkToplevel):
    """Question with up to three buttons; ``result`` is the chosen key or None."""

    def __init__(self, master, app, title, message, buttons):
        super().__init__(master)
        self.title(title)
        self.result = None
        self.resizable(False, False)
        rtl = i18n.is_rtl()
        ctk.CTkLabel(self, text=message, font=app.app_font, wraplength=420,
                     justify="right" if rtl else "left").pack(padx=20, pady=(20, 12))
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 16))
        for key, label, primary in buttons:
            ctk.CTkButton(row, text=label, width=110, font=app.app_font,
                          **({} if primary else {"fg_color": "gray40"}),
                          command=lambda k=key: self._done(k)).pack(side="left" if rtl else "right", padx=4)
        self.bind("<Escape>", lambda e: self.destroy())
        _center(self, master)
        self.after(60, self._grab)

    def _grab(self):
        try:
            self.grab_set()
        except Exception:
            pass

    def _done(self, k):
        self.result = k
        self.destroy()



class SpecDialog(ctk.CTkToplevel):
    """A small labelled-fields dialog. ``fields`` is a list of dicts:

    key, label (already translated), kind = text|int|float|choice|check,
    default, values (for choice).
    """

    def __init__(self, master, app, title, fields, note=""):
        super().__init__(master)
        self.app = app
        self.title(title)
        self.result = None
        self._vars = {}
        self._widgets = {}
        rtl = i18n.is_rtl()
        anchor = "e" if rtl else "w"
        if note:
            ctk.CTkLabel(self, text=note, wraplength=420, font=app.app_font,
                         text_color="gray55", justify="right" if rtl else "left").pack(
                fill="x", padx=14, pady=(12, 4))
        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(fill="both", expand=True, padx=14, pady=6)
        for f in fields:
            key, kind = f["key"], f.get("kind", "text")
            row = ctk.CTkFrame(grid, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=f["label"], font=app.app_font, width=140,
                         anchor=anchor).pack(side="right" if rtl else "left", padx=4)
            default = f.get("default", "")
            if kind == "check":
                var = ctk.BooleanVar(value=bool(default))
                w = ctk.CTkCheckBox(row, text="", variable=var, font=app.app_font)
                w.pack(side="right" if rtl else "left")
                self._vars[key] = var
            elif kind == "choice":
                values = [str(v) for v in f.get("values") or []]
                start = str(default) if default not in (None, "") else (values[0] if values else "")
                w = ctk.CTkOptionMenu(row, values=values or [""], width=240, font=app.app_font)
                if start in values:
                    w.set(start)
                w.pack(side="right" if rtl else "left", fill="x", expand=True)
                self._widgets[key] = w
            else:
                w = ctk.CTkEntry(row, width=260, font=app.text_font,
                                 justify="right" if rtl else "left")
                if default not in (None, ""):
                    w.insert(0, str(default))
                w.pack(side="right" if rtl else "left", fill="x", expand=True)
                self._widgets[key] = (w, kind)
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(6, 14))
        far = "left" if rtl else "right"
        ctk.CTkButton(btns, text=t("ok"), width=100, command=self._ok, font=app.app_font).pack(side=far, padx=4)
        ctk.CTkButton(btns, text=t("cancel"), width=100, fg_color="gray40",
                      command=self.destroy, font=app.app_font).pack(side=far, padx=4)
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        _center(self, master)
        self.after(60, self._focus)

    def _focus(self):
        try:
            self.grab_set()
            for w, _kind in self._widgets.values() if False else []:
                pass
            for item in self._widgets.values():
                w = item[0] if isinstance(item, tuple) else item
                if hasattr(w, "focus_set"):
                    w.focus_set()
                    break
        except Exception:
            pass

    def _ok(self):
        out = {}
        for k, var in self._vars.items():
            out[k] = bool(var.get())
        for k, item in self._widgets.items():
            if isinstance(item, tuple):
                w, kind = item
                raw = w.get().strip()
                if kind == "int":
                    try:
                        out[k] = int(raw) if raw else 0
                    except ValueError:
                        out[k] = 0
                elif kind == "float":
                    try:
                        out[k] = float(raw) if raw else 0.0
                    except ValueError:
                        out[k] = 0.0
                else:
                    out[k] = raw
            else:
                out[k] = item.get()
        self.result = out
        self.destroy()
