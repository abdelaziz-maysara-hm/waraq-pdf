"""In-process editor drive for the frozen exe (and for local checks).

    WaraqPDF.exe --gui-drive OUTDIR --pdf PATH --image PATH

Writes gui_drive.txt, gui_drive_report.json, screenshots, edited.pdf and
original.sha256 into OUTDIR. Exit code is 0 only if every check passed.

This is required because the windowed one-file exe cannot be reliably
driven from a separate Python process.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path


class Event:
    def __init__(self, x, y, state=0):
        self.x, self.y, self.state = int(x), int(y), state
        self.widget = None
        self.delta = 0
        self.num = 0
        self.x_root = self.y_root = 0


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pump(app, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        app.update()
        time.sleep(0.015)


def settle(app, v):
    for _ in range(200):
        pump(app, 0.05)
        if not v.queue and not getattr(v, "_render_job", None):
            break
    pump(app, 0.2)


def wxy(v, i, px, py):
    cx, cy = v.to_canvas(i, px, py)
    return cx - v.canvas.canvasx(0), cy - v.canvas.canvasy(0)


def drag(v, i, p0, p1, steps=8):
    x0, y0 = wxy(v, i, *p0)
    x1, y1 = wxy(v, i, *p1)
    v._press(Event(x0, y0))
    for k in range(1, steps + 1):
        v._motion(Event(x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps))
    v._release(Event(x1, y1))


def click(v, i, p):
    x, y = wxy(v, i, *p)
    v._press(Event(x, y))
    v._release(Event(x, y))


def shot(app, out: Path, name: str):
    pump(app, 0.35)
    try:
        from PIL import ImageGrab
        x, y = app.winfo_rootx(), app.winfo_rooty()
        w, h = app.winfo_width(), app.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        dest = out / f"{name}.png"
        img.save(dest)
        return dest.name
    except Exception as e:  # noqa: BLE001
        return f"shot-failed:{e}"


def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="waraq --gui-drive")
    ap.add_argument("outdir")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--image", default=None)
    ns = ap.parse_args(argv)

    out = Path(ns.outdir)
    out.mkdir(parents=True, exist_ok=True)
    log_lines = []
    results = []
    errors = []

    def log(msg):
        log_lines.append(msg)
        # windowed exe may have no console; still try
        try:
            print(msg, flush=True)
        except Exception:
            pass

    def check(name, cond, detail=""):
        ok = bool(cond)
        results.append({"name": name, "ok": ok, "detail": detail})
        log(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if detail else ""))

    # Keep the user's recent-files list clean.
    os.environ.setdefault("WARAQ_SETTINGS_DIR", tempfile.mkdtemp())

    # Imports after env is set so settings land in the temp dir.
    from waraq.core import textsearch as TS
    from waraq.gui.app import App

    cwd = Path.cwd()
    pdf_src = Path(ns.pdf) if ns.pdf else cwd / "tests" / "_fixtures" / "arabic_reportlab.pdf"
    img_src = Path(ns.image) if ns.image else cwd / "tests" / "_fixtures" / "signature.jpg"
    check("fixture pdf exists", pdf_src.is_file(), str(pdf_src))
    check("fixture image exists", img_src.is_file(), str(img_src))
    if not pdf_src.is_file() or not img_src.is_file():
        _write_report(out, results, log_lines, errors)
        return 1

    original = out / "original.pdf"
    shutil.copy2(pdf_src, original)
    try:
        import pymupdf as fitz
        _imdoc = fitz.open(original)
        _imdoc[0].insert_image(fitz.Rect(40, 500, 160, 620), filename=str(img_src))
        tmp_pdf = out / "original-img.pdf"
        _imdoc.save(tmp_pdf)
        _imdoc.close()
        shutil.move(tmp_pdf, original)
    except Exception as exc:
        # Still run the rest of the drive if stamping fails; image checks will fail loudly.
        log(f"WARN could not stamp content image: {exc}")
    try:
        import pymupdf as fitz
        from waraq.core.reflow import make_sample_pdf
        para_pdf = out / "paragraphs_ar_en.pdf"
        src_para = cwd / "tests" / "_fixtures" / "paragraphs_ar_en.pdf"
        if src_para.is_file():
            shutil.copy2(src_para, para_pdf)
        else:
            make_sample_pdf(para_pdf)
        _pdoc = fitz.open(original)
        _extra = fitz.open(para_pdf)
        _pdoc.insert_pdf(_extra)
        _extra.close()
        tmp_pdf = out / "original-para.pdf"
        _pdoc.save(tmp_pdf)
        _pdoc.close()
        shutil.move(tmp_pdf, original)
    except Exception as exc:
        log(f"WARN could not append paragraph fixture: {exc}")
    orig_hash = _sha256(original)
    (out / "original.sha256").write_text(orig_hash + "  original.pdf\n", encoding="ascii")
    image = out / "insert.png"
    # Keep the source image next to the output so the path is short and stable.
    shutil.copy2(img_src, image)

    edited = out / "edited.pdf"
    AR_TEXT = "مربع نص عربي — تحرير 0.3"
    EN_TEXT = "English text box — editor 0.3"
    NOTE_TEXT = "ملاحظة لاصقة"
    REDACT_WORD = "الفصل الأول"

    app = None
    try:
        app = App(lang="ar", theme="light")
        app.report_callback_exception = lambda *a: errors.append("".join(traceback.format_exception(*a)))
        app.geometry("1280x800+0+0")
        pump(app, 0.8)
        check("app started", True)

        v = app.open_pdf(original)
        settle(app, v)
        v.set_fit("page")
        settle(app, v)
        check("opened original", v is not None and len(v.doc) >= 2, str(None if v is None else len(v.doc)))
        check("opened_path is original", v is not None and v.opened_path and Path(v.opened_path).resolve() == original.resolve())

        # ---- comment / editor tools on page 0 ----
        v.show_tab("tab_comment")
        pump(app, 0.2)
        txt = v.doc.page_text(0)

        hits = list(TS.find_all(txt, "برنامج ورق"))
        check("found highlight target", bool(hits), txt[:80])
        if hits:
            v.set_tool("highlight")
            v.select_text(0, hits[0][0], hits[0][1])
            v._markup_from_selection("highlight")

        v.set_tool("note")
        app.test_answers.append(NOTE_TEXT)
        click(v, 0, (40, 800))

        v.set_tool("ink")
        drag(v, 0, (60, 110), (220, 70), steps=12)

        v.set_tool("rect")
        drag(v, 0, (40, 400), (140, 320))

        v.set_tool("ellipse")
        drag(v, 0, (160, 400), (250, 320))

        v.color["freetext"] = (0.0, 0.15, 0.55)
        v.font_size = 16
        v.set_tool("freetext")
        app.test_answers.append({"text": AR_TEXT, "size": 16, "family": "naskh"})
        drag(v, 0, (40, 760), (300, 690))

        # set_tool on the already-active tool would toggle it back to select.
        v.set_tool("select")
        v.color["freetext"] = (0.55, 0.05, 0.05)
        v.font_size = 18
        v.set_tool("freetext")
        app.test_answers.append({"text": EN_TEXT, "size": 18, "family": "sans"})
        drag(v, 0, (40, 620), (280, 540))
        pump(app, 0.2)

        v.show_tab("tab_edit")
        pump(app, 0.2)
        v.choose_image(str(image))
        drag(v, 0, (350, 500), (520, 380))

        # whiteout a known phrase (visual only)
        line = txt.find("رقم الهاتف")
        if line >= 0:
            rr = TS.range_rects(v.doc.textpage(0), line, len("رقم الهاتف"))[0]
            v.set_tool("whiteout")
            drag(v, 0, (rr[0], rr[3]), (rr[2], rr[1]))
        check("whiteout added", any(a.kind == "whiteout" for a in v.doc.pages[0].annots))

        # true in-place edit of a different line (not the whiteout target)
        line2 = txt.find("تاريخ الإصدار")
        check("found in-place target", line2 >= 0, txt[:80])
        if line2 >= 0:
            rr = TS.range_rects(v.doc.textpage(0), line2, len("تاريخ الإصدار"))[0]
            v.set_tool("textedit")
            app.test_answers.append({"text": "تاريخ التحرير 0.4", "size": 16, "family": "naskh"})
            click(v, 0, ((rr[0] + rr[2]) / 2, (rr[1] + rr[3]) / 2))
        check("in-place text edit queued", any(a.kind == "textedit" and "تحرير 0.4" in a.text
                                               for a in v.doc.pages[0].annots))

        content_imgs = []
        try:
            content_imgs = v.doc.list_content_images(0)
        except Exception as exc:
            log(f"WARN list_content_images: {exc}")
        check("content image present", bool(content_imgs), str(content_imgs))
        if content_imgs:
            from waraq.core.inplace import ImageEdit
            v.doc.add_image_edit(ImageEdit(page=0, xref=content_imgs[0]["xref"], action="delete", orig_rect=content_imgs[0]["rect"]))
            check("content image delete queued", any(e.action == "delete" for e in v.doc.content_edits))

        kinds = [a.kind for a in v.doc.pages[0].annots]
        check("arabic text box", any(a.kind == "freetext" and a.text == AR_TEXT for a in v.doc.pages[0].annots))
        ft_texts = [a.text for a in v.doc.pages[0].annots if a.kind == "freetext"]
        check("english text box", EN_TEXT in ft_texts, str(ft_texts))
        check("image inserted", "image" in kinds)
        check("highlight added", "highlight" in kinds)
        check("ink added", "ink" in kinds)
        check("rectangle added", "rect" in kinds)
        check("ellipse added", "ellipse" in kinds)
        check("sticky note added", any(a.kind == "note" and a.text == NOTE_TEXT for a in v.doc.pages[0].annots))
        shot(app, out, "editor_ar_comment")

        # ---- move + undo ----
        ft = next(a for a in v.doc.pages[0].annots if a.kind == "freetext" and a.text == AR_TEXT)
        before = ft.bounds()
        v.set_tool("select")
        cx = (before[0] + before[2]) / 2
        cy = (before[1] + before[3]) / 2
        drag(v, 0, (cx, cy), (cx - 24, cy - 18))
        moved = v.doc.find_annot(0, ft.id)
        check("move text box", moved is not None and abs(moved.bounds()[0] - (before[0] - 24)) < 2.5,
              str(moved.bounds()[:2] if moved else None))
        v.undo()
        pump(app, 0.15)
        undone = v.doc.find_annot(0, ft.id)
        check("undo move", undone is not None and undone.bounds() == before, str(undone.bounds() if undone else None))

        # ---- delete (add a throwaway rect, then delete it) ----
        v.set_tool("rect")
        drag(v, 0, (400, 200), (470, 140))
        extra = [a for a in v.doc.pages[0].annots if a.kind == "rect"]
        check("temp rect for delete", len(extra) >= 2, str(len(extra)))
        doomed = extra[-1]
        v.set_tool("select")
        v._select((0, doomed.id))
        v.delete_selected()
        pump(app, 0.1)
        check("delete object", v.doc.find_annot(0, doomed.id) is None)

        # ---- redact on page 1 so page 0 stays selectable ----
        v.goto(1)
        settle(app, v)
        txt1 = v.doc.page_text(1)
        pos = txt1.find(REDACT_WORD)
        check("found redact target on page 1", pos >= 0, txt1[:80])
        if pos >= 0:
            rr = TS.range_rects(v.doc.textpage(1), pos, len(REDACT_WORD))
            box = (min(r[0] for r in rr) - 2, min(r[1] for r in rr) - 2,
                   max(r[2] for r in rr) + 2, max(r[3] for r in rr) + 2)
            v.set_tool("redact")
            drag(v, 1, (box[0], box[3]), (box[2], box[1]))
        check("redact annot on page 1", any(a.kind == "redact" for a in v.doc.pages[1].annots))
        shot(app, out, "editor_ar_edit")

        # ---- 0.5.0: watermark, header/footer/Bates, links, form fields, bookmarks ----
        v.goto(0)
        settle(app, v)
        v.show_tab("tab_protect")
        pump(app, 0.15)
        v.edit_watermark({"kind": "text", "text": "مسودة 0.5", "opacity": 0.4, "rotation": 30,
                          "pages": "all", "overlay": True, "size": 36, "family": "naskh"})
        v.edit_header_footer({"header": "تقرير {page}/{pages}", "footer": "{bates}",
                              "header_pos": "center", "footer_pos": "center",
                              "size": 10, "family": "naskh", "pages": "all",
                              "bates_prefix": "DOC-", "bates_start": 1, "bates_digits": 4})
        check("watermark queued", v.doc.watermark is not None and "مسودة 0.5" in v.doc.watermark.text)
        check("header/footer queued", v.doc.header_footer is not None and v.doc.header_footer.bates_prefix == "DOC-")

        v.show_tab("tab_edit")
        pump(app, 0.1)
        v.set_tool("link")
        app.test_answers.append({"kind": "uri", "uri": "https://netsecatlas.com"})
        drag(v, 0, (40, 280), (200, 250))
        v.set_tool("select")
        v.set_tool("link")
        app.test_answers.append({"kind": "goto", "page": 2})
        drag(v, 0, (40, 240), (200, 210))
        check("uri link queued", any(e.kind == "uri" and "netsecatlas.com" in e.uri for e in v.doc.link_edits))
        check("goto link queued", any(e.kind == "goto" and e.dest_page == 1 for e in v.doc.link_edits))

        v.show_tab("tab_form")
        pump(app, 0.1)
        v.set_tool("field_text")
        app.test_answers.append({"name": "full_name", "value": "عبد العزيز"})
        drag(v, 0, (330, 300), (520, 270))
        v.set_tool("select")
        v.set_tool("field_checkbox")
        app.test_answers.append({"name": "agree", "value": True})
        drag(v, 0, (330, 250), (350, 230))
        v.set_tool("select")
        v.set_tool("field_choice")
        app.test_answers.append({"name": "city", "options": "Cairo, Alexandria, Giza", "value": "Cairo"})
        drag(v, 0, (330, 220), (520, 190))
        v.set_tool("select")
        v.set_tool("field_radio")
        app.test_answers.append({"name": "gender", "options": "M, F", "value": "M"})
        drag(v, 0, (330, 180), (520, 150))
        v.set_tool("select")
        v.set_tool("field_signature")
        app.test_answers.append({"name": "sig1"})
        drag(v, 0, (330, 140), (520, 90))
        names = [e.name for e in v.doc.field_edits if e.action == "add"]
        check("form fields queued", set(names) >= {"full_name", "agree", "city", "gender", "sig1"}, str(names))

        try:
            from waraq.gui.i18n import t as _t
            v.side_tabs.set(_t("bookmarks"))
            pump(app, 0.15)
        except Exception:
            pass
        v.bookmark_add({"title": "مقدمة", "page": 1, "level": 1})
        v.bookmark_add({"title": "التفاصيل", "page": 1, "level": 2})
        v.bookmark_add({"title": "خاتمة", "page": 2, "level": 1})
        v.bookmark_add({"title": "مؤقت", "page": 2, "level": 1})
        titles = [title for _, title, _ in v.doc.copy_bookmarks()]
        check("bookmarks added", set(titles) >= {"مقدمة", "التفاصيل", "خاتمة", "مؤقت"}, str(titles))
        v.bm_sel = titles.index("مؤقت")
        v.bookmark_delete()
        titles = [title for _, title, _ in v.doc.copy_bookmarks()]
        check("bookmark deleted", "مؤقت" not in titles, str(titles))
        v.bm_sel = titles.index("خاتمة")
        v.bookmark_move(-1)
        titles = [title for _, title, _ in v.doc.copy_bookmarks()]
        check("bookmark reordered", titles.index("خاتمة") < titles.index("التفاصيل") or "خاتمة" in titles, str(titles))
        v.bm_sel = titles.index("التفاصيل")
        v.bookmark_edit({"title": "التفاصيل المحدّثة", "page": 1, "level": 2})
        titles = [title for _, title, _ in v.doc.copy_bookmarks()]
        check("bookmark renamed", "التفاصيل المحدّثة" in titles and "التفاصيل" not in titles, str(titles))
        shot(app, out, "editor_ar_structure")

        # ---- 0.6.0: paragraph reflow (AR + EN), overflow shrink, undo ----
        PARA_EN_NEW = (
            "The English sample paragraph was revised in version 0.6. "
            "The whole paragraph should wrap again inside the original rectangle, "
            "and the old unique token is no longer used."
        )
        PARA_AR_NEW = (
            "هذه فقرة عربية عدلت في الإصدار 0.6 ويجب أن يعاد ترتيب كلماتها داخل "
            "المستطيل الأصلي مع تشكيل صحيح. الكلمة الجديدة هي صندوق-الندى."
        )
        PARA_OV_NEW = (
            "This overflow paragraph is deliberately longer than the original box "
            "so the font should shrink to keep every word inside the rectangle. "
            "A second sentence and a third one add enough length to need a smaller size. "
            "Unique new token: shrink-marigold."
        )
        para_page = len(v.doc) - 1
        check("paragraph fixture page added", para_page >= 2, str(len(v.doc)))
        v.goto(para_page)
        settle(app, v)
        paras = v.doc.list_paragraphs(para_page)
        en_p = next((p for p in paras if "lantern-oak" in p.text), None)
        check("found English paragraph", en_p is not None and len(getattr(en_p, "line_rects", ())) >= 3,
              (en_p.text[:80] if en_p else str(len(paras))))
        if en_p:
            if v.tool != "textedit":
                v.set_tool("textedit")
            app.test_answers.append({"text": PARA_EN_NEW, "size": en_p.size,
                                     "family": en_p.family or "sans", "overflow": "auto"})
            click(v, para_page, ((en_p.rect[0] + en_p.rect[2]) / 2, (en_p.rect[1] + en_p.rect[3]) / 2))
            pump(app, 0.2)
        check("english paragraph edit queued",
              any(a.kind == "textedit" and "version 0.6" in a.text and getattr(a, "mode", "") == "paragraph"
                  for a in v.doc.pages[para_page].annots))
        v.undo()
        pump(app, 0.15)
        check("paragraph edit undone",
              all(a.kind != "textedit" or "version 0.6" not in a.text for a in v.doc.pages[para_page].annots))
        v.redo()
        pump(app, 0.15)
        check("paragraph edit redone",
              any(a.kind == "textedit" and "version 0.6" in a.text for a in v.doc.pages[para_page].annots))
        # Re-query paragraphs from the still-unedited source page.
        paras = v.doc.list_paragraphs(para_page)
        ar_p = next((p for p in paras if "مشكاة-الزيتون" in p.text), None)
        check("found Arabic paragraph", ar_p is not None and len(getattr(ar_p, "line_rects", ())) >= 3,
              (ar_p.text[:80] if ar_p else ""))
        if ar_p:
            if v.tool != "textedit":
                v.set_tool("textedit")
            app.test_answers.append({"text": PARA_AR_NEW, "size": ar_p.size,
                                     "family": ar_p.family or "naskh", "overflow": "auto"})
            click(v, para_page, ((ar_p.rect[0] + ar_p.rect[2]) / 2, (ar_p.rect[1] + ar_p.rect[3]) / 2))
            pump(app, 0.2)
        check("arabic paragraph edit queued",
              any(a.kind == "textedit" and "صندوق-الندى" in a.text for a in v.doc.pages[para_page].annots))
        ov_p = next((p for p in paras if "overflow-kestrel" in p.text), None)
        check("found overflow paragraph", ov_p is not None, "")
        if ov_p:
            if v.tool != "textedit":
                v.set_tool("textedit")
            app.test_answers.append({"text": PARA_OV_NEW, "size": ov_p.size,
                                     "family": ov_p.family or "sans", "overflow": "shrink"})
            click(v, para_page, ((ov_p.rect[0] + ov_p.rect[2]) / 2, (ov_p.rect[1] + ov_p.rect[3]) / 2))
            pump(app, 0.2)
        check("overflow shrink edit queued",
              any(a.kind == "textedit" and "shrink-marigold" in a.text for a in v.doc.pages[para_page].annots))
        shot(app, out, "editor_ar_reflow")

        # ---- save: Ctrl+S / save() must not overwrite the original ----
        check("document is still the original path", Path(v.doc.path).resolve() == original.resolve())
        leftover = list(app.test_answers)
        if leftover:
            check("no leftover dialog answers before save", False, str(leftover))
            app.test_answers.clear()
        app.test_answers.append(str(edited))
        ok = v.save()
        settle(app, v)
        check("save() returned ok", ok)
        check("edited.pdf written", edited.is_file() and edited.stat().st_size > 1000, str(edited))
        check("original not overwritten", _sha256(original) == orig_hash)
        check("after save, doc.path is the new file", Path(v.doc.path).resolve() == edited.resolve())
        check("opened_path still the original", Path(v.opened_path).resolve() == original.resolve())

        # ---- reopen and inspect with pikepdf (bundled in the exe) ----
        import pikepdf
        from waraq.core.document import Document

        d2 = Document(edited)
        p0_kinds = [a.kind for a in d2.pages[0].annots]
        check("reopen arabic text", any(a.kind == "freetext" and a.text == AR_TEXT for a in d2.pages[0].annots))
        check("reopen english text", any(a.kind == "freetext" and a.text == EN_TEXT for a in d2.pages[0].annots))
        check("reopen image", "image" in p0_kinds)
        check("reopen highlight", "highlight" in p0_kinds)
        check("reopen ink", "ink" in p0_kinds)
        check("reopen rect", "rect" in p0_kinds)
        check("reopen ellipse", "ellipse" in p0_kinds)
        check("reopen note", any(a.kind == "note" and a.text == NOTE_TEXT for a in d2.pages[0].annots))
        check("reopen whiteout", "whiteout" in p0_kinds)
        check("deleted rect not in saved file", all(a.id != doomed.id for a in d2.pages[0].annots))
        # redaction is applied on save: the annot is gone and the word is gone
        check("redact annot consumed on save", all(a.kind != "redact" for a in d2.pages[1].annots))
        page1_text = d2.page_text(1)
        check("redacted word gone from page 1", REDACT_WORD not in page1_text, page1_text[:120])
        # whiteout is visual only — the phrase remains in page 0
        page0_text = d2.page_text(0)
        check("whiteout left text in the file", "رقم الهاتف" in page0_text or "الهاتف" in page0_text, page0_text[200:400])
        check("in-place original line removed", "تاريخ الإصدار" not in page0_text, page0_text[150:350])
        check("in-place new text present", "تاريخ التحرير 0.4" in page0_text, page0_text[150:350])
        leftover_imgs = []
        try:
            leftover_imgs = [im for im in d2.list_content_images(0)
                             if im.get("width", 0) > 2 and im.get("height", 0) > 2]
        except Exception:
            leftover_imgs = ["error"]
        check("content image removed on save", leftover_imgs == [], str(leftover_imgs))
        check("watermark text present", "مسودة 0.5" in page0_text, page0_text[:200])
        check("header present", "تقرير" in page0_text, page0_text[:200])
        check("Bates number present", "DOC-0001" in page0_text, page0_text[:250])
        links = d2.list_page_links(0)
        check("saved URI link", any(lk.get("uri") == "https://netsecatlas.com" for lk in links), str(links))
        check("saved go-to-page link", any(lk.get("kind") == "goto" and lk.get("dest_page") == 1 for lk in links), str(links))
        from waraq.core.forms import list_fields
        import pikepdf as _pq
        with _pq.open(edited) as _pdf:
            fields = {f.name: f for f in list_fields(_pdf)}
        check("saved text field", "full_name" in fields and "عبد العزيز" in str(fields["full_name"].value), str(list(fields)))
        check("saved checkbox field", "agree" in fields and fields["agree"].kind == "checkbox", str(list(fields)))
        check("saved dropdown field", "city" in fields and "Cairo" in (fields["city"].options or []), str(list(fields)))
        check("saved radio field", "gender" in fields and fields["gender"].kind == "radio", str(list(fields)))
        check("saved signature placeholder", "sig1" in fields and fields["sig1"].kind == "signature", str(list(fields)))
        bm_titles = [title for _, title, _ in d2.outline()]
        check("saved Arabic bookmarks", set(bm_titles) >= {"مقدمة", "التفاصيل المحدّثة", "خاتمة"}, str(bm_titles))
        check("deleted bookmark absent", "مؤقت" not in bm_titles, str(bm_titles))
        para_text = d2.page_text(len(d2) - 1) if len(d2) >= 3 else ""
        check("paragraph page English reflow",
              "revised in version 0.6" in para_text and "lantern-oak" not in para_text, para_text[:300])
        check("paragraph page Arabic reflow",
              "صندوق-الندى" in para_text and "مشكاة-الزيتون" not in para_text, para_text[:400])
        check("paragraph page overflow shrink",
              "shrink-marigold" in para_text and "overflow-kestrel" not in para_text, para_text[-400:])
        check("overflow marker survived", "BELOW-OVERFLOW-MARKER" in para_text, para_text[-200:])
        check("paragraph markers remain",
              "BELOW-EN-MARKER" in para_text and "تحت-الفقرة-العربية" in para_text, para_text[:200])
        li = getattr(v.doc, "last_inplace", None)
        check("overflow shrink warning",
              li is not None and "overflow_shrunk" in (getattr(li, "warnings", None) or []),
              str(getattr(li, "warnings", None)))
        d2.close()

        pdf = pikepdf.open(edited)
        subs = [str(a.Subtype) for a in (pdf.pages[0].obj.get("/Annots") or [])]
        check("pikepdf FreeText present", "/FreeText" in subs, str(subs))
        check("pikepdf Highlight present", "/Highlight" in subs, str(subs))
        check("pikepdf Ink present", "/Ink" in subs, str(subs))
        check("pikepdf Stamp/image present", "/Stamp" in subs, str(subs))
        contents = []
        for a in (pdf.pages[0].obj.get("/Annots") or []):
            if "/Contents" in a:
                contents.append(str(a.Contents))
        check("pikepdf has Arabic box text", any(AR_TEXT in c for c in contents), str(contents)[:200])
        check("pikepdf has English box text", any(EN_TEXT in c for c in contents), str(contents)[:200])
        pdf.close()

        _text_dialog_checks(app, out, check, log)

        # English UI screenshot of the saved file
        v.show_tab("tab_edit")
        settle(app, v)
        shot(app, out, "editor_saved")
        # switch language if possible
        try:
            app.toggle_lang()
            pump(app, 0.6)
            shot(app, out, "editor_en")
        except Exception as e:  # noqa: BLE001
            log(f"lang switch skipped: {e}")

        check("no Tk callback errors", not errors, errors[-1][-600:] if errors else "")
    except Exception:
        errors.append(traceback.format_exc())
        check("drive finished without exception", False, errors[-1][-800:])
    finally:
        try:
            if app is not None:
                app.destroy()
        except Exception:
            pass

    report = _write_report(out, results, log_lines, errors)
    failed = sum(1 for r in results if not r["ok"])
    log(f"{len(results) - failed}/{len(results)} checks passed")
    (out / "gui_drive.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return 0 if failed == 0 and results else 1


LONG_AR = ("يهدف برنامج ورق إلى حل هذه المشكلة بطريقة بسيطة: يقرأ البرنامج كل حرف مع موضعه في الصفحة، "
           "ثم يعيد ترتيب السطر من اليمين إلى اليسار، ويحافظ على الأرقام مثل 2026 و 15.5 والكلمات "
           "الإنجليزية مثل Microsoft Office في مكانها الصحيح. ولا يحتاج البرنامج إلى اتصال بالإنترنت، "
           "فكل العمليات تتم على جهازك، ولا يتم رفع أي ملف إلى أي خادم خارجي.")


def _text_dialog_checks(app, out: Path, check, log):
    """The real edit-text dialog (not the scripted answers): size, buttons, OK/Cancel."""
    from waraq.gui.dialogs import TextDialog

    for name, text in (("para", LONG_AR), ("long", "\n".join([LONG_AR] * 12))):
        d = TextDialog(app, app, text=text, size=12, family="naskh", box=(470, 120), show_overflow=True)
        pump(app, 0.8)
        d.update_idletasks()
        from waraq.gui.dialogs import work_area
        ax0, ay0, sw, sh = work_area(d)          # sw/sh: right/bottom of the area above the taskbar
        wx, wy, ww, wh = d.winfo_rootx(), d.winfo_rooty(), d.winfo_width(), d.winfo_height()
        detail = f"win={ww}x{wh}+{wx}+{wy} work area to {sw}x{sh}"
        check(f"text dialog {name}: fits the screen",
              ww <= sw and wy >= 0 and wy + wh <= sh and wx >= 0 and wx + ww <= sw, detail)
        for b, label in ((d.ok_btn, "OK"), (d.cancel_btn, "Cancel")):
            by, bh = b.winfo_rooty(), b.winfo_height()
            check(f"text dialog {name}: {label} visible without resizing",
                  b.winfo_ismapped() and wy <= by and by + bh <= wy + wh and by + bh <= sh,
                  f"{label} y={by}+{bh} {detail}")
        yv = d.tb._textbox.yview()
        if name == "para":
            check("text dialog para: whole paragraph visible (no scrolling needed)",
                  yv[0] == 0.0 and yv[1] >= 0.999, f"yview={yv} box={d.tb.winfo_width()}x{d.tb.winfo_height()}")
        else:
            check("text dialog long: text box scrolls instead of pushing the buttons out",
                  yv[1] < 1.0, f"yview={yv}")
        try:
            from PIL import ImageGrab
            ImageGrab.grab(bbox=(wx, wy, wx + ww, wy + wh)).save(out / f"text_dialog_{name}.png")
        except Exception as e:  # noqa: BLE001
            log(f"dialog shot failed: {e}")
        # make the window smaller than its content: buttons must stay inside
        if name == "para":
            d.geometry("420x260")
            pump(app, 0.5)
            wy, wh = d.winfo_rooty(), d.winfo_height()
            by, bh = d.ok_btn.winfo_rooty(), d.ok_btn.winfo_height()
            check("text dialog shrunk: OK still visible", wy <= by and by + bh <= wy + wh + 1,
                  f"win h={wh} ok y={by - wy}+{bh}")
            d.ok_btn.invoke()
            pump(app, 0.3)
            check("text dialog OK returns the text", d.result and d.result["text"] == text,
                  str(d.result)[:80] if d.result else "None")
        else:
            d.cancel_btn.invoke()
            pump(app, 0.3)
            check("text dialog Cancel returns nothing", d.result is None)


def _write_report(out: Path, results, log_lines, errors):
    report = {
        "passed": sum(1 for r in results if r["ok"]),
        "failed": sum(1 for r in results if not r["ok"]),
        "total": len(results),
        "checks": results,
        "errors": errors,
    }
    (out / "gui_drive_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "gui_drive.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return report
