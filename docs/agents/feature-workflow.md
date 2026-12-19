> **For AI coding agents, not for people.** The workflow an AI agent follows to add or
> change a feature in YARATS, from the request to the merge. People: docs/ai-development.md
> describes it in short.

# Changing what the site does

The person asking is usually a lecturer or a site admin, not a developer. They know
what they want in class; they don't know the code. Your job includes asking the
questions a developer would, and showing them the result in a way they can judge
(screenshots, a short story of what a TA will see).

## 0. Before anything

- Read AGENTS.md, then the parts of [codebase.md](codebase.md) the request touches,
  `docs/decisions.md` and `docs/roadmap.md`. Many "new" ideas
  were discussed already; decisions.md says what was decided and why.
- Check `git status` and the branch. Never start on someone's uncommitted work without
  asking; it may be theirs, half done.
- Run the suite once (`python -m pytest -q`) so you know it was green before you began.

## 1. Understand and agree

- Restate the request as what a user will see and do, step by step, for each role
  that meets it (TA, course admin, site admin, a team on a phone).
- Find where it bites: data model? printed sheets (layout, LaTeX)? the reader? scores
  (Canvas download)? privacy (new personal data, retention)? Anything printed or
  scanned must keep working for sheets already handed out.
- If a choice is the user's (wording they will read, a default, what happens to
  existing data), ask, with your recommendation first and why. Don't ask what the code
  or the docs answer. Don't ask the user to "confirm the plan" for small, clear
  changes; do them.
- For a larger change, write the plan in a few lines and get a yes before coding.

## 2. Branch

`git switch -c <short-name>` from an up-to-date `main`.

## 3. Test first, then the code

- Write the test that shows the new behaviour (it fails now). HTTP-level for what
  users do (`TestClient`, `sign_in` from `tests/conftest.py`; copy a `site` fixture
  from a neighbouring test file), unit-level for library logic, jsdom
  (`tests/js/*.test.mjs`) for front-end behaviour.
- Then the change, following [conventions.md](conventions.md):
  - schema → `db.py` + `python -m yarats.web.migrations "what changed"`; read the
    generated migration; test on a copy of an older database if data must move;
  - writes → a `Store` method that logs (audit/changes);
  - a route → in the right router, access through `Context` lookups, CSRF covered by
    the router's dependency, module docstring's route list updated;
  - visible text → the site's voice (conventions.md), British spelling;
  - anything printed → `latex_text.to_latex` / `plain`; a sheet layout change → new
    layout version (AGENTS.md rule 5).
- Keep the change as small as the request. No drive-by refactors; note them instead.

## 4. Verify, all of it

```sh
python -m pytest -q                      # everything, incl. jsdom and LaTeX
ruff check yarats recovery tests tools
docker build --target test -t yarats-test . && docker run --rm yarats-test   # when dependencies, the Dockerfile or LaTeX changed
```

Then look at it, the way a user will:

```sh
yarats-web adduser a@example.com --name "Ada Admin" --site-admin --password test-pass-2026 --data /tmp/ys
yarats-web --data /tmp/ys --port 8012 &          # a scratch site; never the developer's data/
YARATS_PASSWORD=test-pass-2026 node tools/screenshot.mjs --email a@example.com \
  http://127.0.0.1:8012 /tmp/shots "/=home" "/courses/<id>=course"
```

For a realistic site with courses, RATs at every stage, scans and a tRAT, build the
demo into a scratch folder (`python -m demo.make_demo`, writes `out/demo`; its
accounts and story are in `demo/DEMO_README.md`) and serve it on a free port. Use
`--phone` for anything a team sees. Look at the screenshots yourself (open the PNG)
before showing them; check empty states, long names, a phone width, and the error
path (what a TA sees when it goes wrong).

Performance-sensitive change (scratching, the live view, uploads, builds)? Re-run a
load test like the ones in `docs/deploy.md` (*Load tests*) (60–300 simulated phones with httpx
against a scratch site) and compare.

## 5. Docs in the same change

The module docstring; `docs/website.md` or the format doc; a line in `docs/decisions.md` for a
choice worth its reason; the item removed from `docs/roadmap.md` when it is built; the help pages (`yarats/web/templates/help*.html`) if users
see the change; `demo/` and `DEMO_README.md` if the demo story should show it;
AGENTS.md's code shape if files moved; AGENTS.md / `docs/agents/*` if a rule, a command
or a trap changed.

## 6. Report, then commit when asked

Tell the person, in their terms: what changed for whom, what you checked (test counts,
screenshots), anything you were unsure of or skipped, and anything they must decide.
Commit only when asked (conventions.md: Git), merge with `--no-ff`. If the site runs
in production, the update itself is `deploy/update.sh` on the server
([operations.md](operations.md)), at a time no class is running.

## Where common requests land

| Request | Start in |
|---|---|
| A new field on a question, or a new question type | `ratfile.py` (format), `ratdoc.py` (editor shape, problems), `editor.js`, `ratmd.py` (Markdown), `build_sheets.py` + `.sty` (print), `grading.py`; `docs/rat-file-format.md` |
| Something on the printed sheet | `latex/yarats-irat.sty`; if the scan block moves: `layout.py` + LEGACY + `tests/scans` recalibration (ask) |
| The reader misreads | `scan/rules.py` thresholds, `python -m yarats.scan.calibrate tests/scans`; never weaken the golden tests without a human |
| Scores, weighting, Canvas | `results.py`, `scores.py`, `canvas.py`; `docs/canvas.md` |
| The tRAT on phones | `scratch.py`, `static/scratch.js`, `trat.py` (site and library), `tratpages.py`; `docs/website.md` (*The tRAT*) |
| Accounts, roles, sign-in | `auth.py`, `admin.py`; test with `test_auth.py` patterns |
| A course's life (archive, delete, retention) | `courses.py`, `store.py` deletion; privacy implications in `docs/deploy.md` |
| E-mail to students (on hold since 2026-12) | `docs/roadmap.md`: SMTP, rate limits and a privacy check first |
