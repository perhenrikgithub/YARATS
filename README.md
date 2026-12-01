# YARATS — Yet Another RAT System

Printable, scannable iRAT sheets; a website where TAs upload the stack scanned on
a printer and review what the reader wasn't sure of; the tRAT, scratched by each team
on a phone; and grading (later: Canvas).

```
yarats/
  latex/yarats-irat.sty       sheet design (LaTeX); scan block geometry lives here
  latex/yarats-trat.sty       the tRAT's team sheet (LaTeX): questions, the team's QR code
  yarats/ratfile.py           load + validate RAT files and rosters
  yarats/ratmd.py             RATs as Markdown: the syntax, read and written (help: /help/markdown)
  yarats/key.py               the answer key: what was printed on each sheet
  yarats/latex_text.py        question text -> LaTeX, keeping $...$ math
  yarats/sheet_ids.py         random sheet ids with a check character
  yarats/layout.py            scan block geometry, read from the .sty (and older layouts)
  yarats/build_sheets.py      build sheets PDF + answer key
  yarats/scan/                reader for a scanned sheet (fit, measure, rules, read, pdf: a
                              scanned stack, images for the TA, calibrate: report on tests/scans)
  yarats/grading.py           printed letters -> canonical options -> points
  yarats/trat.py              the tRAT: a team's card (options shuffled per team), its
                              score (first scratch), the team sheets' LaTeX
  yarats/canvas.py            Canvas CSV files: gradebook and group exports in, grade upload out
  yarats/web/                 website (FastAPI). Routes: auth (accounts, roles per course),
                              pages (home, course, sheet list, review, help), admin (staff,
                              roster, building sheets, creating and ending courses), editor
                              (writing, copying and scoring RATs), mdfiles (Markdown import
                              and export), scores, api, tratpages (the tRAT for the staff),
                              scratch (/t: the scratchcard on a team's phone, no account);
                              views (what they share). Services
                              (routes import these, never each other): ratdoc (a RAT's
                              document: the editor's shape, problems, copies, scoring),
                              results (scores across RATs), trat (team cards, scratches,
                              each student's tRAT score), courses (icons, ending after a
                              day, the home page's cards), builds (pdflatex in the
                              background), rats (the RATs and their keys), uploads (PDFs read
                              in the background), sheets, status, db (SQLAlchemy models) +
                              migrations (Alembic), store (reads, writes, the audit log),
                              media; static/desk.js is the review screen, static/editor.js
                              the RAT editor, static/scratch.js the scratchcard; static/fa (Font Awesome Free, solid) and
                              static/katex (KaTeX with mhchem) are served from the site
  examples/test_example.json  example RAT file (TTM4100 RAT 3, transport layer)
  examples/test_example.md    the same RAT in the Markdown syntax
  demo/                       the demo: DEMO_README.md (accounts, how to run and reset it, a
                              story to show the site with), make_demo.py (builds the demo
                              site: three courses, six accounts), rats/ (its quizzes)
  examples/test_roster.json   four fictional students (teams are numbers)
  tests/                      pytest suite, incl. simulated scanned PDFs (scan_sim.py);
                              tests/demo.py builds a fictional class and its scanned stack;
                              tests/fake_scan.py fills in and scans a sheets PDF from the site
  tests/scans/                the printer-scan testbed the reader is calibrated on: sheets filled
                              in by hand (INSTRUCTIONS.md), their scan, what the reader must make
                              of them (expected.json) and its pinned readings (golden.json)
  tests/js/                   the front end in jsdom (needs Node: cd tests/js && npm install)
  docs/                       formats, sheet layout, scanning, plans
```

## Quick start

Needs Python 3.10+ and a TeX installation with `pdflatex` (TeX Live or MacTeX).
PDFs are read and rendered with pypdfium2 (no poppler needed).

```
pip install -e ".[dev]"      # or just "." to build sheets, ".[web]" for the website
yarats-web adduser you@example.com --name "Your Name" --site-admin    # the first account
yarats-web                   # the site on http://localhost:8000/ (data in data/)
python -m pytest             # (the front-end tests need once: cd tests/js && npm install)
ruff check yarats tests      # lint (no auto-formatting: aligned comments are kept)
```

To see everything at once, make the demo (three courses, six accounts, RATs at every
stage) and follow its story: [demo/DEMO_README.md](demo/DEMO_README.md).

```
python -m demo.make_demo                                  # into out/demo, a few minutes
yarats-web --data out/demo --host 0.0.0.0 --port 8001
```

In the site: create a course on the home page, upload its roster from Canvas
(*Students*), write a RAT (*New RAT*, or *Import .md / .zip*), build and print its
sheets, then upload the scanned stack on the course page. The site's *Help* tab
explains the rest; [docs/scanning.md](docs/scanning.md) is the full description.

Without the site, from the command line:

```
yarats-build examples/test_example.json examples/test_roster.json -o out
yarats-scan-pdf scans.pdf --key out/ttm4100-2027v-rat03_key.json   # read a scanned stack
yarats-web --rat examples/test_example.json --key out/ttm4100-2027v-rat03_key.json
```

The last line adds a RAT file and the key of its printed sheets to the site (for
development and the demo, see scanning.md). `yarats-build` is the same as
`python -m yarats.build_sheets`; `yarats-web` the same as `python -m yarats.web`.

Output of `yarats-build` in `out/`: `<rat id>_irat.pdf` (one A4 sheet per student, print duplex),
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
- [docs/scanning.md](docs/scanning.md): the website: accounts, roles and courses, writing
  and importing RATs, uploading scanned PDFs, review, closing a RAT, a demo class, the database
- [docs/architecture-plan.md](docs/architecture-plan.md): the website (FastAPI, SQLite, Canvas
  by CSV) around the library, running it on campus, phased plan
- [docs/pdf-scanning-plan.md](docs/pdf-scanning-plan.md): scanned PDFs from the campus
  printers, the RAT editor, the front end, phases
- [docs/rat-editor-plan.md](docs/rat-editor-plan.md): making RATs in the site (editor,
  preview, Markdown import and export)
- [docs/trat-plan.md](docs/trat-plan.md): the tRAT (team sheets with a QR code per team,
  scratching on a phone) and what had to be in place before it

The plans keep the decisions and their reasons; each starts with a status saying
what was built and where the build went another way.
