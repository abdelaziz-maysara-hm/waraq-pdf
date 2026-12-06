# Changelog

All notable changes to Waraq PDF. Dates are Africa/Cairo.

## 0.7.1 — 2026-12-06

Release: tag `v0.7.1` (`bcab770`), Windows run 47648069422 green. `WaraqPDF.exe` SHA-256 `a7acb45e65b4ecbfd323aebe57050920584c4a08384bbd69135a27ada24ff7b5` (190,831,395 bytes). Published at https://netsecatlas.com/downloads/WaraqPDF.exe. Unsigned.

### Fixed
- PDF → Word / Text page: the *Layout* picker added in 0.7.0 shared a row with
  *Extract and preview*, so on Windows the button text was cut off ("ract and
  previ"). Layout now has its own row. The toolbox GUI drive fails when a
  button's text is wider than the button.

## 0.7.0 — 2026-12-05

### Added
- PDF → Word **Keep page layout** (new default in the GUI and `waraq todocx`):
  Word tables, pictures, columns, fonts and colours via pdf2docx (MIT), with
  Arabic fixes: logical text order, right-to-left paragraphs, indents and
  alignment measured from the right, right column first on two-column Arabic
  pages. Scanned pages are reported and stay pictures. `--layout paragraphs`
  and `--layout lines` keep the old text-only output.
- `docs/conversion.md` (how the layout mode works, measured results, limits),
  `docs/ROADMAP.md` (handoff notes), this changelog.
- Tests: `tests/test_layout_docx.py`, fixtures in
  `tests/make_convert_fixtures.py`, and frozen-exe checks for the layout mode
  in `tests/exe_cli_drive.py`.

### Fixed
- Edit-text dialog: opens sized to the text, resizable, scrolls past half the
  screen height, OK/Cancel always visible; it is kept inside the Windows
  work area (above the taskbar, title bar included) and refits once shown.
- Word-exported Arabic PDFs (letters and spaces in two font subsets) no longer
  lose the spaces between words in the Word file.
- LaTeX/Ghostscript PDFs no longer lose word spaces in the Word file.
- Two-column pages no longer fall back to one column (and a stray borderless
  table) at a short line.
- Sideways margin text (arXiv stamp): no longer a third column in Word; in
  *PDF → text* it is read as its own line instead of one letter per line.
- Two-column text in *PDF → text* / text-only Word is read column by column.
- *Force OCR* with the layout mode in the GUI now uses the text-only path,
  like the CLI.

### Build
- The Windows exe bundles pdf2docx with OpenCV (opencv-python-headless,
  Apache-2.0) and numpy, which pdf2docx imports when it loads.

## 0.6.0 — 2026-11-30
- Paragraph reflow when editing text.

## 0.5.0 — 2026-11-30
- Watermarks, headers/footers/Bates, links, form fields, bookmark editing.

## 0.4.0 — 2026-11-30
- True in-place text and image editing, stronger page organizer.

## 0.3.0 — 2026-11-30
- Safer save (never overwrites the opened file silently), frozen-exe editor drive.

## 0.2.1 — 2026-11-30
- Viewer and editor; CI exercises every CLI tool and the GUI on Windows.
