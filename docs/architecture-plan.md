# Architecture: options and plan

Revised 2026-11-17 (replaces the version of 2026-11-16). How to grow YARATS from
today's prototype into the website in the specification: lecturer authoring,
several RATs, staff accounts, the TA scanning app, the online tRAT scratchcard,
and grades back to Canvas.

## Constraints

| | Consequence |
| --- | --- |
| A website, run on a server on campus, used from phones on eduroam | One server process; HTTPS needed, because staff log in over Wi-Fi |
| No Feide to start: accounts in the app, the lecturer creates TA accounts | The framework should bring login, sessions, password reset and CSRF |
| No Canvas API: the lecturer exports the gradebook and the group roster and imports one file back | Done: `yarats/canvas.py` (see `docs/canvas.md`) |
| About 100 students, 15–20 teams, one RAT a week | Tiny load: one process, SQLite is plenty |
| Sheets are LaTeX, the reader is Python + OpenCV, calibrated on real pen photos and pinned by tests | The server runs Python, TeX and OpenCV; these libraries are kept as they are |
| Staff can change any data, every change logged (FR16) | An admin interface over all data, with history |
| Scratchcard: the server decides every scratch, in under 0.5 s | A transaction with a uniqueness rule per attempt |
| Built and maintained by one person | Few parts, one language, one deployment |

## What stays whatever the framework

The library under `yarats/` is the valuable, tested part, and none of it
depends on a web framework:

| Module | Does |
| --- | --- |
| `scan/` | reads a photo of a sheet (fit, measure, rules, overlay and row crops, calibration) |
| `layout.py`, `latex/yarats-irat.sty` | the sheet design and its geometry, with versions |
| `build_sheets.py`, `latex_text.py`, `sheet_ids.py` | shuffled personal sheets as PDF, and their answer key |
| `key.py`, `ratfile.py`, `grading.py` | answer key, RAT files and rosters, grading |
| `canvas.py` | Canvas CSV in and out |

So the question is only what the **website** around it is built in.

## Options for the website

### Keep FastAPI (today's prototype)

- For: already there and tested; light; the scan API and pages work.
- Against: everything the rest of the spec needs must be assembled from separate
  pieces: login and sessions (fastapi-users), an admin over all data (sqladmin),
  forms and CSRF (WTForms), migrations (Alembic), change history (hand-made).
  Each piece is fine; together they are a framework you maintain yourself.

### Django (recommended)

- For: what the spec needs is built in. Accounts, login, sessions, password
  reset and CSRF; the **admin**, a complete editing interface over every table,
  which is most of FR16 ("staff can change any data") for free; ORM and
  migrations; forms with validation; file uploads. Change history per row comes
  from one small, widely used add-on (django-simple-history). Well documented,
  boring, stable for years.
- Against: a rewrite of the web layer (about 600 lines today: pages, API, store).
  The ORM is synchronous, which doesn't matter at this load.

### Rust (Axum, or Leptos for the front end)

You mentioned a Rust back end. Rust is an excellent language, but here it works
against you:

- **The reader would have to be rewritten or kept in Python.** OpenCV from Rust
  goes through the `opencv` crate, which needs a system OpenCV build and is hard
  to set up; the ArUco, homography and QR steps, the thresholds and all the pen
  calibration would have to be redone and re-validated. Keeping the reader in
  Python means two languages and a process boundary between them.
- **LaTeX stays an external program** either way, so Rust gains nothing there.
- **Nothing here needs Rust's strengths.** The load is about 20 phones at a time;
  Python answers a scratch in milliseconds. Memory safety and speed don't buy
  anything a lecturer or TA would notice.
- **Most of the work is forms, tables, login and admin pages**, which Rust web
  frameworks leave you to build. That is where the months would go.
- Single-binary deployment is attractive, but a Docker image gives the same
  "one thing to run" with Python.

If you want Rust for its own sake, the honest version is: Python for the site and
reader, and Rust for nothing yet. If one part ever proves slow (it won't at this
size), that part could move.

### Node / Next.js, Go

Same problem as Rust: the reader and the sheet builder are Python. A second
language would sit next to them, not replace them.

### Comparison

| | FastAPI (keep) | **Django** | Rust | Node / Go |
| --- | --- | --- | --- | --- |
| Reuses the reader, sheets, Canvas code | all | **all** | none or via a Python process | via a Python process |
| Accounts and login | add-ons | **built in** | build it | add-ons |
| Edit any data (FR16) | build it | **admin, built in** | build it | build it |
| Migrations, forms, CSRF | add-ons | **built in** | add-ons | add-ons |
| Languages to maintain | 1 | **1** | 2 | 2 |
| Work to the full spec | medium | **lowest** | highest | high |

## Decision: Django around the existing library

- **Structure.** The library `yarats/` stays framework-free (it must not import
  Django), and a Django project `site/` uses it:

  ```
  yarats/            library, as now (scan, sheets, key, grading, canvas)
  site/
    config/          settings, URLs
    accounts/        lecturer and TA accounts (Django auth + roles)
    course/          students, teams, Canvas imports (group roster, gradebook columns)
    bank/            questions and options, tags
    rats/            RATs, iRAT/tRAT question lists, sheet builds and answer keys
    scanning/        TA dashboard, scan, sheets, enter by hand
    trat/            team sheets, team links, scratchcard, lecturer live view
    grades/          results, Canvas export, what changed since the last export
  ```
- **Pages** are Django templates with htmx for partial updates (lists, live view,
  forms). Plain scripts only where the browser does real work: today's `app.js`
  for scanning (moved over with its jsdom test), the scratchcard, and the KaTeX
  preview when writing questions. No front-end build step.
- **Database: SQLite** (WAL mode) in one file, backed up nightly. PostgreSQL is a
  settings change if the server's owners prefer it.
- **Data model** (tables): Course, Student (Canvas user id, name, login, section),
  Team, GradebookColumn (Canvas assignment id, name, points), Question, Option,
  Rat (title, date, weighting, iRAT and tRAT Canvas columns, tRAT state),
  RatQuestion, SheetBuild (layout, PDF), IratSheet (sheet id, student, seed,
  permutations), Scan, Answer, TeamLink (hashed token), Scratch, Export (what was
  sent to Canvas). Scores are computed from answers, scratches, keys and the
  weighting, never stored as truth.
- **Scratch check**: one transaction per scratch with a unique constraint on
  (team, RAT, question, attempt); the phone sends the row state it last saw.
- **Live updates by polling** every few seconds, as the spec asks.
- **PDF builds** run pdflatex in a background thread; the page shows progress.
- **Login**: Django accounts. The lecturer is an admin and creates TA accounts;
  a TA signs in once per phone (session for the semester). Feide can be added
  later through OIDC without changing the data.
- **Canvas**: by CSV, through `yarats/canvas.py`. The lecturer uploads the group
  roster export (students, teams) and the gradebook export (columns), links each
  RAT to its *Individual* and *Team* columns, and downloads one file with both
  for Grades > Import.

## Running it on campus

- **Ask IT for a small VM on the campus server network** with a DNS name (for
  example `yarats.<dept>.ntnu.no`), reachable from eduroam on port 443, and an
  HTTPS certificate (NTNU issues them, or Let's Encrypt if the name is public).
- **Not a laptop or mini-PC on eduroam Wi-Fi.** Eduroam keeps Wi-Fi devices from
  reaching each other, which is why phones couldn't reach the Mac during the
  tests. A server on the wired campus network is reachable from eduroam.
- **HTTPS is required**: staff passwords and session cookies travel over Wi-Fi.
- **One Docker Compose setup**: Caddy (HTTPS, reverse proxy) and the Django app
  (gunicorn) in an image with Python, OpenCV and a TeX Live subset; the SQLite
  file and scan photos on a volume; a nightly backup of the database file to
  another disk. Updating is `git pull && docker compose up -d --build`.
- Off campus it is reachable only through NTNU's VPN, unless IT makes it public.

## Plan

The current FastAPI prototype keeps working for class pilots until the Django
TA app does the same (end of phase 3); then `yarats/web/` is removed.

| # | Phase | Contents | Done when |
| --- | --- | --- | --- |
| 0 | Server | Ask IT for the VM, DNS name, certificate and eduroam access; deploy a Django skeleton with login and the admin | You log in to the admin from a phone on eduroam |
| 1 | Course data | Upload the Canvas group roster (students, teams) and gradebook export (columns); edit everything in the admin, with history | The real class and teams are in the site |
| 2 | RATs and sheets | Import RAT files (`yarats/rat-v1`); build the PDF in the site; answer keys stored in the database | Sheets for next week are printed from the site |
| 3 | TA app | Dashboard (`docs/ta-app-ux-plan.md`), scan, sheet list, enter by hand; `app.js` and its jsdom test moved over; photo queue for a poor network | A TA scans a whole class on the site; the prototype is retired |
| 4 | Grades to Canvas | Results page for the lecturer; the Canvas file with the iRAT column; what changed since the last export | iRAT grades for a real RAT are imported in Canvas — **the iRAT loop is complete** |
| 5 | Authoring | Question bank and RAT editor with live math preview | A RAT is written in the site, without a JSON file |
| 6 | tRAT | Team sheets with QR links; scratchcard with the server check; open/close and live view; void a scratch; TA entry for a locked-out team | 20 simulated teams scratch at once, each scratch under 0.5 s, never two first attempts |
| 7 | Hardening | Rate limiting on the public card, restore drill, data retention, privacy review; Feide if wanted | The NFR checklist is ticked |

Phases 5 and 6 can swap: the tRAT first if paper scratchcards cost more each
week than writing JSON.

## Open questions

- **Server**: which group at NTNU IT gives a VM on the server network with a DNS
  name and eduroam access? Phase 0 depends on it; ask early.
- **Weighting**: the gradebook already has separate *Individual Quiz* and *Team
  Quiz* columns. Should the 70/30 weighting live in Canvas (assignment group
  weights), with YARATS exporting only the two columns? That is simpler and
  matches the current gradebook; the spec's weighted-total column would then go.
- **tRAT points in Canvas**: the Team Quiz columns are 100 points. Is a tRAT score
  of 7/10 entered as 70, like the iRAT?
- **Usernames on sheets**: with a Canvas roster the sheet prints the login name
  (`Username abcdef`). Is that what students should see, or the student number,
  which is not in the Canvas exports?
