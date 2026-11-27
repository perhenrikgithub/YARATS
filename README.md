# YARATS — Yet Another RAT System

Printable, scannable iRAT sheets; a website where TAs upload the stack scanned on
a printer and review what the reader wasn't sure of; and grading (later: tRAT,
Canvas).

```
yarats/
  latex/yarats-irat.sty       sheet design (LaTeX); scan block geometry lives here
  yarats/ratfile.py           load + validate RAT files and rosters
  yarats/key.py               the answer key: what was printed on each sheet
  yarats/latex_text.py        question text -> LaTeX, keeping $...$ math
  yarats/sheet_ids.py         random sheet ids with a check character
  yarats/layout.py            scan block geometry, read from the .sty (and older layouts)
  yarats/build_sheets.py      build sheets PDF + answer key
  yarats/scan/                reader for a scanned sheet (fit, measure, rules, read, pdf: a
                              scanned stack, images for the TA, calibrate: report on tests/images)
  yarats/grading.py           printed letters -> canonical options -> points
  yarats/canvas.py            Canvas CSV files: gradebook and group exports in, grade upload out
  yarats/web/                 website (FastAPI): app, auth (accounts, roles per course), pages,
                              admin (staff, RATs, courses), courses (icons, deleting after a
                              day, the home page's cards), api, rats (the RATs and
                              their keys), uploads (PDFs read in the background), sheets, status,
                              db (SQLAlchemy models) + migrations (Alembic), store, media;
                              static/desk.js is the review screen; static/fa is Font
                              Awesome Free (solid), served from the site
  examples/test_example.json  example RAT file (TTM4100 RAT 3, transport layer)
  examples/test_roster.json   four fictional students (teams are numbers)
  tests/                      pytest suite, incl. simulated scanned PDFs (scan_sim.py);
                              tests/demo.py builds a fictional class and its scanned stack
  tests/images/               photos of real pen-filled sheets (the reader's calibration until
                              printer scans replace them) + expected.json + golden.json
  tests/js/                   the front end in jsdom (needs Node: cd tests/js && npm install)
  docs/                       formats, sheet layout, scanning, plans
```

## Quick start

Needs Python 3.10+ and a TeX installation with `pdflatex` (TeX Live or MacTeX).
PDFs are read and rendered with pypdfium2 (no poppler needed).

```
pip install -e ".[dev]"      # or just "." to build sheets, ".[web]" for the website
yarats-build examples/test_example.json examples/test_roster.json -o out
yarats-web adduser you@example.com --name "Your Name" --site-admin    # the first account
yarats-web --rat examples/test_example.json --key out/ttm4100-2027v-rat03_key.json
yarats-scan-pdf scans.pdf --key out/ttm4100-2027v-rat03_key.json   # read a scanned stack
python -m pytest
ruff check yarats tests      # lint (no auto-formatting: aligned comments are kept)
```

`yarats-build` is the same as `python -m yarats.build_sheets`; `yarats-web` the
same as `python -m yarats.web`.

Output in `out/`: `<rat id>_irat.pdf` (one A4 sheet per student, print duplex),
the `.tex` source, and `<rat id>_key.json` with each sheet's id, student, seed,
question order (π) and option order (σ). The key is what decodes a scan.
Unfilled questions give a warning and print empty; `--strict` refuses them.

## Documentation

- [docs/rat-file-format.md](docs/rat-file-format.md): RAT files, writing questions
  (math), rosters, the answer key
- [docs/sheet-layout.md](docs/sheet-layout.md): the sheet, reading rules, layout
  versions, thresholds and calibration
- [docs/canvas.md](docs/canvas.md): roster and teams from Canvas exports, scores back by
  Grades > Import (no API)
- [docs/scanning.md](docs/scanning.md): the website: accounts and courses, uploading
  scanned PDFs, review, sections, closing a RAT, a demo class, the database
- [docs/architecture-plan.md](docs/architecture-plan.md): the website (FastAPI, SQLite, Canvas
  by CSV) around the library, running it on campus, phased plan
- [docs/pdf-scanning-plan.md](docs/pdf-scanning-plan.md): scanned PDFs from the campus
  printers, the RAT editor, the front end, phases
- [docs/rat-editor-plan.md](docs/rat-editor-plan.md): making RATs in the site (editor,
  preview, Markdown import and export)
- [docs/code-cleanup-plan.md](docs/code-cleanup-plan.md): the cleanup of 2026-11-16
