> **For AI coding agents, not for people.** This file is context for an AI agent working
> in this repository. It is dense and terse on purpose. People: read README.md instead.

# YARATS: context for agents

YARATS runs Readiness Assurance Tests (team-based learning) for university courses:
personal paper iRAT sheets built with LaTeX, read back from scanned PDFs with OpenCV,
reviewed by TAs in a FastAPI site; the tRAT scratched by each team on a phone; scores
to Canvas as CSV. One maintainer at a time, often none: the original author leaves in
mid-2027. Expect to be the only one who knows the code; this file and `docs/agents/`
are how you get to know it. Keep them true (rule 10).

## Read next, by task

| Task | Read |
|---|---|
| Anything in the code | [docs/agents/codebase.md](docs/agents/codebase.md): the map, the data, the invariants, the traps |
| A new feature or a change in behaviour | [docs/agents/feature-workflow.md](docs/agents/feature-workflow.md), then [docs/agents/conventions.md](docs/agents/conventions.md) |
| Routine updates (dependencies, base image, KaTeX, yearly checks) | [docs/agents/maintenance.md](docs/agents/maintenance.md) |
| The production server (deploy, logs, backups, incidents) | [docs/agents/operations.md](docs/agents/operations.md) and [docs/deploy.md](docs/deploy.md) |
| Why something is the way it is | `docs/decisions.md`; what may come next in `docs/roadmap.md`; what the site does in `docs/website.md`; formats in `rat-file-format.md`, `sheet-layout.md`, `canvas.md` |

## Commands

```sh
python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"   # Python >= 3.10, pdflatex
(cd tests/js && npm install)                    # once: jsdom for the front-end tests
python -m pytest -q                             # everything, ~90 s (Python, jsdom, LaTeX, OpenCV)
ruff check yarats recovery tests tools          # lint; no formatter (aligned comments are kept)
docker build --target test -t yarats-test . && docker run --rm yarats-test   # the suite in the production image
python tools/math_commands.py --check           # the formula allowlist matches the bundled KaTeX
python recovery/recover.py --out scores.csv scans/  # iRAT scores from scans, no database (recovery/README.md)
yarats-web --data <scratch folder> --port 8012  # run the site (adduser first; see README)
python -m demo.make_demo                        # a full demo site in out/demo (minutes)
node tools/screenshot.mjs ...                   # screenshots of a running site (see its header)
```

## Rules

1. **Green before done.** Run the whole suite (`pytest` includes the jsdom tests and
   LaTeX builds) and `ruff check yarats recovery tests tools` before saying a task is done. Report
   failures with their output; never claim a pass you didn't see.
2. **Never weaken a test to pass it.** Don't delete, skip or loosen a failing test
   unless the behaviour it pins was deliberately changed, and say so. Never edit
   `tests/scans/golden.json` or `tests/scans/expected.json` (real hand-filled printer
   scans and the reader's pinned readings) unless the task is recalibrating the
   reader and a human agreed.
3. **Git.** Work on a branch; commit only when asked; merge into `main` with
   `--no-ff` ("Merge <what>"); never force-push, rewrite published history or delete
   branches without asking. Commit messages: a plain summary line, then why.
4. **The schema** is `yarats/web/db.py`. A change there needs a new Alembic migration
   (`python -m yarats.web.migrations "what changed"`), never an edit to an applied
   one. Migrations run when the site starts; production data must survive them. They
   start at `0013_initial` (development's were collapsed into it); never collapse again.
5. **The printed sheet** (`latex/yarats-irat.sty`, its `% <scan-layout>` block) is
   read by `yarats/layout.py`. Changing the scan block's geometry needs a new layout
   number and an entry in `layout.LEGACY`, so sheets already printed still scan.
6. **Architecture.** Routes (auth, pages, admin, editor, mdfiles, scores, statpages, api,
   tratpages, scratch) import services and `views.py`, never each other. Every write
   goes through `store.py`, which logs it (audit, changes, rat_changes) with the user.
7. **Security.**
   - Every POST checks CSRF (the routers' `csrf_protect` dependency). A GET that writes
     something does it only if `auth.same_origin(request)`.
   - Sessions end on sign-out and on a new password (`users.session_gen`), and 12 hours
     after signing in. Don't put anything that keeps a session alive past that.
   - Messages for the next page go in the session (`views.flash`), not the address;
     CSV downloads go through `views.csv_download`.
   - Course data is reached only through the `Context` lookups, which check the
     user's role and answer 404 to outsiders.
   - A password link is checked by `auth.may_set_password`, when made and when used.
   - Whatever a user sends has a limit (`limits.py` and the `MAX_*` it names).
   - Anything printed goes through `latex_text.to_latex` (formulas only with the
     allowlist in `math_commands.py`), and raw values through `latex_text.plain`.
     Never add a way to pass raw LaTeX through.
   - No secrets in the repository, and only fictional people in tests, examples and
     the demo.
8. **Privacy.** The site holds students' data. Don't log it beyond what is there, don't
   add analytics or calls to outside services, and keep deletion working (ending a
   course deletes its students' data a day later; backups expire within 26 weeks).
9. **Others' running things.** Don't touch a developer's own `data/` folder or a
   server they run; use a scratch data folder and a free port for your checks. On
   the production server, follow `docs/agents/operations.md` and ask before anything
   that stops the site, deletes data or restores a backup.
10. **Docs move with the code.** Update in the same change: the module's docstring, the
    doc it touches (`docs/website.md`, a format doc, `decisions.md`, `roadmap.md`), the site's help pages if users see the change,
    the code's shape below if files move, and these agent files if a rule, command or
    trap changes.

## The shape of the code in one screen

```
yarats/                  library, no web: build_sheets, key, ratfile, ratmd, latex_text,
                         math_commands, layout, sheet_ids, grading, trat, canvas, legacy, stats, csv_cells
  report/                question results as files: latex (Beamer, pgfplots), images, powerpoint
  scan/                  the reader: fit (markers), measure, rules, read, pdf, images, calibrate
  web/                   the site: app (assembly), routes (see rule 6), services: ratdoc,
                         rats, sheets, status, workflow, results, stats, trat, builds, uploads,
                         courses, backup, store (all SQL), db (models, migrations), media, limits
  web/static/            desk.js (review), editor.js (RAT editor), scratch.js (phone),
                         app.css, favicon, KaTeX and Font Awesome (vendored)
  web/templates/         Jinja pages; _*.html are partials
latex/                   yarats-irat.sty (sheet and scan block), yarats-trat.sty (team sheet),
                         yarats-results.sty (results' slides and charts)
recovery/                recover.py (iRAT scores from scans, no database) + README.md (how, for people)
tests/                   pytest + tests/js (jsdom) + tests/scans (real printer scans); README.md
tools/                   math_commands.py (allowlist from KaTeX), screenshot.mjs, loadtest_trat.py
deploy/, compose.yaml, Dockerfile   production (docs/deploy.md)
docs/                    for people; docs/agents/ for you; docs/images/ (README's pictures)
demo/                    a demo site and its story (demo/DEMO_README.md)
```
