# The printer-scan testbed: what to do

This testbed checks the reader, and tunes it if needed, on what it will really
get: sheets filled in by hand and scanned on a campus printer. 15 fictional
students, one sheet each: 01 to 10 filled in, each testing one thing; 11 to 14 handed
in empty; 15 not handed in.

## 1. Print

Print **`tests/scans/testbed_sheets.pdf`** (30 pages: 15 sheets, two-sided), on the
printer and settings you would use for a class: **two-sided, black and white, A4,
actual size (no "fit to page")**. Don't build the sheets again: the answer key in
`testbed_key.json` belongs to this PDF. (Running `make_testbed.py` again keeps them
and only rewrites this file and expected.json.)

## 2. Fill in

You need: black Pilot Hi-Tecpoint V7, blue Q-Connect ink roller, blue ballpoint pen, pencil. Each sheet names its pen.

Every sheet below says its pen and, per row, which printed letter to mark and how.
Rows are the printed question numbers, letters the printed letters above the
bubbles: each sheet has its own order, so the tables differ. Mark only what the
table says; the question text doesn't matter.

The kinds of mark:
- *strong*: Black the bubble in completely, pressing hard.
- *normal*: Fill the bubble the way you usually would (a quick fill covering most of it).
- *faint*: Two or three light, thin strokes in the bubble, little pressure.
- *double*: Fill both bubbles normally.
- *changed*: Fill the first bubble normally, then draw an X in the second and write its letter to the right of the row (as the legend on the sheet shows).
- *blank*: Leave the row empty.


## Testbed 01: the baseline: a normal fill on every row

Pen: **black Pilot Hi-Tecpoint V7**.

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **C**, normal | 11 | **A**, normal |
| 2 | **D**, normal | 12 | **D**, normal |
| 3 | **B**, normal | 13 | **C**, normal |
| 4 | **C**, normal | 14 | **B**, normal |
| 5 | **B**, normal | 15 | **B**, normal |
| 6 | **D**, normal | 16 | **B**, normal |
| 7 | **A**, normal | 17 | **A**, normal |
| 8 | **E**, normal | 18 | **B**, normal |
| 9 | **C**, normal | 19 | **A**, normal |
| 10 | **C**, normal | 20 | **B**, normal |

## Testbed 02: the baseline in blue roller ink

Pen: **blue Q-Connect ink roller**.

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **D**, normal | 11 | **B**, normal |
| 2 | **E**, normal | 12 | **C**, normal |
| 3 | **A**, normal | 13 | **D**, normal |
| 4 | **C**, normal | 14 | **B**, normal |
| 5 | **C**, normal | 15 | **C**, normal |
| 6 | **A**, normal | 16 | **C**, normal |
| 7 | **A**, normal | 17 | **B**, normal |
| 8 | **A**, normal | 18 | **A**, normal |
| 9 | **C**, normal | 19 | **B**, normal |
| 10 | **A**, normal | 20 | **C**, normal |

## Testbed 03: every bubble blacked in completely

Pen: **black Pilot Hi-Tecpoint V7**.

*strong*: Black the bubble in completely, pressing hard.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, strong | 11 | **C**, strong |
| 2 | **C**, strong | 12 | **D**, strong |
| 3 | **C**, strong | 13 | **B**, strong |
| 4 | **C**, strong | 14 | **C**, strong |
| 5 | **B**, strong | 15 | **A**, strong |
| 6 | **A**, strong | 16 | **E**, strong |
| 7 | **D**, strong | 17 | **A**, strong |
| 8 | **D**, strong | 18 | **B**, strong |
| 9 | **A**, strong | 19 | **C**, strong |
| 10 | **D**, strong | 20 | **B**, strong |

## Testbed 04: light marks: two or three thin strokes

Pen: **blue ballpoint pen**.
Pattern: **A on rows 1 to 5, B on 6 to 10, C on 11 to 15, D on 16 to 20**. A row too short for its letter: its rightmost bubble (marked *last* below).

*faint*: Two or three light, thin strokes in the bubble, little pressure.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, faint | 11 | **C**, faint |
| 2 | **A**, faint | 12 | **C**, faint |
| 3 | **A**, faint | 13 | **C**, faint |
| 4 | **A**, faint | 14 | **B**, faint *last* |
| 5 | **A**, faint | 15 | **C**, faint |
| 6 | **B**, faint | 16 | **C**, faint *last* |
| 7 | **B**, faint | 17 | **D**, faint |
| 8 | **B**, faint | 18 | **D**, faint |
| 9 | **B**, faint | 19 | **D**, faint |
| 10 | **B**, faint | 20 | **D**, faint |

## Testbed 05: pencil, a normal fill

Pen: **pencil**.
Pattern: **A, B, C, D, A, B, C, D, … down the rows**. A row too short for its letter: its rightmost bubble (marked *last* below).

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, normal | 11 | **C**, normal |
| 2 | **B**, normal | 12 | **D**, normal |
| 3 | **C**, normal | 13 | **A**, normal |
| 4 | **C**, normal *last* | 14 | **B**, normal |
| 5 | **A**, normal | 15 | **C**, normal |
| 6 | **B**, normal | 16 | **D**, normal |
| 7 | **C**, normal | 17 | **A**, normal |
| 8 | **B**, normal *last* | 18 | **B**, normal |
| 9 | **A**, normal | 19 | **C**, normal |
| 10 | **B**, normal | 20 | **D**, normal |

## Testbed 06: light pencil, and three changed answers

Pen: **pencil**.
Pattern: **A on rows 1 to 5, B on 6 to 10, C on 11 to 15, D on 16 to 20**. A row too short for its letter: its rightmost bubble (marked *last* below).

*faint*: Two or three light, thin strokes in the bubble, little pressure. *changed*: Fill the first bubble normally, then draw an X in the second and write its letter to the right of the row (as the legend on the sheet shows).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, faint | 11 | **C**, faint |
| 2 | **A**, faint | 12 | **C**, faint |
| 3 | **A**, faint | 13 | **C**, faint |
| 4 | fill **A**, then X in **B** and write B beside the row | 14 | **C**, faint |
| 5 | **A**, faint | 15 | **C**, faint |
| 6 | **B**, faint | 16 | fill **B**, then X in **A** and write A beside the row *last* |
| 7 | **B**, faint | 17 | **D**, faint |
| 8 | **B**, faint | 18 | **C**, faint *last* |
| 9 | **B**, faint | 19 | **D**, faint |
| 10 | fill **B**, then X in **C** and write C beside the row | 20 | **C**, faint *last* |

## Testbed 07: wet ink from a roller pen

Pen: **blue Q-Connect ink roller**.
Pattern: **A, B, C, D, A, B, C, D, … down the rows**. A row too short for its letter: its rightmost bubble (marked *last* below).

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, normal | 11 | **C**, normal |
| 2 | **B**, normal | 12 | **D**, normal |
| 3 | **C**, normal | 13 | **A**, normal |
| 4 | **D**, normal | 14 | **B**, normal |
| 5 | **A**, normal | 15 | **B**, normal *last* |
| 6 | **B**, normal | 16 | **D**, normal |
| 7 | **C**, normal | 17 | **A**, normal |
| 8 | **C**, normal *last* | 18 | **B**, normal |
| 9 | **A**, normal | 19 | **C**, normal |
| 10 | **B**, normal | 20 | **D**, normal |

## Testbed 08: roller ink blacked in, which may show through the paper

Pen: **blue Q-Connect ink roller**.
Pattern: **A on rows 1 to 5, B on 6 to 10, C on 11 to 15, D on 16 to 20**. A row too short for its letter: its rightmost bubble (marked *last* below).

*strong*: Black the bubble in completely, pressing hard.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, strong | 11 | **C**, strong |
| 2 | **A**, strong | 12 | **B**, strong *last* |
| 3 | **A**, strong | 13 | **C**, strong |
| 4 | **A**, strong | 14 | **C**, strong |
| 5 | **A**, strong | 15 | **C**, strong |
| 6 | **B**, strong | 16 | **D**, strong |
| 7 | **B**, strong | 17 | **C**, strong *last* |
| 8 | **B**, strong | 18 | **D**, strong |
| 9 | **B**, strong | 19 | **D**, strong |
| 10 | **B**, strong | 20 | **D**, strong |

## Testbed 09: changed answers (one bubble filled, X in another)

Pen: **black Pilot Hi-Tecpoint V7**.
Pattern: **A, B, C, D, A, B, C, D, … down the rows**. A row too short for its letter: its rightmost bubble (marked *last* below).

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it). *changed*: Fill the first bubble normally, then draw an X in the second and write its letter to the right of the row (as the legend on the sheet shows).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, normal | 11 | **C**, normal |
| 2 | fill **B**, then X in **A** and write A beside the row | 12 | fill **C**, then X in **A** and write A beside the row *last* |
| 3 | **C**, normal | 13 | **A**, normal |
| 4 | fill **D**, then X in **A** and write A beside the row | 14 | fill **B**, then X in **A** and write A beside the row |
| 5 | **A**, normal | 15 | **C**, normal |
| 6 | fill **B**, then X in **C** and write C beside the row | 16 | fill **D**, then X in **E** and write E beside the row |
| 7 | **C**, normal | 17 | **A**, normal |
| 8 | fill **D**, then X in **E** and write E beside the row | 18 | **B**, normal |
| 9 | **A**, normal | 19 | **C**, normal |
| 10 | fill **B**, then X in **C** and write C beside the row | 20 | **D**, normal |

## Testbed 10: two answers on a row, and rows left empty

Pen: **blue ballpoint pen**.
Pattern: **A on rows 1 to 5, B on 6 to 10, C on 11 to 15, D on 16 to 20**. A row too short for its letter: its rightmost bubble (marked *last* below).

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it). *double*: Fill both bubbles normally. *blank*: Leave the row empty.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A and B**, both filled | 11 | leave empty |
| 2 | **A**, normal | 12 | **C**, normal |
| 3 | leave empty | 13 | **C and D**, both filled |
| 4 | **A**, normal | 14 | **C**, normal |
| 5 | **A and B**, both filled | 15 | leave empty |
| 6 | **B**, normal | 16 | **D**, normal |
| 7 | leave empty | 17 | **C and A**, both filled *last* |
| 8 | **B**, normal | 18 | **C**, normal *last* |
| 9 | **B and C**, both filled | 19 | leave empty |
| 10 | **B**, normal | 20 | **D**, normal |

## Testbed 11: handed in empty

Pen: **none**.
Don't write anything on it. It still goes in the stack.

## Testbed 12: handed in empty

Pen: **none**.
Don't write anything on it. It still goes in the stack.

## Testbed 13: handed in empty, scanned upside down

Pen: **none**.
**Put this sheet into the stack upside down (turned 180 degrees).**
Don't write anything on it. It still goes in the stack.

## Testbed 14: handed in empty, folded

Pen: **none**.
**Fold this sheet in four, then unfold it, before it goes into the stack.**
Don't write anything on it. It still goes in the stack.

## Testbed 15: not handed in

**Leave this sheet out of the stack.**

## 3. Scan

1. Put 14 sheets in one stack (all but Testbed 15), **in any order** (shuffle them).
   Remove staples. Testbed 13 goes in upside down, Testbed 14 folded and unfolded.
2. On a campus printer, scan the stack: **300 dpi, grayscale, PDF, two-sided**.
3. If you have time, scan the same stack once more in **black-and-white** (or "text")
   mode. That shows what the wrong setting does. This one is optional.

Note for me: which printer (model, where), the steps on its screen, and how the
file got off the printer (e-mail, USB, a folder). That fills in the *How to scan*
page in the site.

## 4. Hand over

Put the PDF here, with exactly this name:

    tests/scans/testbed_scan.pdf

and the optional black-and-white scan as `tests/scans/testbed_scan_bw.pdf`. Then
tell me. I'll read it, compare every row with `expected.json`, tune the reader if
it needs it, pin the readings in a test, and retire the old phone photos in
`tests/images`.

Keep the paper sheets until that's done, in case a row needs a second look.
