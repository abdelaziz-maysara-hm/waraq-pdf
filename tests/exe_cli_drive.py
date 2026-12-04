"""Exercise every CLI command of the frozen WaraqPDF.exe and check the outputs.

The PyInstaller build is --windowed; stdout/stderr must be captured from pipes.
OCR is attempted and skipped (not failed) when no engine is installed.

Usage: python tests/exe_cli_drive.py dist/WaraqPDF.exe
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "_fixtures"
DATA = ROOT / "tests" / "data"

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  {detail}" if detail else ""), flush=True)


def source_lines() -> list[str]:
    return [l for l in (DATA / "arabic_lines.txt").read_text(encoding="utf-8").splitlines() if l.strip()]


def run_exe(exe: Path, args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(exe), *args],
        cwd=str(ROOT),
        capture_output=True,
        timeout=timeout,
    )


def decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def info_pages(exe: Path, pdf: Path, password: str | None = None) -> int | None:
    args = ["info", str(pdf)]
    if password:
        args.extend(["--password", password])
    r = run_exe(exe, args)
    if r.returncode != 0:
        return None
    try:
        return int(json.loads(decode(r.stdout))["pages"])
    except Exception:
        return None


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python tests/exe_cli_drive.py path/to/WaraqPDF.exe", file=sys.stderr)
        return 2
    exe = Path(sys.argv[1]).resolve()
    if not exe.is_file():
        print(f"exe not found: {exe}", file=sys.stderr)
        return 2

    out = Path(tempfile.mkdtemp(prefix="waraq-exe-cli-"))
    print(f"exe: {exe}", flush=True)
    print(f"out: {out}", flush=True)

    # info
    r = run_exe(exe, ["info", str(FIX / "english_50p.pdf")])
    stdout = decode(r.stdout)
    check("exe info english_50p", r.returncode == 0 and '"pages": 50' in stdout, stdout[:200])

    # merge (50 + 50)
    merged = out / "merged.pdf"
    r = run_exe(exe, ["merge", str(FIX / "english_50p.pdf"), str(FIX / "rotated90.pdf"), "-o", str(merged)])
    check("exe merge", r.returncode == 0 and merged.is_file() and info_pages(exe, merged) == 100, decode(r.stderr)[:200])

    # split every 25 -> 4 files
    split_dir = out / "split"
    r = run_exe(exe, ["split", str(merged), "-o", str(split_dir), "--mode", "every", "--every", "25"])
    n_split = len(list(split_dir.glob("*.pdf"))) if split_dir.exists() else 0
    check("exe split every 25", r.returncode == 0 and n_split == 4, f"files={n_split}")

    # rotate all pages
    rotated = out / "rotated.pdf"
    r = run_exe(exe, ["rotate", str(FIX / "english_50p.pdf"), "-o", str(rotated), "--angle", "90"])
    check("exe rotate", r.returncode == 0 and info_pages(exe, rotated) == 50, decode(r.stderr)[:200])

    # delete page 1 -> 49 pages
    deleted = out / "deleted.pdf"
    r = run_exe(exe, ["delete", str(FIX / "english_50p.pdf"), "-o", str(deleted), "--pages", "1"])
    check("exe delete page 1", r.returncode == 0 and info_pages(exe, deleted) == 49, decode(r.stderr)[:200])

    # reorder reverse
    reordered = out / "reordered.pdf"
    r = run_exe(exe, ["reorder", str(FIX / "english_50p.pdf"), "-o", str(reordered), "--order", "50-1"])
    check("exe reorder 50-1", r.returncode == 0 and info_pages(exe, reordered) == 50, decode(r.stderr)[:200])

    # images -> PDF (4 images in the fixture dir)
    images = sorted((FIX / "images").iterdir())
    img_pdf = out / "from_images.pdf"
    r = run_exe(exe, ["img2pdf", *[str(p) for p in images], "-o", str(img_pdf)])
    check("exe img2pdf", r.returncode == 0 and info_pages(exe, img_pdf) == 4, decode(r.stderr)[:200])

    # PDF -> images
    img_dir = out / "pdf2img"
    r = run_exe(exe, ["pdf2img", str(FIX / "arabic_reportlab.pdf"), "-o", str(img_dir), "--dpi", "72"])
    n_img = len(list(img_dir.glob("*.png"))) if img_dir.exists() else 0
    check("exe pdf2img", r.returncode == 0 and n_img >= 1, f"pngs={n_img}")

    # compress
    compressed = out / "compressed.pdf"
    r = run_exe(exe, ["compress", str(FIX / "photos_large.pdf"), "-o", str(compressed), "--preset", "strong"], timeout=180)
    check("exe compress", r.returncode == 0 and compressed.is_file() and compressed.stat().st_size > 0, decode(r.stderr)[:200])

    # totext (no OCR; ReportLab fixture always exists)
    text_out = out / "arabic.txt"
    r = run_exe(exe, ["totext", str(FIX / "arabic_reportlab.pdf"), "--ocr", "no", "-o", str(text_out)])
    src = source_lines()
    body = text_out.read_text(encoding="utf-8-sig") if text_out.is_file() else ""
    check("exe totext arabic_reportlab", r.returncode == 0 and src[0] in body, f"rc={r.returncode}")

    # todocx
    docx_out = out / "arabic.docx"
    r = run_exe(exe, ["todocx", str(FIX / "arabic_reportlab.pdf"), "--ocr", "no", "--layout", "lines", "-o", str(docx_out)])
    docx_ok = False
    detail = f"rc={r.returncode} exists={docx_out.is_file()}"
    if r.returncode == 0 and docx_out.is_file():
        try:
            from docx import Document
            paras = [p.text for p in Document(str(docx_out)).paragraphs if p.text.strip()]
            docx_ok = src[0] in "\n".join(paras)
            detail = f"paras={len(paras)}"
        except Exception as e:
            detail = str(e)
    check("exe todocx arabic_reportlab", docx_ok, detail)

    # todocx keeping the layout (pdf2docx bundled in the exe)
    keep_out = out / "keep.docx"
    r = run_exe(exe, ["todocx", str(FIX / "convert_ar_report.pdf"), "-o", str(keep_out)], timeout=180)
    keep_ok = False
    detail = f"rc={r.returncode} {decode(r.stderr)[-200:]}"
    if r.returncode == 0 and keep_out.is_file():
        try:
            from docx import Document
            d = Document(str(keep_out))
            cells = {c.text.strip() for t in d.tables for row in t.rows for c in row.cells}
            keep_ok = (len(d.tables) == 1 and {"حقائب Laptop", "٥٠١٠"} <= cells
                       and "graphicData" in d.element.xml and "<w:bidi/>" in d.element.xml)
            detail = f"tables={len(d.tables)} cells={len(cells)}"
        except Exception as e:
            detail = str(e)
    check("exe todocx keep layout (table, picture, RTL)", keep_ok, detail)
    cols_out = out / "cols.docx"
    r = run_exe(exe, ["todocx", str(FIX / "convert_ar_columns.pdf"), "-o", str(cols_out)], timeout=180)
    cols_ok = False
    if r.returncode == 0 and cols_out.is_file():
        from docx import Document
        txt = "\n".join(p.text for p in Document(str(cols_out)).paragraphs)
        pos = [txt.find(f"القسم {k}: موضوع مهم") for k in range(1, 5)]
        cols_ok = all(p >= 0 for p in pos) and pos == sorted(pos)
    check("exe todocx two Arabic columns in reading order", cols_ok, f"rc={r.returncode}")
    rag_out = out / "ragged.docx"
    r = run_exe(exe, ["todocx", str(FIX / "convert_ar_columns_ragged.pdf"), "-o", str(rag_out)], timeout=180)
    rag_ok = False
    detail = f"rc={r.returncode} {decode(r.stderr)[-200:]}"
    if r.returncode == 0 and rag_out.is_file():
        from docx import Document
        d = Document(str(rag_out))
        txt = "\n".join(p.text for p in d.paragraphs)
        pos = [txt.find(f"القسم {k}: موضوع مهم") for k in range(1, 5)]
        rag_ok = len(d.tables) == 0 and all(p >= 0 for p in pos) and pos == sorted(pos)
        detail = f"tables={len(d.tables)} sections={len(d.sections)} pos={pos}"
    check("exe todocx ragged Arabic columns stay columns (no stray table)", rag_ok, detail)

    # sign (image + Arabic text)
    signed = out / "signed.pdf"
    r = run_exe(exe, [
        "sign", str(FIX / "arabic_reportlab.pdf"), "-o", str(signed),
        "--image", str(FIX / "signature.jpg"), "--text", "معتمد",
        "--position", "bottom-right",
    ])
    check("exe sign", r.returncode == 0 and signed.is_file() and info_pages(exe, signed) is not None, decode(r.stderr)[:200])

    # protect + unlock
    protected = out / "protected.pdf"
    r = run_exe(exe, ["protect", str(FIX / "english_50p.pdf"), "-o", str(protected), "--user-password", "s3cret"])
    prot_ok = r.returncode == 0 and protected.is_file()
    if prot_ok:
        info = run_exe(exe, ["info", str(protected)])
        prot_ok = info.returncode != 0 or '"encrypted": true' in decode(info.stdout)
        # info without password on encrypted file may error; also try with password
        info_pw = run_exe(exe, ["info", str(protected), "--password", "s3cret"])
        prot_ok = info_pw.returncode == 0 and '"encrypted": true' in decode(info_pw.stdout) and '"pages": 50' in decode(info_pw.stdout)
    check("exe protect", prot_ok, decode(r.stderr)[:200])

    unlocked = out / "unlocked.pdf"
    r_bad = run_exe(exe, ["unlock", str(protected), "-o", str(out / "bad.pdf"), "--password", "nope"])
    check("exe unlock wrong password", r_bad.returncode == 2 and "wrong_password" in decode(r_bad.stderr))
    r = run_exe(exe, ["unlock", str(protected), "-o", str(unlocked), "--password", "s3cret"])
    check("exe unlock", r.returncode == 0 and info_pages(exe, unlocked) == 50, decode(r.stderr)[:200])

    # invalid PDF is a clean error
    r = run_exe(exe, ["info", str(FIX / "not_a_pdf.pdf")])
    err = decode(r.stderr)
    check("exe info bad pdf", r.returncode == 2 and "bad_pdf" in err and "Traceback" not in err, err[:200])

    # OCR: required attempt, skip if no engine (this job may not have Arabic OCR yet)
    ocr_out = out / "ocr.txt"
    r = run_exe(exe, [
        "ocr", str(FIX / "arabic_scanned.pdf"), "--engine", "auto", "--lang", "ara",
        "-o", str(ocr_out),
    ], timeout=180)
    err = decode(r.stderr)
    if r.returncode != 0 and ("ocr_missing" in err or "No OCR engine" in err):
        print("SKIP exe ocr (no OCR engine)", flush=True)
    else:
        text = ocr_out.read_text(encoding="utf-8-sig") if ocr_out.is_file() else decode(r.stdout)
        check("exe ocr arabic_scanned", r.returncode == 0 and "برنامج" in text, err[:200] or text[:120])

    failed = [x for x in results if not x[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} frozen-exe CLI checks passed; work dir {out}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
