# Architecture: options and plan

Written 2026-11-16. Covers how to grow YARATS from today's prototype (build
sheets from files, scan one RAT, SQLite) into the full system in the
specification: authoring, several RATs, staff login, online tRAT scratchcard,
Canvas.

## What the architecture has to carry

| From the spec | Consequence |
| --- | --- |
| About 100 students, 15–20 teams, one RAT a week | Tiny load. One server is plenty; nothing needs to scale out. |
| Sheets are LaTeX PDFs; the reader is Python + OpenCV, calibrated and pinned by tests | The server needs Python, TeX and OpenCV. Rewriting either in another language throws away tested work. |
| Scratchcard: the server decides every scratch, under 0.5 s, key never in the browser (FR19, NFR7, NFR8) | One authoritative server process with a transactional database. |
| Scanning tolerates a poor network and syncs later (NFR5) | The phone must be able to queue photos. |
| Staff log in through the institution; student data stays in the EU; photos deleted on confirm (NFR3, NFR4) | Hosting under the university's control; little or no third-party processing. |
| Staff can change anything, every change logged, everything reproducible (FR16, NFR6) | A relational model with a change log; scores computed from stored responses, never stored as truth. |
| Maintained by one person | Few moving parts, one language, one deployment. |

## Options

### A. Modular monolith (recommended)

One Python web application (FastAPI) with clear internal modules, one database,
server-rendered pages with small scripts, deployed as one container.

- For: reuses everything that exists; one thing to deploy, back up and debug;
  the scratch check is a plain database transaction; fits the load many times over.
- Against: reading needs the server, so offline scanning means queueing photos
  on the phone; the admin pages are plainer than a single-page app would be.

### B. Single-page app + API

A React or Vue front end talking to a JSON API (the same Python back end).

- For: richest authoring and live-view experience; a clean API others could use.
- Against: a second codebase and build chain (TypeScript, bundler, state
  management) for one maintainer; every screen is built twice (API + UI); no
  requirement needs it. The scan screen and the scratchcard are small enough
  for plain scripts.

### C. Reading on the phone

OpenCV compiled to WebAssembly reads the sheet in the browser; only the answers
are uploaded.

- For: works fully offline; photos never leave the phone.
- Against: the reader would be rewritten in JavaScript and re-calibrated, and the
  golden and real-photo tests would no longer cover what runs; results would vary
  with the phone; a 8–10 MB download on every TA phone; the TA still needs the
  server to confirm. A photo queue gives the offline tolerance at a fraction of
  the cost.

### D. Managed back end (Supabase, Firebase) + cloud functions

- For: login, database and realtime updates come ready-made.
- Against: pdflatex and OpenCV fit badly in functions (size and start-up time);
  student data at a third party needs a data processing agreement and EU
  placement; the scratch rules would live in database policies and functions,
  which are harder to test than Python; lock-in.

### E. Separate services (scanner, sheet builder, scratchcard, Canvas sync)

- For: parts scale and deploy on their own.
- Against: nothing here needs to scale; it multiplies deployment, monitoring and
  failure modes. The same separation is achieved with modules inside one process.

### Comparison

| | A monolith | B SPA + API | C phone reading | D managed | E services |
| --- | --- | --- | --- | --- | --- |
| Reuses today's code and tests | all | back end | little | some | all |
| Work to reach the full spec | least | most front-end work | reader rewrite | medium | most operations work |
| Operations for one person | simple | simple + build chain | simple | vendor consoles | heavy |
| Offline scanning | photo queue | photo queue | full | photo queue | photo queue |
| GDPR / EU hosting | own server | own server | own server | third party | own server |
| Scratch correctness | DB transaction | DB transaction | n/a | policies + functions | cross-service |

## Decision: A, the modular monolith

With these choices inside it:

- **Database: SQLAlchemy 2 + Alembic migrations, SQLite (WAL) by default.**
  SQLite handles 20 teams scratching at once without effort and is one file to
  back up. Going through SQLAlchemy makes PostgreSQL a configuration change if
  the hosting prefers it. The hand-written migrations in `web/store.py` are
  replaced.
- **The database becomes the source of truth.** RAT files (`yarats/rat-v1`),
  rosters and answer keys (`yarats/key-v1`) stay as import, export and test
  formats. The answer key of a build is stored in the database, so a scan can
  never be read against the wrong key.
- **Pages: server-rendered (Jinja) with htmx for partial updates** (lists,
  live view, forms). Plain scripts only where the browser must do real work:
  the scan screen, the scratchcard, the KaTeX preview. No bundler.
- **Live updates by polling** every few seconds (the spec asks for no more).
  Server-sent events can replace it later without changing the structure.
- **Scratch check:** one transaction per scratch with a unique constraint on
  (team, RAT, question, attempt number); the request carries the row state the
  phone last saw. Two phones can then never both make attempt 1.
- **Offline-tolerant scanning:** the scan screen stores photos in the browser
  (IndexedDB) when the upload fails and sends them when the network returns.
  Reading and confirming happen once they arrive.
- **PDF building** runs pdflatex in a worker thread; the page shows progress
  and the finished PDF is downloaded from the app. No job queue service.
- **Login:** staff through the institution (Canvas LTI 1.3 launch, or OIDC such
  as Feide), with roles lecturer and TA. Teams use only the per-RAT QR link.
  The access-code link stays for local development.
- **Deployment:** one Docker image (Python, a TeX Live subset, OpenCV) on a
  university-hosted server in the EU, behind a reverse proxy with HTTPS
  (Caddy). Nightly backup of the database file. Scan photos live on local disk
  and are deleted on confirm, as now.

### Modules

```
yarats/
  core/      domain without I/O: questions, RATs, sheets (π, σ), sheet ids, grading, scoring rules
  sheets/    LaTeX: text -> LaTeX, iRAT and tRAT sheet PDFs, layout
  scan/      the reader (as now)
  db/        SQLAlchemy models, migrations, queries, change log
  canvas/    roster import, grade push, what changed since the last push
  web/
    staff/   lecturer: question bank, RATs, teams, build sheets, results, approve and publish
    ta/      dashboard, scan, sheets, enter by hand   (docs/ta-app-ux-plan.md)
    trat/    public scratchcard + lecturer live view
    auth/    institution login, roles, team links
```

Rules that keep it a *modular* monolith: `core` imports nothing from the other
packages; `scan` and `sheets` know nothing about the database or the web;
only `db` talks to the database; the public `trat` routes never import staff
code and never return a key.

### Data model (tables)

course, staff_user (role), student, team, question, option, rat,
rat_question (iRAT and tRAT lists), irat_sheet (student, seed, π, σ, layout),
scan, answer, team_link (hashed token), scratch, canvas_push, change_log.
Scores are computed from answers, scratches, keys and the weighting; only the
approval state and what was pushed to Canvas are stored.

## Plan

Each phase ends with something usable in class. The reader, the sheet design
and their tests are not touched.

| # | Phase | Contents | Done when |
| --- | --- | --- | --- |
| 1 | Foundation | `db/` with the model above; import of RAT files and rosters; several RATs with one active; sheet building from the app with the key stored in the database; move today's scan tables over; Docker image; first deployment with HTTPS | A RAT is imported, built, printed and scanned on the hosted server |
| 2 | TA app | Dashboard and sheet list from the UX plan; photo queue for poor network; continuous capture | A TA scans a full class from the dashboard, including through a network drop |
| 3 | Login and roles | Institution login, lecturer and TA roles, change log with who | Staff sign in with their own account; the access code is off in production |
| 4 | Lecturer app | Question bank and RAT authoring with live math preview; teams; results per student, team and question; void a question or change a key with recompute; CSV | A RAT is authored, printed and graded without touching a file |
| 5 | tRAT | Team sheets with QR links; scratchcard; server-side check; lecturer open/close and live view; void a scratch; TA entry for a locked-out team; cancel a tRAT | A class of 20 simulated teams scratches at once, every scratch under 0.5 s, no double first attempt |
| 6 | Canvas | Roster and groups import; push iRAT, tRAT and weighted total after approval; show changes since the last push | Grades for one RAT appear in a Canvas test course |
| 7 | Hardening | Rate limiting on public routes, backup and restore drill, data retention, load test, privacy review | Restore from backup works; checklist for NFR1–NFR8 is ticked |

Phases 5 and 6 are independent of each other and of phase 4's results pages, so
their order can follow the semester: the tRAT first if scratchcards are the
bigger weekly cost, Canvas first if grade entry is.

## To decide before phase 1

- **Hosting:** which university server or service can run a Docker container
  with a public HTTPS address (needed for phones and for Canvas)?
- **Login:** is a Canvas LTI 1.3 developer key obtainable, or is OIDC (Feide)
  the realistic route? Phase 3 depends on it.
- **Canvas API access:** who issues the token or developer key for roster and
  grade access? Ask early; this usually takes the longest.

## Note on the specification

The specification still describes the "Needs manual review" bubble (sections
6, 10, 12, 13). It was removed in layout v2: a changed answer always reaches
the TA as a row with two marks. Those sections should be updated.
