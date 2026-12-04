# PDF → Word conversion (0.7.0)

Waraq has three PDF → Word layouts:

| layout (GUI / CLI) | what you get | engine |
|---|---|---|
| **Keep page layout** / `--layout keep` (default) | Word tables, pictures in place, columns, fonts, sizes, colours, bold/italic | pdf2docx (MIT) + Waraq's Arabic fixes (`waraq/core/layout_docx.py`) |
| **Text only: paragraphs** / `--layout paragraphs` | right-to-left paragraphs of text, OCR for scanned pages | Waraq's own extractor (`waraq/core/extract.py`) |
| **Text only: keep lines** / `--layout lines` | one paragraph per PDF line | same |

`--ocr force` (or *Force OCR* in the GUI) always uses a text-only layout,
because OCR output has no page layout to keep.

## How the layout mode works

1. pdf2docx reads each page with PyMuPDF (`rawdict`) and builds sections,
   columns, paragraphs, tables and pictures.
2. Before it builds the layout, Waraq changes the text it reads
   (`_patched()` → `pre`):
   - `merge_space_spans`: newer PyMuPDF returns the synthesized word spaces
     of LaTeX/Ghostscript PDFs as separate spans, and pdf2docx throws away
     whitespace-only spans. They are glued to the span before them.
   - `drop_margin_stamps`: narrow, tall, rotated text in the outer 12% of
     the page (an arXiv stamp) is removed, because pdf2docx made it a third
     column.
   - `fix_raw_blocks`: every block with Arabic is rebuilt line by line in
     logical order with Waraq's extractor (pdfminer glyphs when available).
     Fonts that differ only by a subset tag or Word's `+1` suffix
     (`ArialUnicodeMS` / `ArialUnicodeMS+1`) count as the same style, so a
     line is not cut into one run per word.
3. `RawPage.parse_section` is replaced by `_parse_section`, a copy with one
   change: a row with a short line in one column (the last line of a
   paragraph, a right-aligned Arabic heading) stays two-column when its parts
   sit on either side of the gutter found above it. Before, pdf2docx ended
   the columns there and often turned the rest into a borderless table.
4. `TextBlock.parse_horizontal_spacing` is wrapped: for right-to-left
   paragraphs `_rtl_alignment` measures alignment, first-line indent and
   hanging indent from the right edge, and a ragged left edge is not an
   indent.
5. When pdf2docx writes a right-to-left paragraph, `_set_rtl_paragraph`
   adds `w:bidi`/`w:rtl`, complex-script size/bold/italic, and mirrors the
   indents and alignment. Two-column Arabic sections get a right-to-left
   section, so the right column is read first.

All patches are applied only inside `pdf_to_docx_layout` (under a lock) and
removed afterwards.

## Measured results

Files used (none are committed; the synthetic ones are built by
`tests/make_convert_fixtures.py`):

| file | made with | v0.6.0 (text only) | 0.7.0 keep layout |
|---|---|---|---|
| `convert_ar_report.pdf` (Arabic title, paragraph, ruled 4×5 table, photo) | ReportLab | no table, no picture; every table cell a separate paragraph | 1 Word table with all 20 cells (Arabic-Indic numbers in the right order), the photo, right-to-left paragraphs |
| Arabic two-column newsletter | LibreOffice Writer | columns interleaved line by line | 2 sections, 0 tables, sections 1–6 in reading order (before the column fix: 4 sections and a stray 1×2 table) |
| `convert_ar_columns_ragged.pdf` (one-word last line beside a short heading) | ReportLab | — | 2 sections, 0 tables (pdf2docx alone: 4 sections) |
| Arabic UDHR, 6 pages ([Aalto UDHR corpus](https://research.ics.aalto.fi/cog/data/udhr/)) | MS Word → Acrobat Distiller 5 | 98.4% of Arabic words in the reference vocabulary | 98.4%, same word count (1317). Before the subset-font fix the first version of this mode joined every word of a line ("الإعلانالعالميلحقوقالإنسان") |
| arXiv 1512.03385 (two columns, figures, tables) | pdfTeX | text only | no run-together words (before the space fix: "bythenumberofstackedlayers(depth).Recentevidence"); 810 space spans restored on 3 pages; 3 pages in 3.4 s instead of 19.4 s once the side stamp stopped making a third column |

The word-vocabulary method is the one in `tests/benchmark_realworld.py`.
Waraq was **not** compared against iLovePDF output directly; the comparison
above is with Waraq 0.6.0 and with pdf2docx on its own.

## Known limits

- Charts drawn with vector lines (axes, grid lines) can come out as Word
  tables instead of pictures (seen on the arXiv paper's first page).
- Sideways text in the page margin is left out of the Word file (it is kept
  by *PDF → text*, at the end of the page).
- Fonts that LibreOffice/Word do not have (Arial Unicode MS on Linux) are
  substituted, so line breaks can move.
- PDFs whose font has no valid Unicode mapping give wrong text in every tool.
  One seen while testing: a Chrome-printed Arabic PDF with Noto Sans Arabic
  whose letters map to dotless forms (ٮ ں ڡ). Use OCR with a text-only layout.
  Waraq does not detect such text layers by itself yet.
- Scanned pages stay pictures in the layout mode.
