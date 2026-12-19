# Recovering iRAT scores from the paper sheets

If the server and all its backups are lost, `recover.py` works out the iRAT scores from
scans of the paper sheets.

**How it works.** Each sheet's QR code holds its answer key: course, RAT, the student's
username, the printed order of questions and options, and which options give the point.
`recover.py` reads each page as the site does and scores it. It needs only the scans: no
database, server, key or internet. (The QR's key is encrypted with a public key: hidden
from a glance or a phone camera, not secret.)

## What you need

The sheets scanned at 300 dpi, as PDFs (any order, backs or not) or images (PNG, JPG,
TIFF). Black and white or greyscale.

## Path A: on the server

When the server works but the database is lost, or on a new server set up as in
[docs/deploy.md](../docs/deploy.md). In the folder with `compose.yaml`, put the scans in
`data/recovery/scans/` (`/data` in the container):

```sh
mkdir -p data/recovery/scans          # then copy the scans in
sudo chown -R 1000:1000 data/recovery
```

Then:

```sh
docker compose exec app python recovery/recover.py --out /data/recovery/scores.csv /data/recovery/scans
```

If the site doesn't start, run it in a container of its own instead:

```sh
docker compose run --rm --no-deps app python recovery/recover.py \
    --out /data/recovery/scores.csv /data/recovery/scans
```

Results land in `data/recovery/`. Scans still in the site are in `data/uploads/`; read
them the same way. Delete `data/recovery/` when done: it is students' data.

## Path B: on any computer, from a copy of the code

When the server is gone. Needs Python 3.10+ ([python.org](https://www.python.org/downloads/)), no LaTeX.

1. Get the code: `git clone https://github.com/perhenrikgithub/YARATS.git`, or on GitHub
   *Code → Download ZIP* and unpack it. Open a terminal in its folder.
2. Install what the script needs (OpenCV, NumPy, pypdfium2 and cryptography), in a
   virtual environment of its own:

   ```sh
   python3 -m venv .venv
   . .venv/bin/activate              # Windows: .venv\Scripts\activate
   pip install ".[scan]"
   ```

3. Put the scans in a folder, say `scans/`, and run:

   ```sh
   python recovery/recover.py --out scores.csv scans/
   ```

Scans can be files, folders or patterns (`scans/*.pdf`). It prints progress, then a summary.

## What it writes

**`scores.csv`**: one row per sheet, sorted by course, RAT and username. Columns:

| column | what |
|---|---|
| `course`, `semester`, `rat`, `date` | the course code, semester, RAT number and date, as they were when the sheets were built |
| `login` | the student's username |
| `score`, `max` | points, and the most there were to get |
| `status` | see below |
| `check_rows` | the printed rows (1, 2, ...) to look at on the paper, for status `check` |
| `q1`, `q2`, ... | the student's answer to each question, by its place in the RAT, as the option's letter in the editor (not the shuffled letter on the sheet); `?` a row the reader wasn't sure of; empty for a blank sheet |
| `sheet_id`, `file`, `page` | which sheet, and where it is in the scans |

The status:

- `ok`: read with confidence. The score can be used as it is.
- `check`: one or more rows weren't clear (no mark, two marks, an answer changed). The
  score counts only the rows it was sure of: look at the rows in `check_rows` on the
  paper and add their points by hand.
- `blank`: no marks at all; scored 0.
- `duplicate`: the same sheet scanned twice with different readings, or two sheets for one
  student in one RAT (sheets built again). Decide which one counts. A sheet scanned twice
  with the same readings is simply counted once.

**`scores-unreadable.csv`** (named after `--out`): the pages that are sheets but couldn't
be scored, with the reason, to score by hand: corner squares or the QR code not readable
(scan the page again, straighter or at a higher resolution), a sheet printed before
15 December 2026 (its QR code has no answer key), or one printed 15 to 17 December 2026
without `--keys` (see below). Back sides and other pages that
aren't sheets are only counted in the summary.

To get the scores into Canvas, match `login` to the students in a Canvas gradebook export
and fill in the RAT's column (see [docs/canvas.md](../docs/canvas.md)).

## What it can't do

- **The tRAT.** Teams scratch on their phones, and that was only in the database.
- **Changes made after the sheets were built.** A question that was later dropped, an
  extra option accepted, or a score set by hand in the site is not in the QR codes; the
  sheets are scored the way they were printed. Make such changes to the spreadsheet.
- **Sheets built before December 2026.** Their QR codes hold only the sheet id ("Y1").
  They show up in `scores-unreadable.csv`.

## Sheets built 15 to 17 December 2026

For three days the answer key in the QR codes was locked with a secret key of each
site's own, `data/qr_keys.json`, which site admins could download. Such sheets show up
in `scores-unreadable.csv` ("printed in December 2026 with the site's own key"). If that
file still exists (on the server, in a backup, or a downloaded copy), add it:

```sh
python recovery/recover.py --keys qr_keys.json --out scores.csv scans/
```

## For developers

`recover.py` sits beside the `yarats` package, not in it, so that it runs from a plain
copy of the repository: it puts the repository's root first on Python's import path and
uses `yarats.scan` (the reader), `yarats.qrkey` (the QR's answer key) and
`yarats.sheet_ids`. The QR format is described in `yarats/qrkey.py` and
[docs/sheet-layout.md](../docs/sheet-layout.md); the tests are in
`tests/test_qr_recovery.py` (a 300 dpi scan of a built class scored end to end).
