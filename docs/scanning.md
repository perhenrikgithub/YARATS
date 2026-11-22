# The website: scanned PDFs

```
yarats-build examples/test_example.json examples/test_roster.json -o out
yarats-web --rat examples/test_example.json --key out/ttm4100-2027v-rat03_key.json
```

`--rat` and `--key` add that RAT and the answer key of its printed sheets to the
site (once; the database keeps them, so later starts need neither). The key must
be the one built together with the sheets you printed: sheet IDs are random, so
a rebuilt PDF has new IDs.

The terminal prints a link ending in `?t=<access code>`. Open it once and that
browser stays signed in for a week; the code is kept in `data/access_code.txt`.
(Accounts replace the code later in phase 2.) Everything lives in `data/`: the
database, uploaded PDFs and scan images.

## Uploading and reviewing

A stack of sheets scanned on a printer comes as one PDF. The start page (`/`)
takes one or more PDFs; they are read in the background (about 0.2 s a page) and
the page shows progress. Page order and orientation don't matter, and one stack
can hold several RATs: each sheet's QR code says whose it is and which RAT.

Each RAT has its sheet list (`/rats/<rat id>`): every student, by surname, in
sections, with a progress bar and a **Review** button.

| Section | Meaning | TA work |
| --- | --- | --- |
| Flagged | rows the reader wasn't sure of (also once answered: *Accepted*) | **Review**: one sheet at a time, then *Accept* |
| Clean | every row read automatically | none: finished as it is read |
| Blank | no mark anywhere | none: scores 0 |
| Couldn't read | a page with a sheet, but no readable QR code | pick the student; the page is read again |
| Not scanned | no sheet in any upload | upload it, **Mark as 0**, or **Sheet missing** (score by hand) |
| No sheet | marked 0, a score by hand, or answers entered by hand | undo if the sheet turns up (a scan replaces it anyway) |

The review screen (`/review/<sheet id>`) shows what the scanner saw (or the
whole page) beside the rows; flagged rows are open with their reason and a
zoomed crop. Keys: `A`–`E` answer the current row, `0` is Blank, `↑`/`↓` move,
`Enter` accepts and opens the next flagged sheet, `←`/`→` previous and skip. A
sheet's change log is under it.

Back sides are skipped (listed at the bottom of the sheet list). A sheet scanned
again that reads the same changes nothing; one that reads differently flags only
the rows that differ. The results come as a CSV per RAT.

**Closing a RAT** (bottom of its sheet list), once its scores are final, deletes
its scan images, and uploaded PDFs that hold nothing of an open RAT any more.
Answers, readings and the change log stay. A sheet of a closed RAT in a later
upload is set aside.

Scan at 300 dpi in grayscale; black-and-white modes erase faint marks. The blank
cut-off and the thresholds are still those calibrated on pen photos
(`tests/images`) until real printer scans have been checked.

From the command line, without the site:

```
yarats-scan-pdf scans.pdf --key out/<rat id>_key.json [--json summary.json]
```

## Trying it without a printer

```
python -m tests.demo out/demo --students 60
python -m yarats.web --data out/demo/data --rat examples/test_example.json \
    --key out/demo/ttm4100-2027v-rat03_key.json
```

then upload `out/demo/scans.pdf` on the start page. The demo is a fictional class:
a shuffled two-sided scan with some pages upside down, a few flagged, blank and
missing sheets, and one scuffed QR code.

## The database

SQLite (`data/yarats.db`), described by the models in `yarats/web/db.py`; the
site runs its Alembic migrations when it starts. After changing a model, write
the migration with `python -m yarats.web.migrations "what changed"` and check it.
A database from before the migrations (made before 2026-11-22, test data only)
is refused: delete it.
