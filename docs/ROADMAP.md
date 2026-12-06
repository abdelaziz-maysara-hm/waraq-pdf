# Waraq PDF — roadmap and handoff notes

Written so another developer can pick the project up without other context.
Last updated: 2026-12-05 (version 0.7.1).

## Where things stand

- Current version: **0.7.1** (`waraq/__init__.py`). Every release is a git tag
  `vX.Y.Z` with a GitHub Release holding `WaraqPDF.exe` and `SHA256SUMS.txt`.
- Public download: `https://netsecatlas.com/downloads/WaraqPDF.exe` (the
  site's Pages build copies the exe from the GitHub Release; see "Release").
- Release facts: tag `v0.7.1` = `bcab770`; `WaraqPDF.exe` SHA-256 `a7acb45e65b4ecbfd323aebe57050920584c4a08384bbd69135a27ada24ff7b5`; site PR Tech-Insights #81.
- The exe is **not code-signed**. The owner signs it himself later, after
  colleagues have tested it. Do not add signing to CI.
- Owner feedback being worked on (Dec 2026): PDF → Word should be closer to
  iLovePDF (done in 0.7.0: layout mode), and the edit-text box was too small
  (done in 0.7.0). Waiting for colleagues' test feedback.

## Architecture

```
waraq_app.py            PyInstaller entry point → waraq.__main__
waraq/__main__.py       GUI by default; CLI when arguments are given; --gui-drive = editor self-test
waraq/cli.py            argparse CLI (merge, split, todocx, totext, ocr, sign, protect, …)
waraq/core/             no GUI imports; everything here is unit-tested
  extract.py            Arabic-safe text extraction (pdfminer glyphs → logical order, columns)
  layout_docx.py        PDF → Word keeping the layout (pdf2docx + Arabic fixes; see docs/conversion.md)
  arabic.py             shaping, presentation forms, visual → logical bidi
  ocr.py                Windows OCR (winrt) or Tesseract
  inplace.py, reflow.py in-place text edit and paragraph reflow (PyMuPDF)
  annots.py, marks.py, forms.py, structure.py, pages.py, sign.py, security.py, compress.py, images.py, render.py
waraq/gui/              customtkinter UI
  app.py, home.py       main window, tabs, home screen
  panels.py             toolbox panels (merge … convert … security)
  viewer.py             viewer/editor; TextDialog for text edits lives in dialogs.py
  editor_selftest.py    scripted GUI checks run by --gui-drive (also on the frozen exe in CI)
  i18n.py               all Arabic/English strings
tests/                  pytest suite + fixture builders + GUI/exe drive scripts
```

Key third-party pieces: pypdf, pikepdf, PyMuPDF (AGPL, bundled), pdfminer.six,
pdf2docx (MIT) with OpenCV/numpy, python-docx, pypdfium2, customtkinter.
Licences: `LICENSE-NOTE.md`.

## Build and test

```bash
python -m venv .venv && .venv/Scripts/activate      # Linux: .venv/bin/activate
pip install -r requirements-dev.txt
python tests/make_fixtures.py                        # builds tests/_fixtures (not committed)
python -m pytest -q tests                            # GUI tests need xvfb-run on Linux
python -m waraq                                      # run the GUI from source
```

On Linux, `tests/test_gui.py` drives the GUI under `xvfb-run`. The editor
self-test can be run by hand:
`xvfb-run -a python waraq_app.py --gui-drive OUT --pdf tests/_fixtures/arabic_reportlab.pdf --image tests/_fixtures/signature.jpg`
(Tk on Linux does not render Arabic in widgets; Windows screenshots are the
real check).

## Windows testing (required before every release)

`.github/workflows/build-windows.yml` runs on `windows-latest` for every PR,
push to `main` and `v*` tag. It installs, runs pytest, builds the one-file exe
with PyInstaller, then on the **frozen exe**: every CLI tool
(`tests/exe_cli_drive.py`, including the layout-keeping Word checks), a GUI
start check, opening a PDF, and the editor self-test (`--gui-drive`,
including the edit-text dialog size checks). It also drives the viewer and
every toolbox panel from source in both languages. Screenshots are uploaded
as the `windows-screenshots` artifact. Do not publish a build whose run is
not green.

## Release

1. Bump `waraq/__init__.py`, update `CHANGELOG.md`, `README.md` ("New in"),
   this file. Open a PR; merge when the Windows workflow is green.
2. Tag the merge commit `vX.Y.Z` and push the tag. The tag run repeats all
   Windows tests and creates the GitHub Release with `WaraqPDF.exe` and
   `SHA256SUMS.txt`.
3. Site (repo `abdelaziz-maysara-hm/Tech-Insights`): in
   `.github/workflows/deploy-pages.yml` change the Waraq tag in the
   "Add Waraq PDF download" step, put the new hash in
   `artifacts/techpulse-ar/src/content/WARAQ_SHA256SUMS.txt`, and update the
   version/size/notes in `artifacts/techpulse-ar/src/content/standalone-programs.json`.
   Merge, then check that `https://netsecatlas.com/downloads/WaraqPDF.exe`
   has the new SHA-256. Never commit the exe to either repo.

## Known issues

- Layout mode: vector-drawn charts may become Word tables; sideways margin
  text is dropped from the Word file; scanned pages stay pictures (no OCR in
  layout mode); fonts are substituted when the reader lacks them.
- PDFs with broken font Unicode maps (e.g. Chrome-printed Noto Sans Arabic
  mapping to dotless letters) give wrong text; Waraq does not detect this yet.
- Edit text: reflow stays inside the original paragraph rectangle; subset
  fonts often fall back to bundled Amiri/Noto.
- No cryptographic signatures. The exe is unsigned (SmartScreen warning).
- More in `MANUAL.md#limitations` and `docs/conversion.md`.

## Next steps (proposed, not started)

1. Detect garbage text layers (many dotless/unmapped Arabic letters) and offer
   OCR automatically.
2. OCR inside the layout mode: put recognised text of scanned pages into the
   Word file instead of a picture.
3. Turn vector-drawn charts into pictures instead of tables (cluster drawings
   that contain no ruled-cell grid and render them with PyMuPDF).
4. Keep margin stamps as a small text box instead of dropping them.
5. PDF → Excel for table-heavy files (tables are already found by pdf2docx).
6. After colleagues' feedback: code signing by the owner, then a new release.
