# PDF scanning and the RAT editor: plan

> **2026-12-15:** each sheet's QR also holds its answer key, encrypted, so scanned
> sheets can be scored without the database (`yarats/qrkey.py`, `recovery/recover.py`,
> [sheet-layout.md](sheet-layout.md)).
>
> **Status 2026-11-27.** Phases 1 to 3 are done (the editor in
> [rat-editor-plan.md](rat-editor-plan.md), Markdown import too). Next: phase 4,
> calibrating the reader on real printer scans, done the same day (the testbed in
> `tests/scans/`). Next: phase 5, the server. Built differently from the sketches below: there is
> no single start page but a home page with a card per course and a page per
> course (upload, RATs, *New RAT*), no htmx, and a RAT is one JSON document rather
> than question and option tables. [scanning.md](scanning.md) describes what exists.

Drafted 2026-11-21. The campus printers can feed a whole stack of sheets
through their scanner in a minute or two. That makes **uploading one PDF of
scanned iRATs** the way TAs get sheets into YARATS, at a PC.

The service ends up on a server (see [architecture-plan.md](architecture-plan.md)).
Personal sheets are built from a RAT and a roster, so the server has to hold the
RAT before anything is printed. That is why the site also gets a **RAT editor**.
The tRAT stays out of this plan.

## What we already have that this builds on

- The reader finds the scan block by its four ArUco markers and identifies the
  sheet by its QR code. Page order and rotation don't matter: a sheet fed upside
  down reads the same. That fits a scanner feeder well.
- Row rules (filled, faint, multiple, empty, borderline, unstable) and the TA
  images (overlay, row crops) carry over unchanged.
- The sheet builder already shuffles question order (π) and option order (σ)
  per student, so the order the author enters options in never reaches a sheet.

## The TA's flow (PC, wide screen)

```
Start page ──► Upload scans ──► Reading pages (progress) ──► Results of the upload
    │                                                         │
    └──► Make a RAT                                           ▼
                                               [ Review 12 flagged sheets ] ──► one sheet at a time
                                                                               └► "Next sheet" … until done
```

### Start page

- **Make a RAT** (see the RAT editor below), and **Import from Markdown**, shown
  as "coming later" until the format is known.
- **Upload scans**: one or more PDFs, by drag and drop or a file picker. The
  RAT comes from the QR codes (sheet ids are unique across RATs), so the TA
  doesn't pick it. A PDF that holds sheets of two RATs is split between them.
- The RATs, by number (newest first until 2026-12-06), with their state: *Draft*, *Sheets printed*,
  *Scanning 83 / 97 finished*, *Done*.
- A link to **How to scan on the campus printers** (below).

### Reading the upload

Pages are read in the background, about half a second each. The page shows
"Reading page 37 of 104" and moves on to the results by itself. A tab can be
closed meanwhile; the upload keeps going.

### Results of an upload (the RAT's sheet list)

A progress bar at the top: **"71 of 97 sheets finished"**, counting every
student on the roster. Below it, the call to action **Review 12 flagged sheets**,
which starts the review at the first one. Then the sheets in sections,
alphabetical by surname within each:

| Section | What is in it | TA work |
| --- | --- | --- |
| **Flagged** | At least one row the reader wasn't sure of | Review each, then accept |
| **Clean** | Every row read automatically | None: finished as soon as it is read (can open any to check) |
| **Blank** | No mark anywhere on the sheet | None: scores 0 |
| **Couldn't read** | A page with markers but no readable QR, or fewer than three markers | Pick the student (the full page image shows the printed name), then review as flagged |
| **Not scanned** | Students whose sheet is in no upload so far | Upload the missing pages, or one of two buttons per student: **Mark as 0**, or **Sheet missing**, which asks for the score (points out of the RAT's maximum) to enter by hand |

Each row shows name, team and the badge. A flagged sheet that has been accepted
stays in *Flagged* with an *Accepted* badge, so the TA can see what they did.
A student marked 0 or given a score by hand moves out of *Not scanned* with a
*0* or *Entered by hand* badge. Both can be undone, and both are logged. If the
sheet turns up in a later upload, the scan takes over and the change log keeps
the earlier choice.

**"Flagged"** is the name for the sheets that need a TA. "Finished" counts clean, blank,
accepted, marked 0 and entered-by-hand sheets. The RAT is done when every student
is finished.

Page-level notes, in small print under the list:
- *42 pages had no sheet on them (back sides)*, listed as thumbnails. A page
  without markers is either the back of a duplex scan or a front that is
  too damaged to read, so the TA can glance through them.
- *Scanned twice*: a sheet found again in a later upload. If the readings are
  the same, nothing happens. If they differ, the sheet goes to *Flagged* with
  both images.
- *Not this course*: a QR code that belongs to no RAT on the server.

### Review screen

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ RAT 3 · Transport layer        ████████████░░░░  71 / 97 finished            │
│ Ane Holm · Team 4                                     Flagged sheet 3 of 12   │
├────────────────────────────────────┬─────────────────────────────────────────┤
│                                    │  1  B                                   │
│   scan block as the reader saw it  │  2  D                                   │
│   (overlay: green = filled,        │ ▶3  More than one mark                  │
│    orange = uncertain, orange box  │     [row crop, zoomed]                  │
│    around flagged rows; the        │     ( A ) ( B ) ( C ) ( D )  ( Blank )  │
│    current row highlighted)        │  4  A                                   │
│                                    │  …                                      │
│   [ full page ]  [ zoom ]          │ 10  Faint or unclear mark   ( A ) …     │
├────────────────────────────────────┴─────────────────────────────────────────┤
│  ◀ Previous                                   [ Accept and next sheet ▶ ]    │
└──────────────────────────────────────────────────────────────────────────────┘
```

- Left: the flattened scan block with the overlay, with a toggle to the full
  page. Right: every printed row in order. Flagged rows are open, with the reason, the zoomed row
  crop, and A–E / Blank buttons. Clean rows are one line and can be clicked to change.
- **Accept and next sheet** is enabled once every flagged row has an answer.
  After the last flagged sheet it says **Accept** and returns to the list,
  which now shows a full bar.
- Keyboard first, since this is a PC: `A`–`E` answer the current row, `0` is
  Blank, `↑`/`↓` move between flagged rows, `Enter` accepts and goes to the next sheet,
  `←` goes back. The keys are listed in small print at the bottom.
- An accepted sheet can be reopened and changed; every change is logged as now.
- Two TAs can review at once. *Review* hands each the next sheet nobody has
  open (a sheet is held for 10 minutes or until accepted).

### Blank sheets

A sheet where every bubble's darkness stays below the `uncertain` cut-off (minus
the margin), with all markers found, is **Blank**: score 0, no TA work. It still
shows a thumbnail in its section, so a TA can spot a sheet filled in with a very
light pencil. A sheet with only *some* empty rows keeps today's rule: each empty
row is flagged. It is rare enough that the TA work doesn't matter.

### How to scan on the campus printers (info page)

A plain page, written with the real printer once we know it. What the reader needs,
known now:

- **300 dpi, greyscale, PDF.** Not black-and-white or "text" mode: those
  threshold the image and erase faint pen marks.
- **One-sided** if the printer allows it (back sides only slow things down; they
  are skipped either way). No "skip blank pages" setting needed.
- Any order, any way up. Remove staples; flatten folded sheets.
- One PDF per stack is fine; several uploads to the same RAT are fine.
- To find out: how the file gets off the printer (scan to e-mail, to a USB stick,
  to a personal folder), the size limit of scan-to-e-mail (100 pages at 300 dpi
  grey may be 20–40 MB), the steps on the printer's screen, and how many sheets
  the feeder takes.

## The RAT editor

Moved to its own plan, [rat-editor-plan.md](rat-editor-plan.md) (2026-11-26),
which also replaces uploading RAT files in the site with Markdown import.

## Technology

**Python stays for everything on the server.** The reader (OpenCV), the sheets
(LaTeX) and their tests are Python and calibrated; a second back-end language
would add a service boundary and a second runtime with nothing gained at ~100
students. FastAPI and SQLite as in the architecture plan.

The real choice is **how the browser side is built**. Two screens do real work
in the browser (the RAT editor and the review screen); the rest are lists, forms
and uploads.

**Decided: A.**

| | A. Server pages + plain JS modules *(chosen)* | B. TypeScript single-page app (Svelte or React, Vite) |
| --- | --- | --- |
| Most pages | Jinja templates (htmx was planned, not needed) | Components calling a JSON API |
| Editor and review | Two plain scripts (`desk.js`, `editor.js`), KaTeX vendored | Components, typed state |
| Build step | None | `npm run build`, a Node stage in the Docker build |
| Languages to maintain | Python (+ a little JS) | Python + TypeScript, API contract between them |
| Tests | pytest + the existing jsdom setup | pytest + Vitest/Playwright |

A suits one maintainer and keeps the setup that exists. Its risk is that the
editor's state (options, previews, images, autosave) gets messy in plain JS. If
it does, those two screens alone can move to Svelte later, built to static files
that FastAPI serves, without changing the back end.

Not chosen: a Node/TypeScript back end with Python as a scanning service (two
services, two runtimes); Django (see the architecture plan).

Libraries added for this plan: **pypdfium2** to turn PDF pages into images
(permissive licence, prebuilt wheels; PyMuPDF is AGPL), **KaTeX** (vendored,
no CDN on a campus server).

## Data

New next to today's tables (`scans`, `answers`, `changes`):

| Table | Holds |
| --- | --- |
| uploads | file name, who, when, pages, state (reading / done / failed), progress |
| pages | upload, page number, outcome (sheet / no sheet / couldn't read / other RAT / duplicate), sheet id, page image |
| rats, questions, options, images | the RAT editor's data; a RAT exports to and imports from the JSON format |
| review_holds | sheet, TA, until when (two TAs reviewing at once) |

A scan is a row in `scans`, with a reference to its `page`.
Sheet status gains **Blank**, **Couldn't read**, **Marked 0** and **Entered by
hand** (a score without answers, stored with who entered it). A clean sheet is
finished when it is read.

Images: the full page (≈150 dpi JPEG, for the TA and for *Couldn't read*), the
flattened block and its overlay. They are kept until the RAT is closed and then
deleted, which replaces today's "deleted on confirm". The readings and change
log stay.

## Phases

There is no printer to scan on yet, so everything that needs real scans comes
last. Until then the scans are **simulated**: sheets built from the example RAT,
pen marks drawn on the rendered pages (`tests/scan_sim.py`),
with a little rotation, shift, noise and an upside-down page, bound into a PDF
together with back sides. RATs come from JSON files and the command-line build
until phase 3.

| # | Phase | Contents | Done when |
| --- | --- | --- | --- |
| 1 | PDF upload and review | `yarats/scan/pdf.py`: pages → outcomes (sheet, no sheet, couldn't read, other RAT, duplicate), with a `yarats-scan-pdf` command that prints a summary; a scan simulator for tests; in the site: upload, background reading with progress, the sheet list with sections and progress bar, the review screen with keyboard, *Couldn't read* → pick student, *Mark as 0* / *Sheet missing*, the blank-sheet rule, scores CSV; the info page with what we know | A TA uploads a simulated class of 100 sheets and finishes it on a PC |
| 2 | Accounts and RATs in the database | Logins and roles (architecture phase 1); several RATs, the roster from the Canvas group export (phase 2); keys and builds stored per RAT; review holds for two TAs at once | Two TAs work on the same RAT from their own logins |
| 3 | RAT editor | Editor, KaTeX preview, one image per question (in the sheets too), Preview PDF, Build sheets, lock after build | A RAT is written, its sheets built, and (simulated) scans reviewed without touching a file |
| 4 | Scanner calibration | Print test sheets, fill them with the pens from the earlier tests (including blank and faint sheets), scan them on a campus printer at 300 dpi grey; `tests/scans/` with expected readings; run the calibration; check the blank-sheet rule; fill in the info page | The reader's readings on real scanned pages are pinned by a test, like the pen photos in `tests/images` |
| 5 | Server | Docker Compose and the campus VM (architecture plan, "Running it") | The site runs on campus with real data |
| later | | Markdown import; Canvas; tRAT | |

Phase 4 was done on 2026-11-27: the testbed in `tests/scans` (14 sheets, four pens,
faint to blacked-in, changed and double answers, four empty sheets, one missing)
scanned at 300 dpi greyscale on a campus printer; the thresholds were lowered to
fit (empty bubbles read within +0.002), and every row reads as it should.
Done before: phase 1 on 2026-11-21; phase 2 on 2026-11-22 (the database with migrations,
several RATs, accounts and courses, the roster from Canvas, building sheets in the
site, review holds); phase 3 on 2026-11-26 and 27 ([rat-editor-plan.md](rat-editor-plan.md)).

Phase 4 can move up as soon as a printer is available. It changes thresholds,
not code, so it fits between any two phases. It must come before the first real
class is scanned, and phase 5 before real student data leaves a development machine.

## Decided on 2026-11-21

- **Not scanned**: per student, *Mark as 0* or *Sheet missing* (enter the score
  by hand).
- **Empty rows** on a sheet with other marks: flagged, as today.
- **Clean sheets**: finished as soon as they are read.
- **Option order**: doesn't matter; options are shuffled per student, and the
  editor shows no order.
- **Scan images**: kept until the RAT is closed.
- **Images**: at most one per question, between the text and the options; none
  in options.
- **Front end**: A (server pages + plain JS modules).
- **Order**: everything that needs a real printer comes after the upload, the
  database and the editor.

## Still open

- ~~**Absent students and the tRAT**~~: settled 2026-12-01. *Absent* is its own mark
  (0 on the iRAT and the tRAT), apart from *Sheet missing (mark 0)* ([trat-plan.md](trat-plan.md)).
- ~~**How the PDF gets off the printer**~~: settled, the info page is /help/scanning
  (Scan to Mail on the campus printers).
