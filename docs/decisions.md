# Decisions and why

The choices that shaped YARATS, with their reasons. What the site does:
[website.md](website.md); what may come: [roadmap.md](roadmap.md). The old plan files are
in git history before 2026-12-17.

## Stack

- **Python with FastAPI, server-rendered Jinja pages, SQLite, one process** (2026-11-17,
  reviewed 2026-11-30). The reader (OpenCV) and the sheets (LaTeX) are Python and
  calibrated; one language suits one maintainer. ~100 students and one RAT a week need
  nothing that scales. SQLite with one writer also makes the tRAT's scratch check simple.
- **Not chosen**: Django (a rewrite of a working web layer for accounts and an admin
  that are small here); Rust (rewrite the reader and sheets, no speed needed); a
  Node/TypeScript back end with Python as a scanning service (two runtimes).
- **Front end: plain JS modules, no build step** (2026-11-21). Only the review screen
  (`desk.js`), the editor (`editor.js`) and the scratchcard (`scratch.js`) do real work
  in the browser; jsdom tests them. If the editor's state gets unmanageable, those
  screens alone can move to Svelte, built to static files. htmx was planned, not needed.
- **Flat `yarats/web/` modules**: routers import services and `views.py`, never each
  other; the library `yarats/` never imports `yarats/web/`, so it works without a server.
- **A RAT is one JSON document** (`rat-v1`, in `rats.data`), not question and option
  tables. Everything that builds, grades and scans already read that format. Tables
  only if a question bank comes.
- **pypdfium2** for PDF pages (PyMuPDF is AGPL); **KaTeX vendored** (no CDN on a campus
  server).
- **No generic change-log hook or sqladmin**: each sheet's answers and each RAT's text
  and scoring have their own change log, and `store.py` writes everything else to
  `audit`. Every write goes through `store.py`.

## Accounts

- **Accounts in the app, e-mail and password (argon2)**, roles per course (admin, TA);
  site admins create courses. Feide was not needed to start; OIDC can be added to
  `auth.py` without changing the tables.
- **Staff added by one-time password links**, so the site sends no e-mail.
- **A password link is worth no more than its maker's role** (2026-12-22, after a security
  audit). A course's admin makes links only for TAs on courses they run, and the link is
  checked again when it is used. Otherwise an admin could make a link for a new TA, keep it,
  and take over the account once it had gained another course. The price: a site admin has to
  help another admin, or a TA on two courses, who forgets the password.
- **Limits must not lock out the class** (2026-12-22). A campus shares one address, and anyone
  can type a colleague's e-mail. So wrong passwords are counted per e-mail and address
  together; a crowded address refuses only wrong passwords, and a right team code always works.

## Canvas

- **CSV, not the API or LTI** (2026-11-17). The API needs a developer key or LTI
  registration from NTNU's Canvas administrators; upload and download need nobody's
  approval. `canvas.py` keeps it in one module, so an API version could replace it.
- **Scores go to Canvas by hand** (2026-12-05): the scores CSV is downloaded from the
  site and imported under Grades > Import. No gradebook upload or Canvas link in the
  site.
- **Matched on the Canvas user id, never names.** The sheet shows name and team only:
  no student number or username.

## Scoring

- **Totals in YARATS** (2026-12-02, replacing "weighting in Canvas" from 2026-11-17):
  a RAT's total is iRAT and tRAT weighted per course (30 % tRAT by default), and a
  student's total the average of their RATs, or of their best n (a course setting).
- **Scores are computed, never stored**, from answers, scratches and keys. A rule change
  (best n, weighting) is a change in `results.py` only.
- **A sheet that never came in gets 0** on the iRAT and the tRAT (*Give 0*, 2026-12-02;
  Absent and Sheet missing were merged). Every RAT counts; a tRAT score can be set by
  hand per student.
- **A cancelled tRAT** counts the student's iRAT score for it.
- **Adjusting a question after the RAT** (2026-11-26): accept more options, change the
  key, or *doesn't count*, which leaves it out of the maximum (not a free point for
  everyone). A reason is required and logged. Scores entered by hand stay as given.

## The paper sheet and scanning

- **Scanned PDFs from the campus printers, at a PC** (2026-11-21), instead of phone
  photos: a printer feeds a whole stack in a minute or two.
- **Scan at 300 dpi greyscale.** Black-and-white erases faint marks; colour made faint
  pencil lighter on the testbed. Thresholds are calibrated on real printer scans
  (`tests/scans/`, 2026-11-27).
- **Only a row with exactly one clear mark is scored automatically**; every other row
  goes to a TA with a reason. The scanner never scores a blank on its own.
- **Clean sheets are finished when read**; scan images are kept until the RAT is
  closed, then deleted.
- **Questions and options shuffled per student**, so the editor has no order to set and
  questions can't be moved. At most one image per question, as wide as the column.
- **A RAT may run over one A4 sheet**; only the first page is scanned.
- **A question is never split over two columns** (2026-12-22): one that is split is harder to
  read during a test. So one taller than a whole column stops the build, which would
  otherwise cut off its end without a word.
- **Each sheet's QR holds its answer key** (2026-12-15), so scanned sheets can be scored
  without the database (`recovery/`). Encrypted with a public key since 2026-12-17: a
  secret key that can be lost would lose the recovery it is for, and a student able to
  decode it during the test could as well photograph the questions. It hides the
  answers from a glance and a phone's camera, no more.

## Writing RATs

- **An editor in the site, plus Markdown import and export** (2026-11-26/27), with its
  own syntax (`ratmd.py`); uploading RAT JSON files left the site (command line and
  tests only).
- **Text is plain with math**: `$…$`, `**bold**`, `*italic*`, `` `code` ``; not WYSIWYG.
  Live KaTeX preview, and a sample sheet built with the real LaTeX, since the two don't
  agree on everything.
- **Formulas take only an allowlist of commands** (2026-12-06, `math_commands.py`):
  pdflatex would otherwise `\input` any file the server can read.

## The tRAT

- **Questions on paper, scratching on a phone** (2026-12-01): one team sheet with a QR
  code per team and RAT; the token is the credential, only valid while the tRAT is open.
- **Any phone with the link can scratch**; the server decides every scratch in one
  transaction, refuses a stale one and shows each phone the others'. A dead phone costs
  nothing.
- **Only the first scratch earns the point**, as on the paper cards.
- **No team change per RAT**: a student who sat with another team gets a tRAT score set
  by hand. No scratching for a team by a TA; voiding a mis-tap is allowed.
- **Every team done** (2026-12-20): the live view marks done teams and says when every
  team is; closing then is opt-in per RAT (*when every team is done*), off by default,
  since an absent team would keep it open and a closed tRAT stops a TA letting a team
  scratch again after a void. No e-mail or push: the TA has the live view open in class.
- **A message to every team** (2026-12-20): one line from the live view to every team's
  phone, carried by the poll the phones make anyway (part of the card's version), so it
  costs no extra requests. One message per RAT, replaced or cleared, not a chat: no
  per-team messages and nothing from the teams back. It stays after the tRAT closes, so
  "hand in your sheets" still shows. Kept with the RAT and logged like other settings.
- **Load** (2026-12-14, the campus VM, 2 vCPUs): a class of 15–20 teams is well within
  it; one Python process is the limit, and a burst of 60 scratches at the same instant
  takes 1–3 s. Numbers in [deploy.md](deploy.md).

## Results

- **iRAT only, English only**, blanks left out of the shares, two flags (easy > 90 %,
  hard < 50 %), no present mode (decided with the course's lecturer, 2026-12-14).
- **One source of numbers** (`yarats/stats.py`); exports run in the request, not as a
  background job. Flags stay on the staff page and data, never on slides or handouts.
- **No names in exports for the class**; the item matrix is a staff-only CSV.
- **Archiving keeps a snapshot of the counts** (no names), so results survive.

## Courses and data

- **A course ends archived** (RATs kept for copying, students' data deleted) **or
  deleted**, 24 hours after asking. Accounts stay.
- **A closed RAT is final** (2026-12-22): its images are gone, so nobody could check a
  changed answer. Answers, marks and tRAT scores are refused after closing, and there is no
  reopening. Adjusting a question's scoring stays, for a wrong key found late: it treats the
  whole class alike and needs a reason.
- **A roster can't rename another course's students** (2026-12-22): students are shared by
  their Canvas id, so the name and login stay while someone is on another course.
- **One course can't take the server from the rest** (2026-12-22): requests, imports, drafts,
  images, scans and builds have limits far above what a class needs, and builds and uploads
  take turns. The numbers are beside the code that uses them (`yarats/web/limits.py` names
  the places).
- **Deleting a RAT with built sheets waits a day**, and once its PDF was downloaded,
  asks for its number to be typed (2026-12-15).
- **Migrations collapsed into `0013_initial`** (2026-12-06), before any real data;
  never again.
