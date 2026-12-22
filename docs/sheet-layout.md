# Sheet layout (v2) and how it is read

## Front of the sheet (left column)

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
  - `borderline`: a bubble's darkness is within the margin of a cut-off.
  - `unstable`: the row read differently when the sheet was fitted from each
    set of three of the four corner markers.
  - `rescan`: the sheet was scanned again and this row read differently.
- Questions fill the rest of the left column, the right column, the back and, in a long RAT,
  more A4 sheets, whose pages have the student's name, team and page number in the top margin.
- Change geometry only in `yarats-irat.sty`; `layout.py` reads it from there.
- Layout versions: the answer key records the layout its sheets were printed
  with, and the scanner reads each one with that geometry. v1 (until 2026-11-16)
  had a 3 mm gap after row 5; v1 sheets still
  scan. If a change moves anything the scanner reads, raise `\irat@layout` in the
  .sty and add the old values to `LEGACY` in `layout.py`.

## The sheet's QR code

`Y2:<sheet id>.<blob>` since 2026-12-15, `Y1:<sheet id>` before; both scan. The blob is
the sheet's answer key, encrypted with a public key (format and reasons in `yarats/qrkey.py`), so sheets
can be scored without the database (`recovery/recover.py`, [recovery/README.md](../recovery/README.md)). The whole text is in
the QR alphanumeric set; the code is made in Python (error correction Q) and drawn by
LaTeX in the same 20 mm box as before, so the layout did not change: with 20 questions
it is a version 8 code (0.41 mm modules), read from simulated 200 and 300 dpi scans.
The reader looks again at the QR from the scanned image at 20 px/mm when the flattened
sheet (10 px/mm) doesn't give it (`scan.read.qr_text`).

## Thresholds and calibration

A bubble's darkness is measured on its inner disk, relative to the sheet's empty
level (the 25th percentile of all its bubbles). Above `filled` (0.03) it is a
mark, above `uncertain` (0.015) something is there, and within `margin` (0.008)
of either cut-off the row goes to the TA as borderline. The values are
`yarats.scan.rules.Thresholds`, calibrated on 2026-11-27 on the printer-scan
testbed: on a campus printer at 300 dpi greyscale, empty bubbles stay within
+0.002 and the lightest pencil stroke reads 0.045. (The first thresholds, 0.10 /
0.06 / 0.02, came from phone photos, which are far noisier.)

The testbed is `tests/scans`: sheets filled in by hand as `INSTRUCTIONS.md` says
(made by `make_testbed.py`), scanned into `testbed_scan.pdf`, with what was marked
in `expected.json` (format in `yarats/scan/calibrate.py`). Then

```
python -m yarats.scan.calibrate          # tests/scans, or another folder like it
```

It prints every row (expected, read, darkness) and the darkness range per kind
of mark (strong, normal, faint, very faint, tick, X, empty, …).
`tests/test_printer_scans.py` checks the rules on the scan, and `tests/test_golden.py`
pins every number (`tests/scans/golden.json`), so a
restructuring of the reader can't change a reading unnoticed (regenerate with
`YARATS_UPDATE_GOLDEN=1` when a change is meant to).
