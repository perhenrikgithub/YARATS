> **For AI coding agents, not for people.** How code, text, docs and commits are written
> in YARATS, so that a change by an agent reads like the rest. People: README.md.

# Conventions

## Python

- Python ≥ 3.10 syntax, `from __future__ import annotations` at the top of modules.
  Line length 110 (ruff). Ruff only, **no formatter**: hand-aligned trailing comments
  and tables are deliberate; don't reflow them.
- **Every module starts with a docstring** that says what it is for, in plain English,
  and for route modules lists its routes (`GET /rats/<id>/edit   the editor; ...`).
  These docstrings are the first documentation; update them with the code.
- Function docstrings say what and why, not how; short ones are fine. Comments explain
  a reason or a trap, at the end of the line when short.
- Names are plain words (`take`, `snapshot`, `extra_sheets`), not abbreviations.
- Data crosses module borders as plain dicts and `Row` mappings (`row["field"]`) or
  small dataclasses; no ORM objects (store.py uses SQLAlchemy Core).
- Errors meant for the user are exceptions with a sentence a TA understands
  (`RatFileError("this RAT is closed")`), turned into a page or JSON by the route.
- New dependencies: avoid. The site runs for years with one maintainer at a time;
  each package is something to update. If one is truly needed, add it to
  `pyproject.toml` and `deploy/constraints.txt` (pinned) and say why in the commit.

## Front end

- Plain JavaScript in `yarats/web/static/`, no build step, no framework, no npm in
  production (npm is only for jsdom in tests). Templates render the page; JS adds
  behaviour. Every POST from JS sends `X-CSRF-Token` from `<meta name="csrf">`.
- One stylesheet, `app.css` (phones: `scratch.css`), with CSS variables for colours.
  Icons: Font Awesome solid, `<i class="fa-solid fa-..." aria-hidden="true">`.
- Accessibility: labels on inputs, `aria-*` on toggles and live regions, keyboard
  use (the review screen is keyboard-first). Check new pages on a phone width.
- New JS behaviour gets a jsdom test in `tests/js/` (see `editor.test.mjs`).

## Text in the site

The author reviewed every visible text by hand; keep the voice.

- Plain, short sentences. Say what will happen and what the user can do next. No
  jargon a TA wouldn't use; no exclamation marks; no "please".
- The domain's words, always the same: RAT, iRAT, tRAT, *Team RAT* (the editor's switch),
  sheet, team sheet, scratch, flagged, review, finalise, close, archive.
- Destructive actions ask first, as a question with the consequence and the way back:
  `Close the tRAT? The teams can't scratch any more, and their scores count.`
- Help pages (`help*.html`) mark who can do each task; TA-invisible pages 404 for TAs.
- **British spelling** in everything people read (the site, messages, docs, docstrings):
  finalise, colour, grey, behaviour, cancelled, dialogue, licence (noun). Code keeps
  its names (`finalize` as a workflow key, CSS `color`, the `enrollments` table, HTML
  `<dialog>`). A label on someone else's screen is quoted as it is there (the printer's
  *Gray Scale* button).
- Times are shown with the `localtime` filter ("Sun 6 Dec at 14:05").

## Tests

- A behaviour change comes with a test that would have failed before it. Test through
  the site's HTTP interface (`TestClient`, `sign_in`) when users see the behaviour, and
  directly for library functions.
- Name tests as sentences: `test_a_formula_cant_read_the_servers_files`.
- Only fictional people and data (Kari Nordmann, Ola Ås, `@example.com`).
- Slow things (pdflatex, rendering scans) are shared through session fixtures
  (`built_class`) where possible; the whole suite should stay around two minutes.

## Documentation

- `docs/website.md` describes what the site does now; `docs/decisions.md` keeps each
  choice and its reason in a line or two, with its date; `docs/roadmap.md` lists what
  may come. No plan files: plan in the conversation, then describe what was built in
  website.md, add the reason to decisions.md, and remove the item from roadmap.md.
- Formats (`rat-file-format.md`, `sheet-layout.md`, `canvas.md`) are reference: keep
  them exact.
- `docs/deploy.md` is for whoever runs the server; the site's `/help/site` is the
  short version for admins. AGENTS.md and `docs/agents/` are for agents only, each
  opening with the "For AI coding agents" note.
- Absolute dates, never "last week".

## Git

- A branch per change (`latex-allowlist`, `trat-extras`), merged into `main` with
  `git merge --no-ff -m "Merge <what>"`. Commit only when the human asks.
- The subject says what changed for the user, in plain words:
  `The tRAT: its own questions, question-only team sheets, and a timer`;
  `Formulas can't reach the server's files`. The body says why and anything
  surprising. An agent's commits end with its `Co-Authored-By:` trailer.
- Never commit `.env`, `data/`, `backups/`, certificates or real students' files.
