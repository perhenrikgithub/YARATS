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

Pages: **Scan** (take a photo, fix flagged rows, confirm), **Sheets**
(progress and every student; tap one to see or change any answer and its change
log), **Enter by hand** (type a sheet ID for a sheet that won't scan), and a CSV
download. Data lives in `data/` (database and photos); delete the folder to start over.

Photos are kept only while a sheet is in review. Every scan waits for a TA to
tap **Confirm** (or **Confirm and scan next**), which needs every flagged row
answered. Confirming deletes all images of that sheet (photo, overlay, row
crops, and those of any replaced scan); the answers, the bubble readings and
the change log stay in the database. A sheet that was scanned but never
confirmed keeps its photos. **Retake photo** (on the scan result, before
confirming) drops that scan: the sheet is not scanned again and the camera opens.

Statuses (`yarats/web/status.py`): **Needs TA** (flagged rows), **Ready to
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

## Scanned PDFs (command line for now)

A stack of sheets scanned on a printer comes as one PDF. Until the website
takes uploads ([pdf-scanning-plan.md](pdf-scanning-plan.md), phase 1), read it
from the command line:

```
yarats-scan-pdf scans.pdf --key out/<rat id>_key.json [--json summary.json]
```

It prints the sheets as **Flagged** (rows for a TA), **Clean** and **Blank** (no
mark anywhere: scores 0), then pages it couldn't read, sheets that aren't in the
key, pages without a sheet (back sides), sheets scanned more than once, and
students whose sheet wasn't in the PDF. Page order and orientation don't matter.
Scan at 300 dpi in grayscale; black-and-white modes erase faint marks. Reading
takes about 0.2 s a page. The blank cut-off and the thresholds are still those
calibrated on phone photos until real scans have been checked (phase 4).
