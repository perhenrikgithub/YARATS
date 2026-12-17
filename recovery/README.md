# Recovering iRAT scores from the paper sheets

If the YARATS server and all its backups are lost, the iRAT scores can still be worked
out from the filled-in paper sheets (or scans of them). This folder holds the script
that does it, `recover.py`, and this guide.

**How it works.** Each iRAT sheet's QR code holds that sheet's answer key: the course, the
RAT, the student's username, the order the questions and options were printed in, and which
options give the point. The answer key is encrypted with the site's **recovery key**. With
that key, `recover.py` reads every scanned page the way the site does (corner squares, QR
code, filled-in bubbles), decrypts its answer key, and scores the sheet. It needs no
database, no server and no internet connection.

## What you need

1. **The recovery key**: a small JSON file, `yarats-recovery-key-<date>.json`. Site
   admins download it in the site, under *Help → Keeping the site running → Status →
   Recovery key*, and keep it off the server (a password manager, or a USB stick in a
   locked drawer). On the server itself it is `data/qr_keys.json`, and it is in the
   backups too. Without it the QR codes can't be read. Treat it like a password: anyone
   with it can read the answers in printed sheets' QR codes.
2. **The sheets, scanned at 300 dpi**: PDFs (one or many, any order, with or without the
   back sides) or page images (PNG, JPG, TIFF). Black and white or greyscale is fine.
   Lower resolutions often work, but 300 dpi is what it is tested with.

## Path A: on the server

Use this when the server still works but the database is lost or damaged, or on a new
server set up as in [docs/deploy.md](../docs/deploy.md). The production image has the
script and everything it needs; the recovery key is already there as `data/qr_keys.json`
(on a new server, copy the site admins' file there under that name first).

In the folder with `compose.yaml` (the repository on the server), put the scans in
`data/recovery/scans/` (the container sees `data/` as `/data`) and let the containers'
user write there:

```sh
mkdir -p data/recovery/scans          # then copy the scans in
sudo chown -R 1000:1000 data/recovery
```

Then:

```sh
docker compose exec app python recovery/recover.py --keys /data/qr_keys.json \
    --out /data/recovery/scores.csv /data/recovery/scans
```

If the site doesn't start, run it in a container of its own instead:

```sh
docker compose run --rm --no-deps app python recovery/recover.py --keys /data/qr_keys.json \
    --out /data/recovery/scores.csv /data/recovery/scans
```

The results are then in `data/recovery/` on the server. Scans uploaded to the site and
not yet deleted are in `data/uploads/` (one PDF per upload): they can be read the same
way, with `/data/uploads` in place of `/data/recovery/scans`.

Delete `data/recovery/` when you're done: the scores and scans are students' data.

## Path B: on any computer, from a copy of the code

Use this when the server is gone. You need Python 3.10 or newer
([python.org](https://www.python.org/downloads/)); nothing else (no LaTeX).

1. Get the code: `git clone https://github.com/perhenrikgithub/YARATS.git`, or on GitHub
   *Code → Download ZIP* and unpack it. Open a terminal in its folder.
2. Install what the script needs (OpenCV, NumPy, pypdfium2 and cryptography), in a
   virtual environment of its own:

   ```sh
   python3 -m venv .venv
   . .venv/bin/activate              # Windows: .venv\Scripts\activate
   pip install ".[scan]"
   ```

3. Put the recovery key and the scans somewhere, say `recovery-key.json` and a folder
   `scans/`, and run:

   ```sh
   python recovery/recover.py --keys recovery-key.json --out scores.csv scans/
   ```

The scans can be given as files (`a.pdf b.pdf`), folders (every PDF and image in them)
or patterns (`scans/*.pdf`). It prints each file as it reads it, then a summary.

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
December 2026 (its QR code has no answer key), or a sheet printed with a key the recovery
key file doesn't have (find a newer copy of the file). Back sides and other pages that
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

## Rotating the key

If a copy of the recovery key is lost or may have been seen by someone who shouldn't have
it, a site admin can add a new key on the server:

```sh
docker compose exec app yarats-web --data /data qr-key --rotate
```

Sheets built from then on use the new key. The old keys stay in the file, so sheets
already printed still recover. Then download the recovery key again in the site (the
status asks for it) and replace the old copies: the new file holds all the keys.
`qr-key` without `--rotate` lists the keys and when each was made.

## For developers

`recover.py` sits beside the `yarats` package, not in it, so that it runs from a plain
copy of the repository: it puts the repository's root first on Python's import path and
uses `yarats.scan` (the reader), `yarats.qrkey` (the QR's answer key and the keyring) and
`yarats.sheet_ids`. The QR format is described in `yarats/qrkey.py` and
[docs/sheet-layout.md](../docs/sheet-layout.md); the tests are in
`tests/test_qr_recovery.py` (a 300 dpi scan of a built class scored end to end).
