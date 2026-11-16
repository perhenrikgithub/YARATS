# Code cleanup plan

Started 2026-11-16, after the pen-test calibration (commit 02490c4). Carried out the
same evening on branch `code-cleanup`; each step's status is in italics.
The code grew fast while the sheet, the reader and the scanning site were being
tried out. It works and is tested (43 tests, real pen photos included), but the
reader is still named a prototype, data formats travel as bare dicts, and the
web app is one large closure. This plan tidies that up **without changing what
the system does**.

## Ground rules

- **Behaviour stays the same.** Every step keeps all tests green, and the reader's
  output on every photo in `tests/images` stays identical (step 0.1 pins it).
- **One step = one commit**, small enough to review on its own. Pure moves and
  renames are separate commits from changes inside the code.
- **Formatting is its own commit** (0.2), so later diffs show only real changes.
- Not in scope: the dashboard and other new features (`docs/ta-app-ux-plan.md`),
  several RATs at once, Canvas.

## Phase 0: safety net

| # | Step | Why |
| --- | --- | --- |
| 0.1 | _done for the real photos (the simulated round trip draws new random sheets every run, so it keeps its rule checks)._ **Golden test for the reader**: record states, result, reason and darkness (3 decimals) for every row of every photo in `tests/images` and of the simulated round trip; the test fails if any of it changes. Regenerate on purpose with a flag when a change is meant to alter readings. | The real photos test the rules (pass / to the TA), not exact numbers. A refactor should not move a single number. |
| 0.2 | _done (lint only: no formatter, it would undo the aligned comments)._ **ruff** (lint + format) with a small config; one format-only commit. | Consistent style; catches unused imports and names. |
| 0.3 | _done._ **pyproject.toml** instead of `requirements.txt`: extras `[scan]` (opencv, numpy), `[web]` (fastapi, uvicorn, jinja2, python-multipart), `[dev]` (pytest, httpx, ruff); commands `yarats-build` and `yarats-web`. `pip install -e .[dev]` replaces the `sys.path` line in `tests/conftest.py`. | Building sheets needs only the standard library; the split makes that visible. |

## Phase 1: the reader (`omr_prototype.py`, 300 lines)

It is no longer a prototype, and it mixes four jobs.

| # | Step |
| --- | --- |
| 1.1 | _done._ **Move it into a package `yarats/scan/`**: `fit.py` (find markers, homography, light correction, the three-marker re-fits), `measure.py` (bubble darkness, empty level), `rules.py` (thresholds, bubble states, `classify`, `fit_letter`, reasons), `read.py` (`read_photo`, `read_sheet`, `find_sheet_id`), `images.py` (overlay and row crops for the TA). Move only; update imports. |
| 1.2 | _done._ **Pass the layout explicitly.** Helpers call `load_layout()` themselves; `_darkness` does it for every bubble, about 200 times per photo. Give them the `Layout`, and build the disk mask once instead of on every call. |
| 1.3 | _done._ **Thresholds as a value**: a `Thresholds(filled, uncertain, margin)` dataclass with today's numbers as the default, passed to the read. Tests and the calibration report can then try other values without changing module globals. |
| 1.4 | _done._ **One sampling routine for all fits.** `read_photo` samples the main fit and the re-fits through a closure plus a second inline classification; make it one function that returns readings per fit. |
| 1.5 | _done._ **Calibration report out of `tests/`**: `python -m yarats.scan.calibrate tests/images` (today `python -m tests.test_real_images`), adding per type the lowest mark and highest empty bubble seen, which is what tuning needs. |

## Phase 2: data formats as types

| # | Step |
| --- | --- |
| 2.1 | _done._ **Answer key module** (`yarats/key.py`): `AnswerKey`, `KeySheet`, `KeyQuestion` dataclasses with `load` and validation, and a `"format": "yarats/key-v1"` field (missing layout = v1, as now). Replaces `key_sheet["questions"][p - 1]["options"]` in grading, the web app and the builder. |
| 2.2 | _done._ **Layout with real fields** instead of `__getattr__` over a dict. Parse only a marked block of scan constants in the `.sty`: today every numeric `\def\irat@…` is picked up, including the legend's `lgX/lgP/lgR`. Compute the layout version in `build()`, not when `build_sheets` is imported. |
| 2.3 | _done._ **One home for shared constants.** `LETTERS` is defined in both `grading.py` and the reader; `MAX_QUESTIONS = 20` in `ratfile.py` ("sheet layout v1") must equal the layout's `maxQ`, so take it from there. The sheet-ID docstring calls `Y1:` the layout version; it is the ID/QR format version. |

## Phase 3: web app (`web/app.py`, 306 lines)

| # | Step |
| --- | --- |
| 3.1 | _done._ **Split `create_app`.** All routes and helpers live inside one closure. Move the sheet state (stored answers + key sheet + latest scan to status, rows, pending) into `web/sheets.py` as plain functions, and the routes into `pages.py` and `api.py`. |
| 3.2 | _done._ **Status in one place**: an `Enum` (`needs_ta`, `to_confirm`, `done`, `not_scanned`) with its label and sort order. Today the labels are written separately in `app.js`, `index.html` and the README; the server should send `status_label`. |
| 3.3 | _done._ **Less repeated work**: the Sheets page computes every sheet's state twice (list and progress), and each scan/confirm recomputes progress from all sheets. Compute once per request; read all answers with one query. |
| 3.4 | _done._ **Store migrations**: a schema version table and ordered migrations, replacing the one-off `ALTER TABLE … reason` check. Mark `scans.review_bubble` as unused (layout v1). |
| 3.5 | _done._ **Photo files in one place**: names (`<sheet>-<id>.jpg`, `_overlay`, `_rowN`), the `MEDIA_NAME` check and deletion are spread over `app.py` and `store.py`; give them a small `Media` class. |
| 3.6 | _done._ **Sorting by team** is written out again in `dashboard()`; use `Student.team_sort_key` once the key has types (2.1). |

## Phase 4: front end (`app.js`, 237 lines)

| # | Step |
| --- | --- |
| 4.1 | _done._ **Split `renderSheet`** (header, flagged rows, all rows, small-print score) into separate functions. |
| 4.2 | _done._ **Scan screen as an explicit state machine** (reading, result, confirming or retaking, next), instead of nested closures and the `waitFor` / `sending` / `allScanned` flags. |
| 4.3 | _done, with jsdom instead of Playwright (tests/js; the browser download was blocked here)._ **Browser smoke test** (Playwright) for upload, retake, confirm and "all scanned". The JavaScript has no tests today; only the API is tested. |

## Phase 5: tests, repository, docs

| # | Step |
| --- | --- |
| 5.1 | _done._ **One photo simulator**: `test_scan_roundtrip.py` has its own copies of `_p` and `_phone` from `photo_sim.py`. Tidy the layout test added to `test_basics.py` (imports inside the function). |
| 5.2 | _done: shrunk to 2400 px on the long side (no reading changed, largest darkness shift 0.020); golden.json regenerated. The 17 MB originals are still in git history._ **Photo size in git**: `tests/images` is 17 MB for 5 photos (3.4 MB each, already committed). Decide before more are added: shrink to 2400 px on the long side (what the site itself sends to the server), or use Git LFS. Removing them from history later is painful. |
| 5.3 | _done._ **Examples**: `examples/example_sheets.pdf` and its key are layout v1; rebuild as v2 (the README points to them). |
| 5.4 | _done._ **README**: split the formats into `docs/` (`rat-file-format.md`, `sheet-layout.md`, `scanning.md`); the README keeps the quick start. |
| 5.5 | _partly: scratch files removed; out/ builds and data/ left alone._ **Local housekeeping** (not in git): `out/` holds old builds and `_to_delete` folders; `data/` holds a test database with sheets from earlier keys. |

## Suggested order

0.1, 0.2, 0.3, then Phase 1 (most value: the reader is the core and will keep
being tuned), then 2.1 and 2.2 (they make Phase 3 simpler), then Phase 3, 4 and 5.
Phase 5.2 should be decided now, before more photos are committed.

## Decisions taken

- Reader package: `yarats/scan/`.
- Lowest Python version: 3.10 (`requires-python` in pyproject.toml).
- Test photos are stored at 2400 px on the long side, the size the site uploads.
