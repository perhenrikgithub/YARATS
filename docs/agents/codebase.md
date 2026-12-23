> **For AI coding agents, not for people.** Context for an AI agent changing YARATS:
> the map of the code, its data, the rules it relies on and the traps found the hard
> way. Terse and complete rather than readable. People: README.md and docs/*.md.

# The codebase

Read AGENTS.md first (rules, commands). This file is the map. When it disagrees with
the code, the code wins: fix this file in the same change.

## The domain, in the words the code uses

| Word | Meaning |
|---|---|
| RAT | Readiness Assurance Test (team-based learning): a short multiple-choice test at the start of a module. Two parts: |
| iRAT | individual RAT on paper: each student a personal sheet (questions and options shuffled per student), bubbles filled in pen, scanned afterwards |
| tRAT | team RAT: the same (or other) questions, per team, scratched on a phone (the "scratchcard"): the first scratch per question gives the point. Optional per RAT (`rats.has_trat`) |
| question `where` | "both", "irat" (iRAT only) or "trat" (tRAT only); the RAT file keeps two lists, `rat.irat.questions` and `rat.trat.questions` (null = the iRAT's) |
| course | one course in one semester: id is a slug, `ttm4100-2027v` |
| roles | per course: `admin` (course responsible: writes RATs, adds staff) or `ta`; a user with `site_admin` is admin everywhere and creates courses |
| roster | students and teams, uploaded as Canvas's group CSV (`canvas.py`) |
| sheet | one printed iRAT sheet: a sheet id (`sheet_ids.py`: 8 Crockford base32 + check char), a student, a seed, the order of questions and options. Its QR: `Y2:<id>.<blob>` since 2026-12-15 (the blob: the sheet's answer key, encrypted with a public key, `qrkey.py`: obscured, not secret), `Y1:<id>` before |
| recovery | `recovery/recover.py` scores scanned iRAT sheets from their QR's answer keys alone (no database, no key). Sheets built 2026-12-15 to -17 used a site's secret key (`data/qr_keys.json`, `qrkey.Keyring`): read with `--keys`; nothing makes or uses one now |
| answer key | every sheet's orders (`key.py`, table `sheets`): what decodes a scan. Written when sheets are built; replaced only while no sheet has answers |
| layout | the scan block's geometry, read from the `.sty` (`layout.py`); versioned (`v1`, `v2`), recorded in the key |
| scan, page, upload | an uploaded PDF (`uploads`) has pages (`pages`); a page that is a sheet front becomes a `scans` row and `answers` |
| flagged / review | a row the reader isn't sure of goes to a TA (`answers.auto = "review"`, `reason`); the review screen is `desk.js` |
| confirmed | a sheet is finished: clean or blank as read, or accepted by a TA |
| no sheet | a student without a scanned sheet, given 0 ("absent") or a score by hand (`no_sheet`) |
| RAT states | `draft` (editing) → `printed` (sheets built: the questions are locked, only typos and scoring change) → `closed` (scores final, images deleted) → `archived` (course archived: questions only, and the counts per option kept in `rats.results`) |
| team sheet | per team: the tRAT's questions with that team's option order, a QR code with the team's link (`/t/<token>`) and a short code to type at `/t`; plus question-only copies (`extra_sheets`: ceil(n/2) − 1) |
| live view | `/rats/<id>/trat`: every team's card, polled every 3 s |
| scores | computed, never stored (except hand-set ones): `results.py`; downloaded as CSV for Canvas (`/courses/<id>/scores.csv`), uploaded by hand |

## How a RAT goes through the site (and where the code is)

1. **Write**: *New RAT* (`editor.py` → `ratdoc.create_draft`), the editor (`static/editor.js`,
   autosaves `PUT /api/rats/<id>` → `ratdoc.apply`, which returns `problems`), or import
   Markdown (`mdfiles.py`, `ratmd.py`; Frank's `.txt` via `legacy.py`), or copy another
   course's RAT. *Preview sheet* → `builds.preview` (one sample iRAT sheet and, with a tRAT,
   a sample team sheet; pdflatex at once, normal priority).
2. **Finalise**: `POST /rats/<id>/build` (`admin.py`) → `builds.start`: a thread plans
   each active student's sheet (`build_sheets.plan_sheet`), team cards
   (`trat.plan_card`), renders LaTeX (`document_parts` / `trat.cards_parts`), runs
   pdflatex under `nice`, stores the key (`rats.import_key`) and team sheets. State
   `printed`. While pdflatex runs, `Builds.progress` counts the sheets done (a
   `\typeout` line after each sheet, `build_sheets.SHEET_DONE`), shown on the RAT page.
3. **Print**: download (`downloads` row). The RAT page's timeline: `workflow.py`.
4. **Class**: the iRAT on paper. The tRAT: a TA opens it (`tratpages.py`), teams scratch
   (`scratch.py` + `static/scratch.js` → `trat.Trat.scratch` → `Store.scratch`), the
   live view watches (done teams marked, `Card.done`), an optional timer (`trat.timer`,
   lazy auto-close in `expire`), optional closing once every team is done
   (`close_if_all_done`, after a right scratch and on the live view's poll), a
   message to every phone (`rats.trat_message`, carried in the card and its version),
   a TA closes or cancels it.
5. **Scan**: upload PDFs on the course or RAT page → `uploads.Uploads.add` → one
   worker thread reads page by page (`scan/pdf.py` → `scan/read.py`) → `take`.
6. **Review**: `/review/<sheet id>` (`pages.py`, `api.py`, `static/desk.js`); sheet
   states and sections: `sheets.py`, `status.py`.
7. **Scores**: `results.py` (iRAT, tRAT, weighted total, best n), `scores.py` (table,
   CSV). Scoring adjustments after the fact: `ratdoc.rescore` (`accepted` options, a
   question that doesn't count). How the class answered each question: `/rats/<id>/results`
   (`statpages.py`, `web/stats.py` → `yarats/stats.py`), exported for the class by
   `yarats/report` (PowerPoint, Beamer, PNG, CSV/JSON; docs/website.md, *Question results*).
8. **Close**: images and uploads deleted (`media.py`). (Deleting a RAT instead: only
   while nothing is scanned, marked or scratched, a day after asking; after a download
   the admin types "RAT 4"; `courses.delete_rat_later`, `editor.py`.) End of semester: the course is
   archived or deleted a day after asking (`courses.py`, a timer every 10 min);
   archiving first keeps each RAT's question results (`stats.snapshot`, no names).

## Processes, threads, time

- **One process** (uvicorn, `yarats-web serve`). Sync route functions run in
  Starlette's thread pool. Background threads: the upload worker (`yarats-uploads`,
  one queue), one thread per build, the course-ending timer. No task queue, no Redis.
- **SQLite in WAL mode**, one file. `Store` has one write lock; reads are concurrent.
  Every write is a short transaction. Fine for hundreds of users (measured: 300
  phones, ~120 requests/s, median 4 ms).
- **The GIL is the limit, not the CPU**: Python work in any thread (reading a scan,
  rendering the live view's 75 cards: 60 ms) delays every request a little. Measured
  effects and numbers: `docs/deploy.md`, *Load tests* (load tests 2026-12-05/06 on a laptop,
  2026-12-14 on the server: one core is the ceiling there). The phones' polls send their
  card's version and get "same" when nothing changed (`Trat.version`); keep that path
  free of RAT parsing and card building. pdflatex is a separate process (nice 10).
- **Times** are stored as UTC ISO strings (`db.now()`); templates show local time with
  the `localtime` filter, i.e. the server's time zone (`TZ` in compose.yaml).
- **Restart-safe**: uploads marked "reading" resume from their page; a build cut off by
  a restart is marked failed at start-up (`Store.fail_unfinished_builds`), and the admin
  builds again; the tRAT timer is computed from `trat_opened_at`, so nothing is lost.

## The data folder (`--data`, `/data` in Docker)

```
yarats.db (+ -wal, -shm)   everything structured (schema: yarats/web/db.py docstring)
secret_key                 signs session cookies (losing it signs everyone out, nothing else)
qr_keys.json               only on a site that built sheets 2026-12-15 to -17: the secret keys of their
                           QRs (qrkey.Keyring); backed up if there; never made now
uploads/<id>.pdf           uploaded scans (deleted when the RAT closes)
scans/                     page images, overlays, row crops (media.py; deleted on close)
images/<rat id>/           question images (<16 hex>.png|jpg)
builds/<build id>/         sheets.tex, sheets.pdf, log; builds/preview/ (editor's samples)
tmp/                       roster previews (roster-<owner>-<token>.json, one per admin and course, deleted after an hour); TMPDIR for uploads in Docker
backup_status.json         the last backup's result (backup.py), shown on /help/site
```

## Modules

The library (`yarats/`, no web, no database):

| Module | Does |
|---|---|
| `ratfile.py` | RAT files (`yarats/rat-v1` JSON): `Rat`, `Question`, `Option`; `merged_order` and `where_of` for iRAT/tRAT lists; rosters |
| `ratmd.py` | the Markdown format: parse to the editor's shape, write back; the template |
| `legacy.py` | Frank's old `.txt` format → Markdown |
| `latex_text.py` | text → LaTeX: escape outside math; math checked against `math_commands.py` (`bad_math`), else printed as text; `plain()` for raw values |
| `csv_cells.py` | `csv_cell`: a cell a spreadsheet would run gets a `'`; every CSV written goes through it |
| `math_commands.py` | generated by `tools/math_commands.py` from the bundled KaTeX; don't edit by hand |
| `build_sheets.py` | plan a sheet (seeded shuffles), render LaTeX, `compile_pdf` (pdflatex `-no-shell-escape`; `background=True` = nice) |
| `key.py` | the answer key format (`yarats/key-v1`): `KeySheet.decode` printed letter → option |
| `layout.py` | the scan block geometry parsed from `yarats-irat.sty` + `LEGACY` older layouts |
| `sheet_ids.py` | ids with a check character; `display()` with dashes; `normalise()` forgives typing and takes a QR's text (Y1 or Y2); `parse_qr` splits off a Y2 blob |
| `qrkey.py` | the QR's answer key ("Y2"): `Record` (course, RAT, login, per row: question, option order, points) packed to bits, sealed with AES-GCM under `PUBLIC_KEY` (public on purpose; nonce from the sheet id, 8-byte tag) (`seal`/`open_blob`), base32; `Keyring`: the old per-site keys, read only; `qr_modules`/`tikz_path`: the QR made with OpenCV, drawn by LaTeX |
| `grading.py` | answers → points, with adjustments (`accepted`, `counts`) |
| `trat.py` | team cards (`plan_card`), card grading (first scratch), team sheet LaTeX (`render_card`, `cards_parts`) |
| `canvas.py` | Canvas CSVs in (gradebook, groups) and out; the import is untested against real Canvas (roadmap: Before the first real class) |
| `stats.py` | how the class answered each iRAT question: `tally` (counts per option id), `question_stats` (shares of those who answered, whole percents; `FLAGS`: easy > 90 %, hard < 50 %, with their hover text) |
| `report/` | the results as files (no names ever): `model` (Options, Report, pick), `tables` (CSV, JSON), `latex` (Beamer deck and handout, a pgfplots chart per question, the sources zip; `latex/yarats-results.sty`), `images` (PNG via pypdfium2), `powerpoint` (python-pptx, native charts; formulas as LaTeX pictures) |
| `scan/` | the reader: `fit` (4 ArUco markers → homography → flat, evened image), `measure` (bubble darkness vs the sheet's empty level), `rules` (thresholds, row classification, review reasons), `read`, `pdf` (one outcome per page), `images` (overlay, crops), `calibrate` (report on tests/scans) |

Beside the package, `recovery/recover.py` (guide: `recovery/README.md`): scores from scans
alone, no database, no key (`--out scores.csv scans/`): CSV of scores and answers, and the pages
to do by hand. A script, not a module, so that it runs from a plain clone (it puts the
repository's root on `sys.path`); the Dockerfile copies it into the image; tests load it
by path (`tests/test_qr_recovery.py`).

The site (`yarats/web/`):

| Module | Does |
|---|---|
| `app.py` | `create_app(data)`: services into `Context`, middleware (sessions, no-store pages), error pages, routers |
| `__main__.py` | `yarats-web serve | adduser | backup | restore` |
| `context.py` | `Context` (on `app.state.yarats`): services + lookups that check access (`c.course`, `c.rat_for`, ...); `not_closed` (409 for a hand change to a closed RAT) |
| `auth.py` | accounts, sign-in (argon2; async, at most `HASHING` checks at once, each attempt counted before its check), sessions (12 h from signing in; `users.session_gen` in the cookie: signing out or a new password ends every session of the user), roles, CSRF (`csrf_protect`), `same_origin` (a GET that notes something), password links (7 days; `may_set_password` says who may make one, checked again when it is used), throttles in 15 min: `BY_PAIR` (5 per e-mail and address), `BY_EMAIL` (50; not for a browser with the signed `KNOWN` cookie), `BY_ADDRESS` (30; past it a right password still works) |
| `limits.py` | the size of a request by path (`BodyLimit`, innermost middleware; the same numbers in `deploy/Caddyfile`), `disk_full`; its docstring says where the other limits are |
| `db.py` | models (the schema, documented table by table in the docstring), engine, migrations runner; `DEV_HEAD`/`SQUASHED`: a database from development at 0012 is stamped 0013 (`0013_initial` is every table), older ones are refused |
| `store.py` | all SQL; writes logged (`changes`, `rat_changes`, `audit`); `scratch()` decides scratches |
| `rats.py` | RATs from the DB with key and sheets (`RatView`), fresh every call (no cache) |
| `ratdoc.py` | stored document ↔ the editor's shape; `problems`; drafts, copies; rescoring |
| `sheets.py`, `status.py` | each sheet's state, section and score for the pages |
| `workflow.py` | the RAT's timeline (steps) and status badge |
| `builds.py` | sheet builds and previews (threads, pdflatex; `RUNNING` at once, `COURSE_BUILDS` per course, `MAX_TEX`); `extra_sheets` |
| `uploads.py` | the upload worker (uploads take turns, `TURN` pages each; `MAX_PAGES`, `MAX_WAITING`); `take` turns a page into scans/answers; `assign` for unreadable pages |
| `trat.py` | the tRAT in the site: cards, scratching, timer/expire, students' tRAT scores |
| `results.py` | the scores table (weights, best n, readiness) |
| `stats.py` | a RAT's question results: live from finished sheets (`Sheets` rows' decoded `option`), or from the snapshot in `rats.results` once archived; `answer_matrix` (staff CSV) |
| `courses.py` | course icons, ending (archive/delete after a day), deleting a RAT with built sheets a day after asking (`delete_rat_later`, `keep_rat`, `run_due_rats`; a draft at once: `delete_rat`), the home page's cards, the new course's setup checklist (`setup`), `local_time`; roster previews (`pending_roster`, `sweep_rosters` on the same timer) |
| `media.py` | image files on disk |
| `backup.py` | snapshot (SQLite online backup), mirror, prune, status, restore |
| `views.py` | `page()`, `back()`, `flash()`/`take_flash()` (a message for the next page, in the session), `csv_download()` (every CSV the site gives: cells a spreadsheet would run get a `'`), `public_url()`, the home page |
| routes | `auth`, `pages` (home, course, uploads, RAT, review, help), `admin` (staff, roster, build, courses, accounts), `editor`, `mdfiles`, `scores`, `statpages` (question results, exports), `api` (desk.js), `tratpages` (staff tRAT), `scratch` (`/t`, no account) |

Front end (`yarats/web/static/`): plain JavaScript, no build step, no framework.
`desk.js` (review screen, keyboard), `editor.js` (RAT editor: state in a class,
renders with a tiny `h()` helper, KaTeX preview), `scratch.js` (the phone's card:
polls, scratches, timer), `app.css` (one stylesheet; `scratch.css` for the phone).
`favicon.svg` is the header's mark, redrawn to read at 16 px; `favicon.ico` (16, 32, 48)
and `apple-touch-icon.png` (180, square corners) are rendered from it, so change all three.
KaTeX 0.19.1 with mhchem and Font Awesome Free (solid) are vendored; update them with
`docs/agents/maintenance.md`. Templates: Jinja, `base.html` (staff), `scratch_base.html`
(phones), `help_base.html` (help articles); `_name.html` are partials; inline
`<script>` blocks exist, so a strict `script-src` CSP needs work first.

## Invariants (break one and real data breaks)

- A sheet id is unique across all RATs and courses; the QR says whose sheet it is.
- The answer key of printed sheets never changes once a sheet has answers or a team
  has scratched (`builds.start` refuses). Options have stable ids (`a`, `b`, ...), so
  fixing an option's text doesn't move answers.
- Printed layouts stay readable forever (`layout.LEGACY`).
- Scores are derived (iRAT from answers + key + adjustments; tRAT from scratches); only
  hand-set scores are stored. A scoring adjustment re-scores everything.
- A scratch: unique `(team_sheet_id, position, attempt)`; `seen` must equal the
  question's scratch count, else "stale" (two phones can't both make the first). Voided
  scratches stay, with who and why.
- Team link tokens and codes are stored only as hashes; the PDF holds the originals.
- A closed RAT changes by hand no more (`Context.not_closed` in every route that would); only
  `ratdoc.rescore` does.
- Every staff change is logged with the user (`audit`, `changes`, `rat_changes`).
- Students' data goes when a course ends (a day after asking); backups expire.

## Tests

`python -m pytest -q` (~90 s locally, ~2 min in Docker). 281 tests + 3 jsdom suites
(100+ assertions). What covers what:

| File | Covers |
|---|---|
| `test_basics.py` | to_latex, bad_math, plain, sheet ids, layout parsing, RAT files, building sheets |
| `test_row_rules.py` | the reader's row rules on synthetic bubbles |
| `test_pdf_scan.py` | build → fill in → render → read, a simulated stack of sheets in one PDF (`scan_sim.py` simulates a scanner: blur, noise, skew, rotation) |
| `test_printer_scans.py`, `test_golden.py` | **real** printer scans of 15 hand-filled sheets (4 pens incl. pencil; strong, faint, ticks, doubles, changed answers): each row must read as `tests/scans/expected.json` says; `golden.json` pins every reading. Instructions to remake: `tests/scans/INSTRUCTIONS.md` |
| `test_web_pdf.py` | uploading PDFs in the site, review, unreadable pages, duplicates |
| `test_editor.py` | the editor API, problems, previews (LaTeX errors mapped to questions), copies, rescoring, the allowlist end to end, deleting a RAT (a day later, kept, typed confirmation after a download) |
| `test_ratmd.py`, `test_legacy.py` | Markdown and legacy formats, import/export in the site |
| `test_trat*.py` | team sheets, scratching (races, stale, void), opening/closing, timer, scores |
| `test_stats.py`, `test_results.py` | question results: blanks left out, flags at their boundaries, the page's hover text, no names in exports, every export format, the snapshot kept on archiving |
| `test_auth.py`, `test_accounts.py`, `test_course_admin.py` | sign-in, CSRF, roles, 404 for outsiders, password links, staff, courses ending |
| `test_security.py` | sessions ending (sign-out, new password, 12 h), sign-in counted before its check and limited, GETs from other sites, CSV cells, roster previews swept, huge PDF pages |
| `test_limits.py` | request sizes, hostile text and files read in reasonable time, limits on imports, drafts, images, rosters, uploads and builds |
| `test_canvas.py`, `test_store.py` | Canvas CSVs; store details |
| `test_backup.py` | backup, mirror, prune, restore, /help/site |
| `test_qr_recovery.py` | the QR's record and its sealing (public key; old per-site keys with `--keys`), both QR formats and their sizes, 300 dpi scans scored without the database, the site's sheets |
| `test_js.py` | runs `tests/js/*.test.mjs` (jsdom) and checks the allowlist matches KaTeX; skipped without Node |

Helpers: `conftest.py` (`sign_in`, `filled_rat`, `built_class`), `scan_sim.py`,
`fake_scan.py` (fill and scan a site-built PDF), `demo.py` (a fictional class).
Tests make their own sites in `tmp_path` (`create_app(tmp_path / "data")`); copy
`site` fixtures from a neighbouring test file.

## Traps (each cost time once)

- `views.page(request, c, name, status=200, **values)`: `status` is the HTTP status.
  Pass a template value named `status` and the response breaks. Use another name.
- The iRAT sheet's QR is made in Python (`qrkey.qr_modules`, alphanumeric mode) and drawn
  by LaTeX as squares (`qrpath`); LaTeX's `qrcode` package (byte mode only) took 1.3 s a
  sheet at that size. The team sheets still use `qrcode` (a short link, ~0.1 s). A build
  is ~0.4 s per student (300 students: ~2 min on a laptop).
- A RAT with `delete_at` set works as before until the timer deletes it (every download,
  scans are read, the tRAT opens; its banner links the downloads); only build and *Back to
  draft* are refused. If anything of it was
  scanned, marked or scratched by then, the timer keeps it instead (and logs that).
- `recovery/recover.py` imports `yarats.*` absolutely, after putting the repository's
  root on `sys.path`: keep it importable without installing the package (path B of
  `recovery/README.md`), and lint it (`ruff check yarats recovery tests tools`).
- A Y2 QR's blob is case-sensitive base32: split it off (`parse_qr`) before anything
  upper-cases or `normalise`s the text. `scan.read.qr_text` gives the text as read.
- `qrkey.PUBLIC_KEY` and the nonce and tag rules are what every printed Y2 sheet is read
  with: never change them (a new scheme takes a new key number; 0 is the public key,
  1.. a site's old secret keys).
- TeX Live's `openin_any=p` does not stop reading absolute paths. The formula
  allowlist is the protection; never pass user text to LaTeX another way.
- `math_commands.py` is generated; after updating KaTeX run `tools/math_commands.py`
  and review new commands (DENY list in the tool).
- Behind Caddy every request comes from Caddy unless `FORWARDED_ALLOW_IPS` is set (it
  is, in compose.yaml): the rate limits count by address.
- Read-only containers: temp files go to `TMPDIR=/data/tmp`, `HOME=/tmp`, `TEXMFVAR`
  in /tmp. Files in a checkout may be mode 600: the Dockerfile `chmod`s `/app`.
- The editor's JSON may lack `has_trat` (older docs): it defaults to true in JS and Python.
- macOS limits a process to 256 open files: a load test with 300 phones needs `ulimit -n`.
- Load tests and screenshots: run the site on a scratch data folder and a free port
  (8011, 8012); the developer's own server may be on 8001 with real work in `data/`.
- "printed" means the sheets were built, not that paper exists (downloads say that).
- Migrations start at `0013_initial` (development's 0001-0012 were collapsed into it);
  the generator numbers on from the highest id, so an old development id never comes
  back. Don't collapse them again: production databases need the history from 0013.
- A message for the next page goes through `views.flash`, never the address (`?error=`):
  an address can come from anywhere, so a page would show words someone else chose.
- A GET that writes something (a download noted, a sheet held, `exported`) does it only
  when `auth.same_origin(request)`; a link on another site can still open the page.
- A regex over text a user wrote must be linear: no `\s*` beside another `\s*` or `.*?` that can
  rescan to the end for every start (`test_limits.py` times 100 KB of hostile text). A regex
  holds the GIL, so a slow one stops the whole site.
- A route's own size check comes too late: the form has been written to the disk by then. Put a
  new large upload in `limits.PATHS` and in the Caddyfile.
- `login` is `async` on purpose (waiting for an argon2 slot holds no thread); everything
  slow in it runs in `run_in_threadpool`. Don't make it a plain `def` again.
- The results' exports (`/rats/<id>/results/export`) run pdflatex inside the request (a few
  seconds, `nice`): fine for a lecturer now and then. Don't call them from anything the
  phones or the review screen wait on, and keep python-pptx imported inside the functions
  that use it (the site starts without loading it).
