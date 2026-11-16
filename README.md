# YARATS — Yet Another RAT System

Printable, scannable iRAT sheets (and later: scanning, grading, tRAT, Canvas).

```
yarats/
  latex/yarats-irat.sty       sheet design (LaTeX); scan block geometry lives here
  yarats/ratfile.py           load + validate RAT files and rosters
  yarats/latex_text.py        question text -> LaTeX, keeping $...$ math
  yarats/sheet_ids.py         random sheet ids with a check character
  yarats/layout.py            scan block geometry, read from the .sty
  yarats/build_sheets.py      build sheets PDF + answer key
  yarats/scan/                reader for a photographed sheet (fit, measure, rules, read,
                              images for the TA, calibrate: report on tests/images)
  yarats/grading.py           printed letters -> canonical options -> points
  yarats/web/                 scanning website (FastAPI): app, access, pages, api, sheets,
                              status, store (SQLite, migrations), media (scan images)
  examples/test_example.json  example RAT file (TTM4100 RAT 3, transport layer)
  examples/test_roster.json   four fictional students (teams are numbers)
  examples/example_sheets.pdf printable sheets for those students
  examples/example_sheets_key.json  the answer key that matches that PDF
  tests/                      pytest suite, incl. a simulated phone-scan round trip
  tests/images/               real pen-filled phone photos + expected.json; report:
                              python -m tests.test_real_images
  docs/ta-app-ux-plan.md      what the TA app does and the planned dashboard
```

## Build sheets

Needs Python 3.10+ and a TeX installation with `pdflatex` (TeX Live or MacTeX).

```
pip install -e ".[dev]"      # or just "." to build sheets, ".[web]" for the scanner
yarats-build examples/test_example.json examples/test_roster.json -o out
python -m pytest
ruff check yarats tests      # lint (no auto-formatting: aligned comments are kept)
```

`yarats-build` is the same as `python -m yarats.build_sheets`; `yarats-web` the
same as `python -m yarats.web`.

Output in `out/`: `<rat id>_irat.pdf` (one A4 sheet per student, print duplex),
the `.tex` source, and `<rat id>_key.json` with each sheet's id, student, seed,
question order (π) and option order (σ). The key is what decodes a scan.
Unfilled questions give a warning and print empty; `--strict` refuses them.

## Writing questions

Plain text with LaTeX-style math: `If $R = \frac{1}{2}$ and $k = 4$, then $n$ is`.
`$...$` / `\(...\)` inline, `$$...$$` / `\[...\]` display, `\$` for a dollar sign.
Everything outside math is escaped automatically, so `%`, `&`, `_` and `#` are safe.
`\mathbb`, `\cancel` and the usual AMS symbols are available. Chemical formulas
can be written `\ce{H2O}`; that command needs the LaTeX package `mhchem`, which
full MacTeX includes. Without it the sheets still build and `\ce{...}` prints as
plain upright text.

Font: Palatino with matching math, 11 pt; the scan block uses fixed sizes.
In the web form, KaTeX or MathJax renders the same syntax for the live preview.

## RAT file format (`yarats/rat-v1`)

One JSON file per RAT, with the questions it uses:

| Field | Meaning |
| --- | --- |
| `course` | code, name, institution, programme, semester, Canvas course id |
| `rat.id`, `rat.title`, `rat.date` | identification; `title` is printed on the sheet |
| `rat.irat.questions` | question ids in canonical order (1–20) |
| `rat.trat.questions` | `null` = same as the iRAT, or its own list |
| `rat.trat.scoring` | `first_attempt` (1 point if the first scratch is right) |
| `rat.weighting` | `irat` + `trat` = 1, e.g. 0.7 / 0.3 |
| `questions[]` | `id`, `stem`, `options[]` (2–5, each `{id, text}`), `correct` (an option id), `tags`, `image` |

Options have stable ids (`a`, `b`, …) rather than positions, so stored answers
stay valid if an option's text is edited later. Exactly one option is correct.

JSON is the right choice for import/export, backups and tests. Inside the web
app the live data (scans, responses, scratches, the edit log, several TAs at
once) should sit in a database — SQLite is plenty for one course, Postgres if
hosted — with this file format as the way in and out.

## Sheet layout v2 (front, left column)

- **Scan block**: four ArUco markers (DICT_4X4_50 ids 0–3) frame the ID strip
  (sheet QR, sheet id, legend with a small example row for each rule) and the
  answer grid.
- Grid: up to 20 rows in two columns of 10, up to 5 bubbles (A–E) per row, evenly
  spaced. Bubbles are empty rings; letters only above the columns.
- Changing an answer: put an X in the new bubble (a filled one can't be crossed
  out) and write its letter beside the row. A row with more than one mark always
  goes to the TA, so no separate "review" bubble is needed.
- Reading rules: only a row with exactly one clearly filled bubble is scored
  automatically. Every other row goes to the TA with a reason shown in the
  review screen:
  - `multiple`: more than one mark.
  - `faint`: only a weak mark.
  - `empty`: nothing found. Every question should be answered, so this is
    usually a mark too faint to read. The scanner never scores a blank on its
    own; the TA taps Blank.
  - `borderline`: a bubble's darkness is within `MARGIN` of a cut-off.
  - `unstable`: the row read differently when the sheet was fitted from each
    set of three of the four corner markers.
- Questions fill the rest of the left column, the right column and the back.
- Change geometry only in `yarats-irat.sty`; `layout.py` reads it from there.
- Layout versions: the answer key records the layout its sheets were printed
  with, and the scanner reads each one with that geometry. v1 (until 2026-11-16)
  had a 3 mm gap after row 5 and a Needs-manual-review bubble; v1 sheets still
  scan. If a change moves anything the scanner reads, raise `\irat@layout` in the
  .sty and add the old values to `LEGACY` in `layout.py`.

## Scanning website (prototype)

```
python -m yarats.web --rat examples/test_example.json --key examples/example_sheets_key.json
```

The terminal prints the links to open, each ending in `?t=<access code>`. Open one
once and that phone stays signed in for a week. The code is kept in
`data/access_code.txt`, so it survives restarts.

The key must be the one built together with the sheets you printed: sheet IDs are
random, so a rebuilt PDF has new IDs. `examples/example_sheets.pdf` matches
`examples/example_sheets_key.json`. When you build new sheets, use the
`out/<rat id>_key.json` written in the same run.

Pages: **Scan** (take a photo, fix flagged rows, confirm), **Sheets**
(progress and every student; tap one to see or change any answer and its change
log), **Enter by hand** (type a sheet ID for a sheet that won't scan), and a CSV
download. Data lives in `data/` (database and photos); delete the folder to start over.

Photos are kept only while a sheet is in review. Every scan waits for a TA to
tap **Confirm** (or **Confirm and scan next**), which needs every flagged row
answered. Confirming deletes all images of that sheet (photo, overlay, row
crops, and those of any replaced scan); the answers, the bubble readings and
the change log stay in the database. A sheet that was scanned but never
confirmed keeps its photos. Statuses: **Needs TA** (flagged rows), **Ready to confirm** (read cleanly, only the Confirm
tap is left), **Done**. The score is for the lecturer: it is in small print at the
bottom of a sheet's page and in the CSV, not in the lists or on the scan screen.

### Scanning from a phone

On the phone, `localhost` means the phone itself, so it can't reach your Mac
that way. Use one of these:

1. **Same Wi-Fi.** Open the "On your phone" link the server prints
   (`http://192.168.x.x:8000/?t=…`). If macOS asks whether Python may accept
   incoming connections, choose Allow.
2. **Phone hotspot.** Eduroam and most guest networks stop devices from reaching
   each other. Turn on the phone's hotspot, connect the Mac to it, restart the
   server and open the new link it prints.
3. **Cloudflare tunnel** (any network, and gives https):
   ```
   brew install cloudflared
   cloudflared tunnel --url http://localhost:8000
   ```
   It prints `https://<random words>.trycloudflare.com`. On the phone open that
   address followed by `/?t=<access code>`. While the tunnel runs, anyone with
   the address *and* the code can reach the site, so use test data and stop it
   with Ctrl+C when you're done.

"Take photo" opens the phone's own camera, which works over plain http. The page
shrinks the photo before sending it and handles iPhone HEIC photos.
