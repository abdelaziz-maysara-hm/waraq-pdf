"""Watermarks and header/footer/Bates (0.5.0)."""
from pathlib import Path

from waraq.core.document import Document
from waraq.core.marks import (
    HeaderFooterSpec, WatermarkSpec, apply_marks, bates_number, format_mark,
)


def test_format_mark_and_bates():
    assert format_mark("{page}/{pages} {bates}", 2, 10, "DOC-0003") == "2/10 DOC-0003"
    spec = HeaderFooterSpec(bates_prefix="DOC-", bates_start=7, bates_digits=4)
    assert bates_number(0, spec) == "DOC-0007"
    assert bates_number(2, spec) == "DOC-0009"


def test_arabic_text_watermark_and_header(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    wm = WatermarkSpec(kind="text", text="مسودة — Draft", opacity=0.4, rotation=45,
                       size=36, family="naskh", overlay=True)
    hf = HeaderFooterSpec(header="تقرير الشركة  {page}/{pages}", footer="{bates}",
                          header_pos="center", footer_pos="center",
                          bates_prefix="DOC-", bates_start=1, bates_digits=4,
                          family="naskh", size=10, pages="all")
    out = tmp_path / "marked.pdf"
    out.write_bytes(apply_marks(src.read_bytes(), watermark=wm, header_footer=hf))
    text = Document(out).page_text(0)
    assert "مسودة" in text
    assert "Draft" in text
    assert "تقرير الشركة" in text
    assert "DOC-0001" in text
    # page 2 also stamped, Bates increments
    t2 = Document(out).page_text(1)
    assert "DOC-0002" in t2
    assert "2/2" in t2 or "2 / 2" in t2 or "2/2" in t2.replace(" ", "")


def test_header_range_and_image_watermark(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    wm = WatermarkSpec(kind="image", image_path=str(fx / "signature.jpg"),
                       opacity=0.5, rotation=20, overlay=False, pages="1")
    hf = HeaderFooterSpec(footer="only-first {page}", pages="1")
    out = tmp_path / "imgwm.pdf"
    out.write_bytes(apply_marks(src.read_bytes(), watermark=wm, header_footer=hf))
    t0 = Document(out).page_text(0)
    t1 = Document(out).page_text(1)
    assert "only-first" in t0
    assert "only-first" not in t1
    # The image is behind the content; it should still be listed as a content image.
    imgs = Document(out).list_content_images(0)
    assert any(im.get("width", 0) > 2 for im in imgs)
