# Architecture and plan

> **Status 2026-12-06.** What exists is described in [scanning.md](scanning.md); this
> plan keeps the decisions. Every phase is built; **none of it has been used in class
> yet**, which waits for the campus server (the deployment step below,
> [deploy.md](deploy.md)). Phase by phase: 0 done (Docker: the app, Caddy and hourly
> backups, [deploy.md](deploy.md)); 1 done, without the generic change-log hook and
> sqladmin (each sheet's answers and each RAT's text and scoring have their own change
> log, and the store writes everything else to an `audit` table); 2 done for the roster
> (the gradebook upload was dropped: see *Scores to Canvas* in the backlog); 3, 4 and 6
> done (the RAT editor, without a question bank); 5 done as decided on 2026-12-05 (the
> scores CSV, uploaded to Canvas by hand; `python -m yarats.canvas` for Canvas's own
> file); 7 built as [trat-plan.md](trat-plan.md) describes and load-tested, not yet
> used in class; 8 mostly done (rate limits on sign-in and team codes, data retention,
> a security review and its fixes, the migrations collapsed into one), left: a restore
> drill and the privacy review with the department, both on the server (the checklist
> in [deploy.md](deploy.md), *Before real students' data goes in*). Built
> differently from the sketch below: `yarats/web/` is flat modules (auth.py,
> editor.py, …) rather than subpackages, routers importing services but never each
> other; there is no htmx; and a RAT is one JSON document in `rats` rather than
> question and option tables. Reviewed 2026-11-30: no other stack would have been
> better, the tRAT included (SQLite with one writer suits the scratch check).

Revised 2026-11-17. Decided: a website in **Python with FastAPI**, data in
**SQLite**, Canvas by **CSV upload and download** (no API), staff accounts in
the app (no Feide to start), later on a **campus server** used from PCs on the
campus network. Development runs locally until that server exists. The final grade is
weighted **in Canvas**; YARATS exports the iRAT and tRAT columns as percentages.
The site grows out of today's scanning app; there is no rewrite.

## Constraints

| | Consequence |
| --- | --- |
| About 100 students, 15–20 teams, one RAT a week | One process, one SQLite file; nothing to scale |
| The reader (OpenCV) and the sheets (LaTeX) are Python, calibrated on hand-filled sheets scanned on a printer and pinned by tests | They stay as they are; the site calls them |
| Staff log in over eduroam Wi-Fi | Accounts with hashed passwords, sessions, CSRF protection, HTTPS |
| Staff can change any data, every change logged (FR16) | All writes go through one place that records who, when, old and new |
| Scratchcard: the server decides every scratch, under 0.5 s | A transaction with a uniqueness rule per attempt |
| One maintainer | Few dependencies, one language, one container |

## Two layers

```
yarats/                  the library: no web code, no database
  scan/                  reads a scanned sheet
  layout.py, ../latex/   sheet design and geometry (versioned)
  build_sheets.py        shuffled personal sheets (PDF) and their answer key
  latex_text.py, sheet_ids.py, key.py, ratfile.py, grading.py
  canvas.py              Canvas CSV: group roster and gradebook in, grade upload out

yarats/web/              the website (FastAPI), grows from today's scanning app
  app.py                 create_app: settings, routers, middleware
  db/                    SQLAlchemy models, Alembic migrations, audit log
  auth/                  accounts, login, roles, sessions, CSRF
  course/                students and teams; Canvas uploads (group roster, gradebook)
  rats/                  RAT import and editing, sheet builds, answer keys
  scanning/              TA dashboard, scan, sheets, enter by hand  (today's app)
  trat/                  team sheets, team links, scratchcard, live view
  grades/                results, Canvas download, what changed since the last one
  templates/, static/    Jinja pages, desk.js (review), editor.js, scratchcard.js
```

Rule: `yarats/` never imports from `yarats/web/`. The library stays usable from
the command line and in tests without a server.

## Choices inside FastAPI

FastAPI leaves accounts, forms and admin to the application. Each is kept small:

- **Database: SQLAlchemy 2 + Alembic, SQLite in WAL mode.** Replaces the
  hand-written SQL and migrations in `web/store.py`; the first Alembic migration
  takes over today's schema so existing data stays. One file to back up.
- **Accounts (`auth.py`)**, as built on 2026-11-22: a `users` table (email, name,
  password hash with argon2, site admin flag) and roles *per course*
  (`course_staff`: admin = course responsible, or TA); signed session cookies
  (Starlette `SessionMiddleware`), a CSRF token checked on every form and API
  write. (Since 2026-12-06: a session ends 12 h after signing in, and a counter per
  user, `session_gen`, in the cookie lets signing out or a new password end every
  session of that user; see `auth.py`.) Course admins add staff through one-time password links (no e-mail
  sending) and add RATs; site admins create courses. `require_course(course,
  role)` guards each route. No auth framework needed. Feide can be added later
  through OIDC without changing the tables.
- **Editing any data (FR16)**: the pages for normal work (scan, results, RATs,
  teams), plus a plain "data" section for the lecturer (sqladmin, an admin
  interface for SQLAlchemy models) for the rare correction that has no page.
- **Change log**: one SQLAlchemy `before_flush` hook writes a row per changed
  field (table, row, field, old, new, user, time). Every page, the API and the
  admin go through it, so nothing escapes the log.
- **Forms**: Jinja templates posting to routes that validate with Pydantic; htmx
  for partial updates (lists, live view, inline edits). No front-end build step.
  Plain scripts only where the browser does real work: review (`desk.js`, with
  its jsdom test), the scratchcard, the KaTeX preview.
- **Scratch check**: `BEGIN IMMEDIATE` (SQLite serialises writers) and a unique
  constraint on (team, RAT, question, attempt). The phone sends the row state it
  last saw; a stale or duplicate scratch is rejected and the card reloads.
- **Live updates**: polling every few seconds, as the spec asks.
- **PDF builds**: pdflatex in a background thread; the page shows progress and
  offers the PDF when done.
- **One process**: uvicorn with a single worker (SQLite and the in-process
  background jobs want one writer). At this load that is plenty.

## Data model

| Table | Holds |
| --- | --- |
| users | staff accounts and roles |
| students | Canvas user id, name, login (for staff, never printed), section, team |
| teams | name or number |
| gradebook_columns | Canvas assignment id, name, points possible (from the gradebook upload) |
| questions, options | the question bank (canonical order, correct option, tags) |
| rats | title, date, iRAT and tRAT question lists, Canvas iRAT and tRAT columns, tRAT state |
| sheet_builds | layout version, PDF, when; one per build |
| irat_sheets | sheet id, student, seed, question and option order (the answer key) |
| scans, answers | as today: bubble readings, results, TA decisions |
| team_links | per team and RAT, hashed token |
| scratches | team, RAT, question, option, attempt, correct, time, device, void |
| exports | what was downloaded for Canvas, per RAT and column, to show changes |
| change_log | every change: table, row, field, old, new, who, when |

Scores are computed from answers, scratches and keys, never stored as the truth.

## Canvas by upload and download

Uses `yarats/canvas.py` (see `docs/canvas.md`).

1. **Upload the group roster** (People > Groups > Import > Download Course Roster
   CSV): students and teams are created or updated, matched on Canvas user id.
   The page shows who is new, who left and who changed team before saving.
2. **Upload the gradebook export** (Grades > Export): the site learns the
   assignment columns (id, name, points). Each RAT is linked to its *Individual*
   and *Team* column.
3. **Download for Canvas**: one CSV per RAT with both columns, only students with
   a final score, as a percentage of each column's points (7/10 on a 100-point
   column is 70). The lecturer imports it under Grades > Import, where Canvas
   shows every change before saving. The site remembers what it exported and
   marks what changed since.

**Weighting lives in Canvas.** The *Individual Quiz* and *Team Quiz* columns sit
in two assignment groups, and the course weights them ("Weight final grade based
on assignment groups", e.g. 70% and 30%). YARATS never exports a weighted total,
which Canvas would count as one more assignment. YARATS still applies the rules
Canvas can't know: a student who was absent gets 0 on both (decided 2026-12-01,
replacing "no tRAT score"), and when a
tRAT is cancelled but the iRAT was held, the student's iRAT percentage is also
exported in that week's Team Quiz column, so the iRAT counts for that week
(70% × iRAT + 30% × iRAT). That holds because every quiz column has the same
points possible (100 today); the site warns if they differ.

## Running it

**Until the server exists**, everything runs on the development machine: the
same Docker Compose setup, or `yarats-web` directly, on localhost.

**On campus, once available:**

- Ask IT for a small VM on the campus server network with a DNS name, reachable
  from eduroam on port 443, and an HTTPS certificate.
- Its size, from the load test with 300 students (numbers in
  [trat-plan.md](trat-plan.md)): 2 vCPUs (one for the site, one for a build or a scan
  being read; more don't make one process faster), 4 GB RAM (the site used at most
  about 440 MB with pdflatex), 40–50 GB SSD (a RAT for 300 students is about 250 MB:
  the uploaded scan and its page images; TeX Live is 2–5 GB). Linux, an LTS release.
- Not a machine on eduroam Wi-Fi: eduroam keeps Wi-Fi devices from reaching each
  other (students' phones need to reach the site for the tRAT).
- Docker Compose (built 2026-12-06, [deploy.md](deploy.md)): Caddy (HTTPS, reverse
  proxy), the app (Python, OpenCV, a TeX Live subset) and a backup service (the
  database by SQLite's online backup every hour, and a mirror of the files, onto
  another disk). Updating: `deploy/update.sh`.

## Plan

> **2026-11-21:** scanned PDFs from the campus printers became the TA flow, at a
> PC. [pdf-scanning-plan.md](pdf-scanning-plan.md) has the new phase order; the table below still describes the content of
> accounts, course data, Canvas and the tRAT.

Each phase ends with something usable in class, and today's scanning keeps
working throughout. **Deploying to the campus server** is a separate step, done
whenever the server is ready (the same Compose file, plus the certificate and a
backup job). It is needed before real student data is used, at the latest
before phase 5.

| # | Phase | Contents | Done when |
| --- | --- | --- | --- |
| 0 | Local setup | Docker Compose (Caddy + app) running on the development machine; settings from environment variables | `docker compose up` gives the site |
| 1 | Accounts and database | SQLAlchemy models and Alembic (taking over today's tables); users, login, roles, CSRF; change log hook; sqladmin for the lecturer | TAs log in with their own accounts; the access-code link is gone |
| 2 | Course data | Canvas group roster and gradebook uploads with a preview; students, teams, columns | The real class and teams are in the site |
| 3 | RATs and sheets | Import RAT files; several RATs, one active; build the PDF in the site; answer keys in the database | Next week's sheets are printed from the site |
| 4 | TA flow | Replaced by upload and review of scanned PDFs ([pdf-scanning-plan.md](pdf-scanning-plan.md)) | A TA finishes a class's scans at a PC |
| 5 | Grades to Canvas | Results page; Canvas download with the iRAT column; changes since the last download | iRAT grades for a real RAT are in Canvas: **the iRAT loop is complete** |
| 6 | Authoring | Question bank and RAT editor with live math preview | A RAT is written in the site, without a JSON file |
| 7 | tRAT | Team sheets with QR links, scratchcard with the server check, open/close and live view, void a scratch, TA entry for a locked-out team; the Team column in the Canvas download | 20 simulated teams scratch at once, each scratch under 0.5 s, never two first attempts |
| 8 | Hardening | Rate limiting on the public card, restore drill, data retention, privacy review | The NFR checklist is ticked |

Phases 6 and 7 can swap, if paper scratchcards cost more each week than
writing JSON files.

## Considered and not chosen

- **Django**: accounts and an admin built in, but a rewrite of the working web
  layer and a second set of conventions to learn. FastAPI keeps the current
  code and tests and grows from them; the pieces Django would bring are small
  here (see "Choices inside FastAPI").
- **Rust**: the reader (OpenCV) and sheets (LaTeX) would need rewriting or a
  second language next to them, and nothing in the load needs Rust's speed.
- **Canvas API / LTI**: needs a developer key or LTI registration from NTNU's
  Canvas administrators, and personal tokens may not be allowed for this use.
  Upload and download need nobody's approval. `canvas.py` keeps the three steps
  (roster, columns, grades) in one module, so an API version can replace them
  later without touching the rest.
- **Feide**: not needed to start; OIDC can be added to `auth/` later.

## Decided on 2026-11-17

- **Server**: assumed available later; develop locally until then.
- **Weighting**: in Canvas (assignment group weights); YARATS exports the two
  columns, never a total. A cancelled tRAT gets the iRAT percentage, so the iRAT
  counts for that week.
- **Scores**: as a percentage of the Canvas column's points.
- **Sheet header**: name and team only; no student number or username on the sheet.

## Decided on 2026-12-01

- **Absent is 0**, on the iRAT and the tRAT; students may miss a RAT, and every RAT
  counts. (Counting the best n of m RATs may come later; scores are computed, never
  stored, so it is a change in results.py and the export only.) A student who was
  there without an iRAT sheet gets 0 on the iRAT and the team's tRAT score.
- **tRAT scoring**: only the first scratch earns the point, as on the paper cards today.
- **tRAT phones**: any phone with the team's link can scratch; the server decides
  every scratch, refuses a stale one, and shows each phone the others' scratches.
- **A student who sat with another team**: no team change per RAT; staff set that
  student's tRAT score by hand, logged.

## Decided on 2026-12-02

- **Totals in YARATS** (this replaces "weighting in Canvas" above): each RAT's total is
  iRAT and tRAT weighted per course (30 % tRAT unless an admin changes it), and a
  student's total is the average of their RATs, or of only their best n (a course
  setting, under the scores page's cogwheel). The CSV has the total first, then
  each RAT's iRAT, tRAT and total.
- **Give 0** is one mark for a sheet that never came in: 0 on the iRAT and the tRAT
  (Absent and Sheet missing were merged); a tRAT score can be set by hand.

## Backlog

- **Results by e-mail** (assessed 2026-12-02, not started): after a RAT is closed, an
  admin sends each student their iRAT and tRAT score and the RAT's total, with a
  course contact for questions. To `<login>@stud.ntnu.no` (the login is already in
  the roster), from an NTNU mailbox IT creates (e.g. yarats@ntnu.no), through NTNU's
  Microsoft 365: an internal SMTP relay that allows the server's IP, or the
  Microsoft Graph sendMail API with an app limited to that one mailbox. Not an
  outside mail service (data processor agreement, ntnu.no's sender checks), and not
  SMTP with a mailbox password (being phased out by Microsoft). In the site: Send
  results on a closed RAT's page (preview, confirm), a log of what was sent to whom,
  corrections only to those whose score changed, a rate limit (Exchange Online
  allows about 30 messages a minute). Ask IT together with the VM; check with the
  department how scores sent by e-mail are registered as processing of personal
  data. First: whether Canvas (scores posted in the gradebook notify students) is
  enough.
- **Scores to Canvas** (decided 2026-12-05): the scores CSV is downloaded from the
  site and uploaded to Canvas by hand. No gradebook upload or Canvas link in the site.

## Built on 2026-12-05 (from the backlog)

- **A tRAT that differs from the iRAT**: each question is on both, or on the iRAT or
  the tRAT only: a choice in the editor's question header (when the RAT has a tRAT),
  `{iRAT only}` / `{tRAT only}` at the end of the `##` line in Markdown, kept in
  copies, export and import. Whether the RAT has a tRAT at all is one switch, in the
  editor's *Team RAT* box (saved with the questions; the RAT page only shows it), and
  `team_rat: no` in Markdown; a file with every question `{iRAT only}` reads the same.
  The RAT file keeps the two lists (`trat.questions` null
  when it is the iRAT's) and the questions in the order written.
- **Question-only team sheets**: besides its QR sheet, each team gets sheets with the
  same questions and letters, without the QR code, so the team shares two and two:
  half the team, rounded up, counting the QR sheet (6 students: the QR sheet and 2
  more; 1-2 students: the QR sheet alone). Not a setting.
- **A tRAT timer**: the live view counts up from the opening. An optional time limit
  (set in the live view, any time) makes the phones count down to it and stay at
  00:00; *Close the tRAT by itself* (off by default) closes it then, checked whenever
  a phone or the live view asks. Opening it again starts the count again.
- **Load test**: 20 teams scratching while a TA uploads a 60-page scan; nothing slowed
  down that a phone would notice (numbers in [trat-plan.md](trat-plan.md)).
- **Formulas can't reach the server's files** (2026-12-06): pdflatex would `\input` any
  file it can read (TeX Live's `openin_any` doesn't stop absolute paths), so a question
  author could print, say, the session key on a preview. Formulas now take only an
  allowlist of commands (`yarats/math_commands.py`: KaTeX's, without those that program
  TeX); anything else is printed as text and listed as a problem in the editor. Image
  names and the team sheets' link are checked before they go into LaTeX.
- **Ready for a server, and for the next maintainer** (2026-12-06): Docker (the app, Caddy,
  hourly backups with `yarats-web backup`/`restore`), [deploy.md](deploy.md), the page
  *Keeping the site running* for admins (status for site admins: version, last backup,
  disk), and context for AI coding agents (`AGENTS.md`, `docs/agents/`), with the
  workflows in the README.
- **Setting up a new course** (2026-12-15): a course admin who creates a course goes
  straight to its page; there, until the course has a roster and a RAT, its admins see
  *Set up the course*, three steps with links: add the roster (needed for sheets), add
  TAs (optional, never the current step) and make the first RAT. Computed from the
  data (`courses.Courses.setup`), so nothing is stored and nothing needs dismissing. A
  course card on the home page with no roster says so, with a link for its admins.
- **A security review and its fixes** (2026-12-06): sign-in limited to four argon2
  checks at once (each takes 64 MiB) and counted before the check; sessions end on
  signing out and on a new password (on every device: `users.session_gen`) and 12
  hours after signing in; roster previews deleted after an hour; huge PDF pages
  rendered smaller; pdflatex with `-no-shell-escape`; messages for a page in the
  session, not the address; GETs from other sites note nothing; CSV cells a
  spreadsheet would run neutralised.
- **The migrations collapsed into one** (2026-12-06): `0013_initial` builds the whole
  schema; a database at the last development revision (0012) is taken over, older
  ones are refused with what to do.
