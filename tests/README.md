# The tests

The test suite is what makes YARATS safe to change, by people and by agents.

```sh
(cd tests/js && npm install)          # once: jsdom for the front-end tests
python -m pytest                      # everything, about 90 s
ruff check yarats recovery tests tools
docker build --target test -t yarats-test . && docker run --rm yarats-test   # in the production image
```

## What is covered

- **Whole classes, end to end.** Build sheets for a roster, fill them in, "scan" them
  (`scan_sim.py` adds blur, noise, skew and rotation), upload the PDF, review, score and
  export for Canvas. `demo.py` builds a fictional class and its scanned stack;
  `fake_scan.py` fills in and scans a sheets PDF from the site.
- **Real printer scans** (`scans/`). 15 sheets filled in by hand with four pens and a
  pencil: strong, faint and very faint marks, ticks, crosses, double and changed answers.
  Every row must read as expected (`expected.json`), and every reading is pinned
  (`golden.json`), so a change to the reader or to OpenCV that moves one mark is caught.
  How the testbed was made: [scans/INSTRUCTIONS.md](scans/INSTRUCTIONS.md).
- **The front end** (`js/`). The review screen, the RAT editor and the phone's scratchcard
  run in jsdom against a fake server: rendering, the keyboard and scratching.
- **The site over HTTP.** Sign-in, CSRF, who may see what (a TA on another course gets a
  404), the editor, Markdown import and export, the tRAT with two phones racing for the
  same scratch, timers, backups and restoring.
- **Security.** Formulas can't make LaTeX read server files; links and codes are hashed;
  rate limits that don't lock out the class; oversized and hostile files are refused or read
  in reasonable time.
- **Recovery.** A 300 dpi scan of a built class scored with no database.

## Rules

- Never edit `scans/golden.json` or `scans/expected.json` unless the task is recalibrating
  the reader. Regenerate the golden file with `YARATS_UPDATE_GOLDEN=1` only when a change
  to a reading is intended.
- Never delete, skip or loosen a failing test unless the behaviour it pins was changed on
  purpose.
- Only fictional people in tests and fixtures.

## Load tests

Not part of `pytest`. `tools/loadtest_trat.py` plays many phones against a running site.
On a laptop, 300 students in 75 teams scratched while a 300-sheet scan was read and 300
sheets were built: no request failed, median 4–10 ms, at most 450 MB. Campus VM numbers
are in [docs/deploy.md](../docs/deploy.md#load-tests).
