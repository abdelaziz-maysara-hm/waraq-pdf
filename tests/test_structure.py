"""Links, form-field creation, and bookmarks (0.5.0)."""
from pathlib import Path

from waraq.core.document import Document
from waraq.core.forms import list_fields
from waraq.core.structure import (
    FieldEdit, LinkEdit, apply_structure, list_links,
)
import pikepdf


def test_add_uri_and_goto_links(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    # A mid-page box in PDF y-up (A4 height 842).
    uri = LinkEdit(action="add", page=0, rect=(72, 500, 250, 530), kind="uri",
                   uri="https://netsecatlas.com")
    goto = LinkEdit(action="add", page=0, rect=(72, 450, 250, 480), kind="goto",
                    dest_page=1)
    out = tmp_path / "links.pdf"
    out.write_bytes(apply_structure(src.read_bytes(), links=[uri, goto]))
    links = list_links(out.read_bytes(), 0)
    kinds = {lk["kind"] for lk in links}
    assert "uri" in kinds and "goto" in kinds
    assert any(lk["uri"] == "https://netsecatlas.com" for lk in links)
    assert any(lk["kind"] == "goto" and lk["dest_page"] == 1 for lk in links)


def test_update_and_delete_link(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    added = apply_structure(src.read_bytes(), links=[
        LinkEdit(action="add", page=0, rect=(72, 500, 250, 530), kind="uri",
                 uri="https://example.com"),
    ])
    mid = tmp_path / "mid.pdf"
    mid.write_bytes(added)
    updated = apply_structure(mid.read_bytes(), links=[
        LinkEdit(action="update", page=0, rect=(72, 500, 250, 530), kind="uri",
                 uri="https://netsecatlas.com", orig_rect=(72, 500, 250, 530)),
    ])
    links = list_links(updated, 0)
    assert any(lk["uri"] == "https://netsecatlas.com" for lk in links)
    assert all(lk["uri"] != "https://example.com" for lk in links)
    cleared = apply_structure(updated, links=[
        LinkEdit(action="delete", page=0, rect=(72, 500, 250, 530), kind="uri",
                 orig_rect=(72, 500, 250, 530)),
    ])
    assert list_links(cleared, 0) == []


def test_create_form_fields(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    edits = [
        FieldEdit(action="add", page=0, rect=(72, 600, 300, 630), kind="text",
                  name="full_name", value="عبد العزيز"),
        FieldEdit(action="add", page=0, rect=(72, 560, 92, 580), kind="checkbox",
                  name="agree", value=True),
        FieldEdit(action="add", page=0, rect=(72, 510, 260, 540), kind="choice",
                  name="city", options=["Cairo", "Alexandria", "Giza"], value="Cairo"),
        FieldEdit(action="add", page=0, rect=(72, 440, 260, 500), kind="signature",
                  name="sig1"),
        FieldEdit(action="add", page=0, rect=(72, 390, 220, 420), kind="radio",
                  name="gender", options=["M", "F"], value="M"),
    ]
    out = tmp_path / "fields.pdf"
    out.write_bytes(apply_structure(src.read_bytes(), fields=edits))
    with pikepdf.open(out) as pdf:
        fields = {f.name: f for f in list_fields(pdf)}
    assert fields["full_name"].kind == "text"
    assert "عبد العزيز" in str(fields["full_name"].value)
    assert fields["agree"].kind == "checkbox"
    assert fields["city"].kind == "choice"
    assert "Cairo" in fields["city"].options and "Alexandria" in fields["city"].options
    assert fields["sig1"].kind == "signature"
    assert fields["gender"].kind == "radio"
    assert set(fields["gender"].options) >= {"M", "F"} or "M" in fields["gender"].options


def test_delete_created_field(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    data = apply_structure(src.read_bytes(), fields=[
        FieldEdit(action="add", page=0, rect=(72, 600, 300, 630), kind="text", name="gone"),
    ])
    data = apply_structure(data, fields=[
        FieldEdit(action="delete", page=0, rect=(72, 600, 300, 630), kind="text",
                  name="gone", orig_name="gone", orig_rect=(72, 600, 300, 630)),
    ])
    dest = tmp_path / "gone.pdf"
    dest.write_bytes(data)
    with pikepdf.open(dest) as pdf:
        names = [f.name for f in list_fields(pdf)]
    assert "gone" not in names


def test_bookmarks_arabic_create_and_reorder(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    toc = [(1, "مقدمة", 0), (2, "التفاصيل", 0), (1, "خاتمة", 1)]
    out = tmp_path / "toc.pdf"
    out.write_bytes(apply_structure(src.read_bytes(), bookmarks=toc))
    items = Document(out).outline()
    titles = [t for _, t, _ in items]
    assert "مقدمة" in titles and "خاتمة" in titles and "التفاصيل" in titles
    # levels: pypdfium uses 0-based
    by = {t: (lv, p) for lv, t, p in items}
    assert by["مقدمة"][0] < by["التفاصيل"][0] or by["التفاصيل"][0] == by["مقدمة"][0] + 1
    assert by["خاتمة"][1] == 1


def test_document_save_applies_marks_links_fields_bookmarks(fx, tmp_path):
    src = fx / "arabic_reportlab.pdf"
    doc = Document(src)
    from waraq.core.marks import HeaderFooterSpec, WatermarkSpec
    from waraq.core.structure import FieldEdit, LinkEdit
    doc.set_watermark(WatermarkSpec(kind="text", text="سري", opacity=0.5, rotation=30, family="naskh"))
    doc.set_header_footer(HeaderFooterSpec(header="H {page}/{pages}", footer="{bates}",
                                           bates_prefix="B-", bates_start=10, bates_digits=3,
                                           family="naskh"))
    doc.add_link_edit(LinkEdit(action="add", page=0, rect=(80, 400, 220, 430),
                               kind="uri", uri="https://netsecatlas.com"))
    doc.add_field_edit(FieldEdit(action="add", page=0, rect=(80, 500, 240, 530),
                                 kind="text", name="dept", value="القسم"))
    doc.set_bookmarks([(1, "البداية", 0), (1, "النهاية", 1)])
    dest = tmp_path / "saved.pdf"
    doc.save(dest)
    again = Document(dest)
    text = again.page_text(0)
    assert "سري" in text
    assert "B-010" in text
    titles = [t for _, t, _ in again.outline()]
    assert "البداية" in titles and "النهاية" in titles
    links = again.list_page_links(0)
    assert any(lk.get("uri") == "https://netsecatlas.com" for lk in links)
    import pikepdf
    from waraq.core.forms import list_fields
    with pikepdf.open(dest) as pdf:
        names = {f.name: f for f in list_fields(pdf)}
    assert "dept" in names
    assert "القسم" in str(names["dept"].value)
