# The website: scanned PDFs

```
yarats-web adduser you@example.com --name "Your Name" --site-admin     # once: asks for a password
yarats-build examples/test_example.json examples/test_roster.json -o out
yarats-web --rat examples/test_example.json --key out/ttm4100-2027v-rat03_key.json
```

`--rat` and `--key` add that RAT and the answer key of its printed sheets to the
course the RAT file names (created if needed: TTM4100 2027V is `ttm4100-2027v`),
once; the database keeps them. The key must be the one built together with the
sheets you printed: sheet IDs are random, so a rebuilt PDF has new IDs. A course
admin can also add a RAT (and its key) in the site: *Add a RAT* on the course page.

Everything lives in `data/`: the database, uploaded PDFs, scan images, and the
key that signs session cookies (`secret_key`). Behind HTTPS, set `YARATS_HTTPS=1`
so the cookie is only sent over HTTPS.

## Accounts and courses

Everyone signs in with e-mail and password; a session lasts 12 hours. Each RAT
belongs to a course (one offering: TTM4100 in 2027V), and each person has a role
per course:

| Role | May |
| --- | --- |
| TA | upload scans, review, mark students without a sheet, download results |
| Admin (course responsible) | the same, and add or remove staff, change roles, add RATs, close RATs |
| Site admin | create courses (with their first admin); admin on every course |

Nobody sets a password for someone else. Adding a person who has no account
(*Staff* on the course page) creates one and shows a one-time link, valid 7 days,
to send them; they choose their password there. *New password link* does the
same for a forgotten password, but only for someone who works on no course the
admin doesn't run (a site admin can always). The first account is made on the
command line with `yarats-web adduser … --site-admin`; `adduser` can also put an
account on a course (`--course ttm4100-2027v --role admin`).

Someone who isn't on a course gets "not found" for its pages, scans and images.
Every form and API call carries a CSRF token, and five wrong passwords for one
e-mail address block signing in with it for a quarter of an hour.

## Students and sheets

**Students** (course page, admins): upload the Canvas group roster (People ›
Groups › the group set › Import › *Download Course Roster CSV*, or a roster
.json). The page shows what would change (new students, team changes, students no
longer in the file, students without a team) before anything is saved. Students
are matched on their Canvas id; "Team 3" becomes team 3. A student missing from a
new file is marked as having left: their sheets and scores stay, they get no new
sheets.

**Building sheets** (a RAT's page, admins): *Build sheets* gives every active
student a personal sheet (name and team, questions and options in their own
order, a new sheet id) and stores the answer key; the PDF is built with pdflatex
in the background and can be downloaded by the course's staff. Print it two-sided.
Students who join later get *Build sheets for N students without one*: only their
sheets are added. *Build all again* is possible until the first answer is in
(printed sheets then stop scanning: new ids). A RAT whose sheets were built with
`yarats-build` comes in with its answer key instead (*Add a RAT*).

## Uploading and reviewing

A stack of sheets scanned on a printer comes as one PDF. The course page
(`/courses/<id>`) takes one or more PDFs; they are read in the background (about 0.2 s a page) and
the page shows progress. Page order and orientation don't matter, and one stack
can hold several of the course's RATs: each sheet's QR code says whose it is and
which RAT. Sheets of another course's RATs are set aside.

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
sheet's change log is under it. A flagged sheet open in one TA's review screen
is held for them for 10 minutes (renewed while they answer, ended by *Accept*):
another TA's *next sheet* skips it, and opening it anyway shows who has it.

Back sides are skipped (listed at the bottom of the sheet list). A sheet scanned
again that reads the same changes nothing; one that reads differently flags only
the rows that differ. The results come as a CSV per RAT.

**Closing a RAT** (admins; bottom of its sheet list), once its scores are final, deletes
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
python -m yarats.web --data out/demo/data adduser you@example.com --name You --site-admin
python -m yarats.web --data out/demo/data --rat examples/test_example.json \
    --key out/demo/ttm4100-2027v-rat03_key.json
```

then sign in and upload `out/demo/scans.pdf` on the course page (TTM4100 2027V). The demo is a fictional class:
a shuffled two-sided scan with some pages upside down, a few flagged, blank and
missing sheets, and one scuffed QR code.

## The database

SQLite (`data/yarats.db`), described by the models in `yarats/web/db.py`; the
site runs its Alembic migrations when it starts. After changing a model, write
the migration with `python -m yarats.web.migrations "what changed"` and check it.
A database from before the migrations (made before 2026-11-22, test data only)
is refused: delete it.
