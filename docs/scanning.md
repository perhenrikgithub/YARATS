# Scanning website

```
yarats-build examples/test_example.json examples/test_roster.json -o out
yarats-web --rat examples/test_example.json --key out/ttm4100-2027v-rat03_key.json
```

The terminal prints the links to open, each ending in `?t=<access code>`. Open one
once and that phone stays signed in for a week. The code is kept in
`data/access_code.txt`, so it survives restarts.

The key must be the one built together with the sheets you printed: sheet IDs are
random, so a rebuilt PDF has new IDs: use the `out/<rat id>_key.json` written
in the same run as the PDF.

At a PC: **Start** (upload scanned PDFs), **Sheets** and **Review** (see
"Scanned PDFs" below). On a phone: **Scan** (take a photo, fix flagged rows,
confirm), one sheet's page (see or change any answer and its change log),
**Enter by hand** (type a sheet ID for a sheet that won't scan). And a CSV download. Data lives in `data/` (database and photos); delete the folder to start over.

Photos are kept only while a sheet is in review. Every scan waits for a TA to
tap **Confirm** (or **Confirm and scan next**), which needs every flagged row
answered. Confirming deletes all images of that sheet (photo, overlay, row
crops, and those of any replaced scan); the answers, the bubble readings and
the change log stay in the database. A sheet that was scanned but never
confirmed keeps its photos. **Retake photo** (on the scan result, before
confirming) drops that scan: the sheet is not scanned again and the camera opens.

Statuses (`yarats/web/status.py`): **Flagged** (rows for a TA), **Ready to
confirm** (read cleanly, only the Confirm tap is left), **Not scanned**, **Done**.
Once every sheet is scanned the scan screen offers **Confirm** instead of
**Confirm and scan next**.

The score is for the lecturer: it is in small print at the bottom of a sheet's
page and in the CSV, not in the lists or on the scan screen.

## Scanning from a phone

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

## Scanned PDFs (at a PC)

A stack of sheets scanned on a printer comes as one PDF. The start page (`/`)
takes one or more PDFs; they are read in the background (about 0.2 s a page) and
the page shows progress. **Sheets** (`/sheets`) then lists every student, by
surname, in sections:

| Section | Meaning | TA work |
| --- | --- | --- |
| Flagged | rows the reader wasn't sure of (also once answered: *Accepted*) | **Review**: one sheet at a time, then *Accept* |
| Clean | every row read automatically | none: finished as it is read |
| Blank | no mark anywhere | none: scores 0 |
| Couldn't read | a page with a sheet, but no readable QR code | pick the student; the page is read again |
| Not scanned | no sheet in any upload | upload it, **Mark as 0**, or **Sheet missing** (score by hand) |
| No sheet | marked 0, a score by hand, or answers entered by hand | undo if the sheet turns up (a scan replaces it anyway) |

The review screen shows what the scanner saw (or the whole page) beside the
rows; flagged rows are open with their reason and a zoomed crop. Keys: `A`–`E`
answer the current row, `0` is Blank, `↑`/`↓` move, `Enter` accepts and opens the
next flagged sheet, `←`/`→` previous and skip.

Page order and orientation don't matter. Back sides are skipped (listed at the
bottom). A sheet scanned again that reads the same changes nothing; one that
reads differently flags only the rows that differ. Images of scanned pages are
kept (closing a RAT, which will delete them, comes with several RATs in the
site). Scan at 300 dpi in grayscale; black-and-white modes erase faint marks.
The blank cut-off and the thresholds are still those calibrated on phone photos
until real scans have been checked.

From the command line, without the site:

```
yarats-scan-pdf scans.pdf --key out/<rat id>_key.json [--json summary.json]
```

### Trying it without a printer

```
python -m tests.demo out/demo --students 60
python -m yarats.web --rat examples/test_example.json \
    --key out/demo/ttm4100-2027v-rat03_key.json --data out/demo/data
```

then upload `out/demo/scans.pdf` on the start page. The demo is a fictional class:
a shuffled two-sided scan with some pages upside down, a few flagged, blank and
missing sheets, and one scuffed QR code.
