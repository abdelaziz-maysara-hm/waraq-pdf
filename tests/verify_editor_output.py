"""Re-open the --gui-drive output with PyMuPDF (run from CI, after the exe).

    python tests/verify_editor_output.py OUTDIR
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pymupdf as fitz  # PyMuPDF

AR_TEXT = "مربع نص عربي — تحرير 0.3"
EN_TEXT = "English text box — editor 0.3"
NOTE_TEXT = "ملاحظة لاصقة"
REDACT_WORD = "الفصل الأول"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()



def _pymupdf_annots(page):
    """Yield (type_name, content) for each annotation. Safe on PyMuPDF 1.x and 2.x."""
    out = []
    annot = getattr(page, "first_annot", None)
    if annot is None:
        try:
            annots = page.annots()
        except Exception:
            annots = None
        if annots:
            for a in annots:
                try:
                    typ = a.type
                    name = typ[1] if isinstance(typ, tuple) else str(typ)
                    content = (a.info or {}).get("content") or ""
                    out.append((name.lstrip("/"), content))
                except Exception:
                    continue
        return out
    while annot is not None:
        try:
            typ = annot.type
            name = typ[1] if isinstance(typ, tuple) else str(typ)
            content = (annot.info or {}).get("content") or ""
            out.append((name.lstrip("/"), content))
        except Exception:
            pass
        annot = annot.next
    return out

def main(argv=None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if len(args) != 1:
        print("usage: python tests/verify_editor_output.py OUTDIR", file=sys.stderr)
        return 2
    out = Path(args[0])
    original = out / "original.pdf"
    edited = out / "edited.pdf"
    expected = (out / "original.sha256").read_text(encoding="ascii").split()[0]
    if not original.is_file() or not edited.is_file():
        print(f"FAIL: missing files in {out}", file=sys.stderr)
        return 1
    if _sha(original) != expected:
        print("FAIL: original.pdf was modified", file=sys.stderr)
        return 1
    if edited.stat().st_size <= 1000:
        print("FAIL: edited.pdf is too small", file=sys.stderr)
        return 1

    doc = fitz.open(edited)
    assert doc.page_count >= 2
    pairs = _pymupdf_annots(doc[0])
    names = {name for name, _ in pairs}
    needed = {"Highlight", "FreeText", "Ink", "Square", "Circle", "Text", "Stamp"}
    missing = needed - names
    if missing:
        print(f"FAIL: missing annot types: {missing} (have {names})", file=sys.stderr)
        return 1
    contents = "\n".join(text for _, text in pairs)
    for needle in (AR_TEXT, EN_TEXT, NOTE_TEXT):
        if needle not in contents:
            print(f"FAIL: missing text {needle!r} in annot contents:\n{contents}", file=sys.stderr)
            return 1
    # Rasterized redacted page should not contain the secret as extractable text
    # in any form (logical or visual). Whiteout is checked with Waraq's extractor
    # because PyMuPDF returns Arabic presentation forms.
    page1_raw = doc[1].get_text("text")
    doc.close()
    if REDACT_WORD in page1_raw:
        print(f"FAIL: redacted word still present on page 1 (PyMuPDF)\n{page1_raw}", file=sys.stderr)
        return 1
    from waraq.core.document import Document
    wdoc = Document(edited)
    if "رقم الهاتف" not in wdoc.page_text(0):
        print("FAIL: whiteout should leave the text in the file", file=sys.stderr)
        return 1
    if REDACT_WORD in wdoc.page_text(1):
        print("FAIL: redacted word still present on page 1 (Waraq extract)", file=sys.stderr)
        return 1
    page0 = wdoc.page_text(0)
    if "تاريخ الإصدار" in page0:
        print("FAIL: in-place original line still present on page 0", file=sys.stderr)
        return 1
    if "تاريخ التحرير 0.4" not in page0:
        print("FAIL: in-place new text missing on page 0", file=sys.stderr)
        print(page0[150:400], file=sys.stderr)
        return 1
    leftover = [im for im in wdoc.list_content_images(0)
                if im.get("width", 0) > 2 and im.get("height", 0) > 2]
    if leftover:
        print(f"FAIL: content image still present after delete: {leftover}", file=sys.stderr)
        return 1
    if "مسودة 0.5" not in page0:
        print("FAIL: watermark text missing on page 0", file=sys.stderr)
        print(page0[:400], file=sys.stderr)
        return 1
    if "تقرير" not in page0 or "DOC-0001" not in page0:
        print("FAIL: header/footer/Bates missing on page 0", file=sys.stderr)
        print(page0[:400], file=sys.stderr)
        return 1
    links = wdoc.list_page_links(0)
    if not any(lk.get("uri") == "https://netsecatlas.com" for lk in links):
        print(f"FAIL: URI link missing: {links}", file=sys.stderr)
        return 1
    if not any(lk.get("kind") == "goto" and lk.get("dest_page") == 1 for lk in links):
        print(f"FAIL: go-to-page link missing: {links}", file=sys.stderr)
        return 1
    import pikepdf
    from waraq.core.forms import list_fields
    with pikepdf.open(edited) as pdf:
        fields = {f.name: f for f in list_fields(pdf)}
    needed_fields = ("full_name", "agree", "city", "gender", "sig1")
    missing_f = [n for n in needed_fields if n not in fields]
    if missing_f:
        print(f"FAIL: missing form fields {missing_f} have {list(fields)}", file=sys.stderr)
        return 1
    if "عبد العزيز" not in str(fields["full_name"].value):
        print(f"FAIL: text field value missing: {fields['full_name'].value!r}", file=sys.stderr)
        return 1
    if fields["sig1"].kind != "signature":
        print(f"FAIL: sig1 is {fields['sig1'].kind}, not a signature placeholder", file=sys.stderr)
        return 1
    titles = [title for _, title, _ in wdoc.outline()]
    for needle in ("مقدمة", "التفاصيل المحدّثة", "خاتمة"):
        if needle not in titles:
            print(f"FAIL: bookmark {needle!r} missing in {titles}", file=sys.stderr)
            return 1
    if "مؤقت" in titles:
        print(f"FAIL: deleted bookmark still present: {titles}", file=sys.stderr)
        return 1
    if len(wdoc) >= 3:
        para = wdoc.page_text(len(wdoc) - 1)
        if "lantern-oak" in para or "revised in version 0.6" not in para:
            print("FAIL: English paragraph reflow missing or leftover on last page", file=sys.stderr)
            print(para[:400], file=sys.stderr)
            return 1
        if "مشكاة-الزيتون" in para or "صندوق-الندى" not in para:
            print("FAIL: Arabic paragraph reflow missing or leftover on last page", file=sys.stderr)
            print(para[:500], file=sys.stderr)
            return 1
        if "overflow-kestrel" in para or "shrink-marigold" not in para:
            print("FAIL: overflow shrink missing or leftover on last page", file=sys.stderr)
            print(para[-400:], file=sys.stderr)
            return 1
        if "BELOW-OVERFLOW-MARKER" not in para or "BELOW-EN-MARKER" not in para:
            print("FAIL: paragraph markers missing after reflow", file=sys.stderr)
            return 1
    fdoc = fitz.open(edited)
    uri_ok = goto_ok = False
    for lk in fdoc[0].get_links() or []:
        if lk.get("kind") == fitz.LINK_URI and lk.get("uri") == "https://netsecatlas.com":
            uri_ok = True
        if lk.get("kind") == fitz.LINK_GOTO and lk.get("page") == 1:
            goto_ok = True
    fdoc.close()
    if not (uri_ok and goto_ok):
        print(f"FAIL: PyMuPDF links uri={uri_ok} goto={goto_ok}", file=sys.stderr)
        return 1
    wdoc.close()
    print(f"PyMuPDF verification OK  {edited}  annots={sorted(names)}")
    report = out / "gui_drive_report.json"
    if report.is_file():
        data = json.loads(report.read_text(encoding="utf-8"))
        print(f"gui-drive report: {data.get('passed')}/{data.get('total')} passed")
        if data.get("failed"):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
