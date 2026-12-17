# YARATS — Yet Another RAT System

Printable, scannable iRAT sheets; a website where TAs upload the stack scanned on
a printer and review what the reader wasn't sure of; the tRAT, scratched by each team
on a phone; and the scores, downloaded for Canvas.

**Looking after YARATS?** Start here:

- Running it on a server (Docker, backups, restoring): [docs/deploy.md](docs/deploy.md).
- Changing it or keeping it up to date, preferably with an AI coding agent:
  [Working on YARATS with an AI agent](#working-on-yarats-with-an-ai-agent) below.
- What the site's admins do: *Help → Keeping the site running*, in the site.

```
yarats/
  latex/yarats-irat.sty       sheet design (LaTeX); scan block geometry lives here
  latex/yarats-trat.sty       the tRAT's team sheet (LaTeX): questions, the team's QR code
  latex/yarats-results.sty    the look of the question results' slides and charts (LaTeX)
  yarats/ratfile.py           load + validate RAT files and rosters
  yarats/ratmd.py             RATs as Markdown: the syntax, read and written (help: /help/markdown)
  yarats/key.py               the answer key: what was printed on each sheet
  yarats/latex_text.py        question text -> LaTeX, keeping $...$ math
  yarats/sheet_ids.py         random sheet ids with a check character
  yarats/qrkey.py             each sheet's answer key in its QR code, encrypted; the recovery key
  yarats/layout.py            scan block geometry, read from the .sty (and older layouts)
  yarats/build_sheets.py      build sheets PDF + answer key
  yarats/scan/                reader for a scanned sheet (fit, measure, rules, read, pdf: a
                              scanned stack, images for the TA, calibrate: report on tests/scans)
  yarats/grading.py           printed letters -> canonical options -> points
  yarats/stats.py             how the class answered each iRAT question: shares, easy/hard flags
  yarats/report/              the question results as files for the class: PowerPoint (python-pptx),
                              Beamer slides and handout, pgfplots charts, PNG, CSV, JSON
  yarats/trat.py              the tRAT: a team's card (options shuffled per team), its
                              score (first scratch), the team sheets' LaTeX
  yarats/canvas.py            Canvas CSV files: gradebook and group exports in, grade upload out
  yarats/web/                 website (FastAPI). Routes: auth (accounts, roles per course),
                              pages (home, course, sheet list, review, help), admin (staff,
                              roster, building sheets, creating and ending courses), editor
                              (writing, copying and scoring RATs), mdfiles (Markdown import
                              and export), scores, statpages (a RAT's question results and
                              their exports), api, tratpages (the tRAT for the staff),
                              scratch (/t: the scratchcard on a team's phone, no account);
                              views (what they share). Services
                              (routes import these, never each other): ratdoc (a RAT's
                              document: the editor's shape, problems, copies, scoring),
                              results (scores across RATs), stats (question results, kept
                              when a course is archived), trat (team cards, scratches,
                              each student's tRAT score), courses (icons, ending after a
                              day, the home page's cards), builds (pdflatex in the
                              background), rats (the RATs and their keys), uploads (PDFs read
                              in the background), backup (database snapshots, a mirror of
                              the files, restoring), sheets, status, db (SQLAlchemy models) +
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
  docs/                       formats, sheet layout, scanning, plans; deploy.md (the server)
  docs/agents/                context for AI coding agents (not for reading): the codebase,
                              conventions, the feature workflow, maintenance, operations
  AGENTS.md, CLAUDE.md        what an AI agent reads first (CLAUDE.md just includes AGENTS.md)
  Dockerfile, compose.yaml    the site in Docker: the app, Caddy (HTTPS), hourly backups
  deploy/                     Caddyfile, env.example (settings), update.sh, constraints.txt
                              (pinned Python packages)
  recovery/                   recover.py: iRAT scores from scanned sheets without the site or its
                              database, and README.md: how to run it, on the server or off it
  tools/                      math_commands.py (the formula allowlist, from KaTeX),
                              screenshot.mjs (screenshots of a running site, headless Chrome),
                              loadtest_trat.py (simulated phones on a site's open tRAT)
```

## Quick start

Needs Python 3.10+ and a TeX installation with `pdflatex` (TeX Live or MacTeX).
PDFs are read and rendered with pypdfium2 (no poppler needed).

```
pip install -e ".[dev]"      # or just "." to build sheets, ".[web]" for the website
yarats-web adduser you@example.com --name "Your Name" --site-admin    # the first account
yarats-web                   # the site on http://localhost:8000/ (data in data/)
python -m pytest             # (the front-end tests need once: cd tests/js && npm install)
ruff check yarats recovery tests tools   # lint (no auto-formatting: aligned comments are kept)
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

## The tests

The test suite is what makes YARATS safe to change, by people and by agents alike.
`python -m pytest` runs all of it in about a minute and a half:

- **179 tests**, from text escaping to whole classes: build sheets for a roster, fill
  them in, "scan" them (`tests/scan_sim.py` adds blur, noise, skew and rotation), upload
  the PDF to the site, review, score, and download for Canvas.
- **Real scans.** 15 sheets filled in by hand with four pens (pencil too), with strong,
  faint and very faint marks, ticks, crosses, double answers and changed answers,
  scanned on a campus printer (`tests/scans/`). Every row must be read as it should
  be, and every reading is pinned (`golden.json`), so a change to the reader or to
  OpenCV that moves one mark is caught.
- **The front end** (the review screen, the RAT editor, the phone's scratchcard) runs
  in jsdom against a fake server: over a hundred assertions on rendering, the
  keyboard and scratching.
- **The site** through HTTP: sign-in, CSRF, who may see what (a TA on another course
  gets a 404), the editor, Markdown import and export, the tRAT with two phones racing
  for the same scratch, timers, backups and restoring.
- **Security**: formulas can't make LaTeX read server files; links and codes are
  hashed; rate limits.
- **The production image**: `docker build --target test -t yarats-test . && docker run
  --rm yarats-test` runs all of it inside the Docker image the server uses, with its
  TeX Live, OpenCV and Python.

Load tests (scripts not kept; numbers in [docs/trat-plan.md](docs/trat-plan.md)): 300
students in 75 teams scratching on their phones while a 300-sheet scan is read and
300 sheets are built, on a laptop: no request failed, median 4–10 ms, at most 450 MB.

## Working on YARATS with an AI agent

YARATS is written to be maintained by one person at a time, or by nobody for a while,
with an AI coding agent doing most of the work (Claude Code, OpenAI Codex, or any
agent that reads `AGENTS.md`). The repository carries what the agent needs:

- `AGENTS.md`: the rules (tests green before done, never weaken a test, branches, the
  schema, security, privacy) and where to read next;
- `docs/agents/`: a map of the code with its invariants and the traps found so far
  (`codebase.md`), the house style (`conventions.md`), and the step-by-step workflows
  below (`feature-workflow.md`, `maintenance.md`, `operations.md`);
- the tests above, a demo site with RATs at every stage (`python -m demo.make_demo`),
  and `tools/screenshot.mjs`, so the agent can check its work and show it to you.

You don't need to know the code. You need to know what you want in class, and to look
at what the agent shows you.

### Setting up (once)

1. A computer with Python 3.10+, a TeX installation (MacTeX or TeX Live), Node.js,
   Docker, Google Chrome and git. Clone the repository.
2. `pip install -e ".[dev]"` and `cd tests/js && npm install` (or ask the agent to).
3. Install an agent that works in a terminal and can run commands, and start it in the
   repository's folder. It reads `AGENTS.md` (Claude Code via `CLAUDE.md`) by itself.

### Changing or adding a feature (recommended workflow)

Tell the agent what you want and ask it to follow the workflow, for example:

> Follow docs/agents/feature-workflow.md. I want TAs to be able to add a comment to a
> flagged sheet, visible to the course admin. Ask me what you need to decide.

What happens, and your part in it:

1. **The agent reads up and asks.** It reads the plan docs and code for that area, then
   asks you what only you can decide (wording, defaults, who may do it), with a
   recommendation. Answer those; let it decide the rest.
2. **It works on a branch, test first.** It writes a test for the new behaviour, then
   the code, then runs all the tests and the linter.
3. **It shows you.** Screenshots of the pages (and the phone, if teams see it) on a demo
   site, and a short account of what changed for whom. Look at them as a TA would.
   Ask for changes until it's right.
4. **You say commit.** It commits on the branch and merges into `main`. It never
   commits, merges or pushes unless you say so.
5. **Deploy** when no class is running: on the server, `deploy/update.sh` (or ask the
   agent, if it has access to the server: it follows `docs/agents/operations.md` and
   asks before anything that stops the site).

Good habits: one change at a time; read the agent's summary of what it checked; if it
says a test failed or something was skipped, don't merge until you understand why.

### Keeping it up to date (simple workflow, every semester)

Before each semester (and when you hear of a security problem), start the agent and
give it this, unchanged:

> Follow "The update" in docs/agents/maintenance.md. Don't change what the site does.
> Report what you updated and the test results, and wait for me before committing.

It updates the Python packages and the Docker image, checks them for known
vulnerabilities, runs every test on your computer and in the production image, tries
the whole server setup locally, and reports. Read the report; if all is green, tell
it to commit and merge, then update the server (`deploy/update.sh`, or ask it to,
following `docs/agents/operations.md`). Once a year, ask for "Yearly" in the same file
too (a newer Python and Debian, the restore drill, checking these documents).

### Without an agent

Everything above is ordinary development: the same documents describe it, and the
tests are the safety net either way. Start with `docs/agents/codebase.md`; it is terse
but complete.

## Documentation

- [docs/rat-file-format.md](docs/rat-file-format.md): RAT files, writing questions
  (math), rosters, the answer key
- [docs/sheet-layout.md](docs/sheet-layout.md): the sheet, reading rules, layout
  versions, thresholds and calibration
- [docs/canvas.md](docs/canvas.md): roster and teams from Canvas exports, scores back by
  Grades > Import (no API)
- [docs/scanning.md](docs/scanning.md): the website: accounts, roles and courses, writing
  and importing RATs, uploading scanned PDFs, review, closing a RAT, a demo class, the database
- [docs/deploy.md](docs/deploy.md): running the site on a server (Docker, HTTPS, backups,
  restoring, updating, data protection)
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
