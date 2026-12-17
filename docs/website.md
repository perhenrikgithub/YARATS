# The website

How the site works, for whoever runs it. Staff see the same in short in the site's
*Help* tab.

```
yarats-web adduser you@example.com --name "Your Name" --site-admin     # once: asks for a password
yarats-build examples/test_example.json examples/test_roster.json -o out
yarats-web --rat examples/test_example.json --key out/ttm4100-2027v-rat03_key.json
```

`--rat` and `--key` add that RAT and the answer key of its printed sheets to the
course the RAT file names (created if needed: TTM4100 2027V is `ttm4100-2027v`),
once; the database keeps them. The key must be the one built together with the
sheets you printed: sheet IDs are random, so a rebuilt PDF has new IDs. That is
for development and tests; in the site, a course admin writes a RAT in the editor
(*New RAT* on the course page).

Everything lives in `data/`: the database, uploaded PDFs, scan images, and the
key that signs session cookies (`secret_key`). Behind HTTPS, set `YARATS_HTTPS=1`
so the cookie is only sent over HTTPS.

## Accounts and courses

Everyone signs in with e-mail and password; a session lasts 12 hours from signing in.
Signing out, or setting a new password, signs that person out on every device. Each RAT
belongs to a course (one offering: TTM4100 in 2027V), and each person has a role
per course:

| Role | May |
| --- | --- |
| TA | upload scans, review, mark students without a sheet, print sheets, download results, see the questions |
| Admin (course responsible) | the same, and add or remove TAs, upload the roster, write, copy, import and build RATs, fix them and adjust their scoring, close RATs, create courses (becoming their admin), archive a course |
| Site admin | admin on every course; the only one who makes, changes or removes admins, and who deletes courses |

Nobody sets a password for someone else. Adding a person who has no account
(*Staff* on the course page) creates one and shows a one-time link, valid 7 days,
to send them; they choose their password there. *New password link* does the
same for a forgotten password, but only for someone who works on no course the
admin doesn't run (a site admin can always). The first account is made on the
command line with `yarats-web adduser … --site-admin`; `adduser` can also put an
account on a course (`--course ttm4100-2027v --role admin`).

The home page has a card per course with its open RATs and what is left in each
(flagged, waiting to be accepted, pages that couldn't be read, not scanned). Site
admins and anyone who is admin on a course create courses there (*Create a
course*: code, semester, and optionally an icon and a name). An admin who creates a
course becomes its admin; a site admin may name its first admin instead. For TAs
the button is greyed out.

A course ends from its settings (the cogwheel at the top of the course page, *End
the course*), in one of two ways:

| | Archive (the course's admins) | Delete (site admins) |
| --- | --- | --- |
| Kept | the course and its RATs (questions, options), read-only, listed under *Archived courses* | nothing |
| Deleted | the roster, sheets, scans, answers, scores, uploads and built PDFs | everything |

Archiving is the normal end of a semester: the questions can be reused in a later
course, the students' data doesn't outlive the course. It warns about RATs that
aren't closed yet, with a link to the course's scores. Neither happens at once: 24 hours later,
and until then everyone on the course sees when, and a site admin or the course's
admin can *Keep the course*. An archived course can still be deleted. Accounts
always stay.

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
sheets. A sheet keeps the team printed on it: a new roster changes the teams of
sheets built afterwards, not of RATs already printed (the course's scores table shows
each student's team now).

**Writing a RAT** (course page, admins): *New RAT* makes a draft with the next
number and opens the editor (`/rats/<id>/edit`): number, topic and date, then up to
20 questions, each with its text, 2 to 5 options (one marked correct) and a note
that is never printed. Text takes math as on the sheets (`$…$`, `$$…$$`) and
`**bold**`, `*italic*` and `` `code` ``, with a live preview under each field. It
saves a second after the last change; if another admin saved in between, it stops
and asks to reload. Problems (an empty text or option, no correct option, a formula
that isn't closed or doesn't read, a number another RAT has) are listed beside the
questions and stop *Build sheets*. A question can have one image (PNG or JPG, printed as
wide as the column), between its text and its options. *Preview sheet* builds one sample sheet with
the real LaTeX (the questions in the order written) and says how long a sheet is;
a RAT may run over one A4 sheet (each student's sheet then starts on a new A4
sheet, and only the first page is scanned). A draft can be deleted (at once). TAs see
the editor read-only.

**After the sheets are built** the editor still takes text, notes and images (a
typo; printed sheets keep the old text), but nothing can be added, removed or
moved; every change goes in the RAT's change log, shown under the questions.
Before anything is scanned, *Edit the questions* throws the built sheets away to
change the questions freely (build and print again). Once answers are in, each
question's **Scoring** says which options give the point: tick more than one
(a badly worded question), another one (a wrong key), or *This question doesn't
count*, which leaves it out of every student's points and maximum. A reason is
required and logged; before saving, it says how many scores change and the average
before and after. Everything is recomputed at once; the RAT's page then reminds
that the CSV for Canvas is out of date, and lists scores entered by hand before the
change (they were given out of the old maximum and stay as they are).

**RATs in Markdown** (course page, admins): *Import .md / .zip* takes any number of
`.md` files with their images, or `.zip` files of them, and makes each `.md` a
draft; what it didn't understand is listed per file with line numbers. *Download
.md* in the editor gives a RAT back in the same syntax (a `.zip` with `figures/` when
it has images), and the course page has an empty template. The syntax is in
`yarats/ratmd.py` and on the site's help page `/help/markdown`.

**Copying a RAT** (course page, admins): *Copy from another course* lists the RATs
of every course you are admin on, archived ones too, the same course code first; the
copy is a draft here with the next number, the same topic, questions, options, notes
and images, and the editor says where it was copied from. A question whose scoring
was changed in the RAT it comes from (it didn't count, or more options gave the
point) carries that with it: the copy page lists it, and the editor warns on the
question until someone clicks *Checked*. A key corrected after the RAT (another
single option gave the point) is the copy's key. The warnings travel with further
copies.

**Building sheets** (a RAT's page, admins): *Build sheets* gives every active
student a personal sheet (name and team, questions and options in their own
order, a new sheet id) and stores the answer key; the PDF is built with pdflatex
in the background and can be downloaded by the course's staff. Print it two-sided.
Students who join later get *Build sheets for N students without one*: only their
sheets are added. *Build all again* is possible until the first answer is in
(printed sheets then stop scanning: new ids).

## Uploading and reviewing

A stack of sheets scanned on a printer comes as one PDF. The course page
(`/courses/<id>`) takes one or more PDFs; they are read in the background (about 0.2 s a page) and
the page shows progress. Page order and orientation don't matter, and one stack
can hold several of the course's RATs: each sheet's QR code says whose it is and
which RAT. Sheets of another course's RATs are set aside, and so are sheets printed
from an older build of a RAT (building again gives new sheet ids). When the sheets
all belong to one RAT the site goes on to its sheet list; otherwise the reading page
stays and says what each PDF held, also when it held no sheet of the course.

Each RAT has its sheet list (`/rats/<rat id>`): every student, by surname, in
sections, with a progress bar and a **Review** button.

| Section | Meaning | TA work |
| --- | --- | --- |
| Flagged | rows the reader wasn't sure of (also once answered: *Accepted*) | **Review**: one sheet at a time, then *Accept* |
| Clean | every row read automatically | none: finished as it is read |
| Blank | no mark anywhere | none: scores 0 |
| Couldn't read | a page with a sheet, but no readable QR code | pick the student; the page is read again |
| Not scanned | no sheet in any upload | upload it, **Give 0** (0 on the iRAT and the tRAT; *Give 0 to all* does every one), or **Mark manually** (a score, or the answers) |
| No sheet | absent, marked 0, a score by hand, or answers entered by hand | undo if the sheet turns up (a scan replaces it anyway) |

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

Scan at 300 dpi, **greyscale**, with the original set to two-sided. Greyscale is
required: black-and-white modes erase faint marks, and full colour made faint
pencil lighter on the testbed (a few more rows for the TA). The printer's settings
have to be changed for every stack anyway (two-sided original). The thresholds are
calibrated on greyscale printer scans of the testbed in `tests/scans` (see
[sheet-layout.md](sheet-layout.md)).

**Scores** (course page, the course's staff): one table with every student and every
RAT with sheets, and one CSV for Canvas (`/courses/<id>/scores.csv`): per student their
total, then per RAT its iRAT, tRAT and total. A RAT's total weights the tRAT by the
course's setting (30 % unless an admin changes it); a student's total is the average of
their RATs, or of their best n if the course says so (the cogwheel on the scores page).
A column is in the CSV once it is ready (every iRAT sheet finished; the tRAT closed or
cancelled); the table greys out the others with why. When a RAT's scoring changes after
the scores were downloaded, the course page and the scores page say so. The scanned PDFs
can also be uploaded on a RAT's own page; they're sorted by RAT either way.

From the command line, without the site:

```
yarats-scan-pdf scans.pdf --key out/<rat id>_key.json [--json summary.json]
```

## The tRAT

Each team takes the tRAT right after the iRAT, on paper questions, scratching its
answers on a phone. Whether a RAT has a tRAT, and which questions are on it (each
question on both, or on one only), is set in the editor while it is a draft.

- **Team sheets** come in the same PDF as the students' sheets, team by team: one sheet
  per team with a QR code (`https://<site>/t/<token>`, and a short code to type at `/t`
  if the camera can't read it), plus question-only sheets so the team shares two and
  two. The questions keep their order; the options are shuffled per team and lettered
  A–E, the same on the phone. The links use `YARATS_PUBLIC_URL`.
- **The phone** (`/t/<token>`, no account) works only while the tRAT is open. Any phone
  with the link can scratch: two taps per scratch, the server decides each one and shows
  every phone the others' scratches. Only the first scratch earns the point. When the
  card is done it says so, with the score.
- **The staff** (the RAT's page): open and close the tRAT, a live view of every team's
  card with a timer (an optional time limit, and *Close the tRAT by itself*), void a
  mis-tap (logged with a reason), set one student's tRAT score by hand (for one who sat
  with another team), or **cancel** the tRAT, so each student's iRAT score counts for it.
  Closing the RAT closes its tRAT; a closed tRAT can be opened again.
- **Scores** show once the tRAT is closed. A student gets the team printed on their iRAT
  sheet's score; a score set by hand wins.
- Wrong links and codes are rate limited (30 per address in 10 minutes).

## Question results

A RAT's *Results* (`/rats/<id>/results`, the course's staff): for each iRAT question, the
share choosing each option among the finished sheets (blanks left out), letters in the
order the options were written, and flags (easy: over 90 % correct; hard: under 50 %).
Exports for the class, without names: PDF slides (Beamer, the default), PowerPoint, a
PDF handout, LaTeX source, images or CSV/JSON; staff can also get every student's
answer as a CSV. The flags stay on the staff page and data. When a course is archived,
each RAT's counts are kept, so results survive. Code: `yarats/stats.py`,
`yarats/report/`, `yarats/web/statpages.py`.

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
The migrations written during development (0001-0012) were collapsed into one,
`0013_initial`, on 2026-12-06. A database at 0012 is taken over as it is; one at an
older development revision is refused, with what to do (start it once on commit
f53c064, which brings it to 0012). A database from before the migrations (made before
2026-11-22, test data only) is refused too: delete it.

Changes are logged in three places: a sheet's answers and marks in `changes` (shown
under the sheet in the review screen), a RAT's text and scoring after its sheets
were built in `rat_changes` (under the questions in the editor), and everything else
staff change (courses, accounts, staff roles, the roster, RATs deleted or closed) in
`audit`, with who and when; `Store.audit()` reads it. A password is logged as
changed, never its hash.

A refused request is a page for the browser (`templates/error.html`, saying why) and
JSON (`{"detail": ...}`) for desk.js, editor.js and the API.
