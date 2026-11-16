# TA scanning app: UX plan

Who: TAs scanning iRAT sheets with a phone, in or right after class.
What they need to see is *what to do next*. Scores are for the lecturer (and
Canvas); a TA may see them, but they are never in a prominent place.

Last updated 2026-11-16.

## Principles

- One obvious next action on every screen (scan, fix a row, confirm).
- Every scan is confirmed by a TA; confirming deletes the photos.
- A sheet's status says what is left: **Needs TA** (flagged rows), **Ready to
  confirm** (read cleanly, only the Confirm tap is left), **Done**, **Not scanned**.
- Scores live in small print at the bottom of a sheet's page and in the CSV.

## Done

Sheet (layout v2; v1 sheets still scan, the answer key says which layout):

- [x] "Needs manual review" bubble removed. A changed answer (filled bubble + X)
      always reaches the TA as a row with more than one mark.
- [x] Legend with an example row per rule: one filled bubble of four; and old
      answer filled, X in the new one, its letter written beside the row.
      Everything inside the marker frame.
- [x] Sheet ID under the QR code in a smaller font; legend moved up.
- [x] No gap between Q5 and Q6.

App:

- [x] "Needs TA" only for sheets with flagged rows; "Ready to confirm" for clean ones.
- [x] Score moved out of the header, the scan screen and the sheet list.
- [x] When every sheet is scanned, the scan screen offers **Confirm**, not
      **Confirm and scan next**; after the last confirm it links to the sheets.
- [x] **Retake photo** on the scan result (while the sheet is unconfirmed): the
      scan is dropped, the sheet counts as not scanned, and the camera opens as
      for any first photo. If the camera is cancelled, the screen says the photo
      was discarded. The change log notes "scan discarded (retake)".

## Planned: Dashboard

The start page (`/`) becomes the **Dashboard**. Today's Sheets page moves to
`/sheets` as a plain list. The three tabs (Scan, Sheets, Enter by hand) are
replaced by the Dashboard's buttons plus a way back to it from every page
(the YARATS name in the top bar, as now).

### Progress card (top)

Depends on the state of the active RAT:

| State | Card |
| --- | --- |
| No active RAT | **Nothing to do now.** Optionally: "Next: RAT 4, 23 Nov". No buttons below except *See all sheets* of the last RAT. |
| Scanning in progress | Progress bar and "6 of 17 sheets scanned · 11 waiting". Below it, only when non-zero: "2 need a TA", "3 to confirm" (each a link to the filtered list). |
| All scanned, some left to fix or confirm | Full bar, "All 17 scanned", then "2 need a TA" / "3 to confirm" as above. |
| All scanned and confirmed | **All done.** "All 17 sheets scanned and confirmed." A short congratulation; stays until the next RAT becomes active. |

### Buttons (below the card, full width, thumb-sized)

1. **Scan** (primary, largest): opens the camera directly (same as the Scan
   page's Take photo button) and continues on the scan screen.
2. **Enter manually**: the Enter by hand page, unchanged (see below).
3. **See all sheets**: the list of every sheet (see below).

When the RAT is fully scanned, **Scan** becomes secondary (a sheet can still be
re-scanned to replace it) and **See all sheets** becomes primary if anything
needs a TA.

### Enter manually (existing page, keep as is)

- A card with a **Sheet ID** field ("Printed under the QR code, e.g.
  7K3F-9QX2-M"; older sheets have it beside the QR) and an **Open** button.
  Dashes and case don't matter; an invalid or unknown ID shows an error under
  the field.
- "Or pick a student who hasn't been scanned": a list of unscanned students
  (name, team, sheet ID), each opening that sheet. When all are scanned:
  "Every sheet has been scanned."
- On the sheet page, the TA taps an answer (A–E or Blank) for each question.

### See all sheets (today's Sheets page without its top part)

- No counter tiles and no scan button: just the list.
- Each row: name, team and student number, and a status badge (Needs TA /
  Ready to confirm / Not scanned / Done). No scores.
- Order: Needs TA, Ready to confirm, Not scanned, Done; within each, by team, then name.
- Tapping a row opens the sheet page (answers, flagged rows, Confirm, change log).
- The CSV download (for the lecturer) stays, as a small link at the bottom.

## Open questions

- **What makes a RAT active?** Today the server runs one RAT given on the
  command line. Options: the RAT's date is today (or within N days); or the
  lecturer starts and ends it. Needed for the "Nothing to do now" state.
- **How long does "All done" show?** Until the next RAT is active, or e.g. 24 h.
- **Search in See all sheets** (by name or student number), for 100+ students.
- **Filters** from the dashboard links ("2 need a TA") - a query parameter on
  `/sheets`, e.g. `/sheets?status=needs_ta`.
- **Lecturer view** (scores, Canvas upload) as its own page, separate from the
  TA flow.
