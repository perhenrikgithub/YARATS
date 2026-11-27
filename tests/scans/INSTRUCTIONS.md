# The printer-scan testbed: what to do

This testbed checks the reader, and tunes it if needed, on what it will really
get: sheets filled in by hand and scanned on a campus printer. 15 fictional
students, one sheet each, each sheet testing one thing.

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
- *very faint*: A small dot, or one very light stroke, in the bubble.
- *tick*: A tick mark through the bubble, nothing else.
- *x only*: Just an X in the bubble, nothing else on the row.
- *sloppy*: A quick fill that goes over the bubble's edge into the gap beside it (not into the next bubble).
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

## Testbed 02: the baseline in blue ballpoint

Pen: **blue ballpoint pen**.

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
| 5 | **C**, strong | 15 | **A**, strong |
| 6 | **B**, strong | 16 | **E**, strong |
| 7 | **A**, strong | 17 | **A**, strong |
| 8 | **D**, strong | 18 | **B**, strong |
| 9 | **A**, strong | 19 | **C**, strong |
| 10 | **D**, strong | 20 | **B**, strong |

## Testbed 04: light marks: two or three thin strokes

Pen: **blue ballpoint pen**.

*faint*: Two or three light, thin strokes in the bubble, little pressure.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **B**, faint | 11 | **A**, faint |
| 2 | **C**, faint | 12 | **A**, faint |
| 3 | **B**, faint | 13 | **B**, faint |
| 4 | **A**, faint | 14 | **A**, faint |
| 5 | **A**, faint | 15 | **B**, faint |
| 6 | **C**, faint | 16 | **C**, faint |
| 7 | **D**, faint | 17 | **B**, faint |
| 8 | **C**, faint | 18 | **C**, faint |
| 9 | **D**, faint | 19 | **D**, faint |
| 10 | **C**, faint | 20 | **E**, faint |

## Testbed 05: pencil, a normal fill

Pen: **pencil**.

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **C**, normal | 11 | **A**, normal |
| 2 | **C**, normal | 12 | **B**, normal |
| 3 | **C**, normal | 13 | **C**, normal |
| 4 | **A**, normal | 14 | **D**, normal |
| 5 | **B**, normal | 15 | **A**, normal |
| 6 | **D**, normal | 16 | **B**, normal |
| 7 | **C**, normal | 17 | **B**, normal |
| 8 | **B**, normal | 18 | **D**, normal |
| 9 | **A**, normal | 19 | **A**, normal |
| 10 | **A**, normal | 20 | **B**, normal |

## Testbed 06: light pencil, and three changed answers

Pen: **pencil**.

*faint*: Two or three light, thin strokes in the bubble, little pressure. *changed*: Fill the first bubble normally, then draw an X in the second and write its letter to the right of the row (as the legend on the sheet shows).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **C**, faint | 11 | **C**, faint |
| 2 | **D**, faint | 12 | **C**, faint |
| 3 | **B**, faint | 13 | **D**, faint |
| 4 | fill **C**, then X in **D** and write D beside the row | 14 | **C**, faint |
| 5 | **D**, faint | 15 | **B**, faint |
| 6 | **A**, faint | 16 | fill **A**, then X in **B** and write B beside the row |
| 7 | **B**, faint | 17 | **D**, faint |
| 8 | **E**, faint | 18 | **A**, faint |
| 9 | **D**, faint | 19 | **B**, faint |
| 10 | fill **A**, then X in **B** and write B beside the row | 20 | **C**, faint |

## Testbed 07: wet ink from a roller pen

Pen: **blue Q-Connect ink roller**.

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, normal | 11 | **A**, normal |
| 2 | **B**, normal | 12 | **D**, normal |
| 3 | **B**, normal | 13 | **A**, normal |
| 4 | **B**, normal | 14 | **B**, normal |
| 5 | **C**, normal | 15 | **A**, normal |
| 6 | **B**, normal | 16 | **D**, normal |
| 7 | **E**, normal | 17 | **A**, normal |
| 8 | **A**, normal | 18 | **B**, normal |
| 9 | **B**, normal | 19 | **C**, normal |
| 10 | **C**, normal | 20 | **D**, normal |

## Testbed 08: roller ink blacked in, which may show through the paper

Pen: **blue Q-Connect ink roller**.

*strong*: Black the bubble in completely, pressing hard.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **B**, strong | 11 | **B**, strong |
| 2 | **C**, strong | 12 | **A**, strong |
| 3 | **D**, strong | 13 | **B**, strong |
| 4 | **C**, strong | 14 | **C**, strong |
| 5 | **B**, strong | 15 | **D**, strong |
| 6 | **C**, strong | 16 | **A**, strong |
| 7 | **D**, strong | 17 | **B**, strong |
| 8 | **B**, strong | 18 | **C**, strong |
| 9 | **C**, strong | 19 | **C**, strong |
| 10 | **C**, strong | 20 | **D**, strong |

## Testbed 09: changed answers (one bubble filled, X in another)

Pen: **black Pilot Hi-Tecpoint V7**.

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it). *changed*: Fill the first bubble normally, then draw an X in the second and write its letter to the right of the row (as the legend on the sheet shows).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, normal | 11 | **A**, normal |
| 2 | fill **B**, then X in **A** and write A beside the row | 12 | fill **A**, then X in **B** and write B beside the row |
| 3 | **A**, normal | 13 | **C**, normal |
| 4 | fill **B**, then X in **C** and write C beside the row | 14 | fill **B**, then X in **A** and write A beside the row |
| 5 | **C**, normal | 15 | **A**, normal |
| 6 | fill **D**, then X in **A** and write A beside the row | 16 | fill **A**, then X in **B** and write B beside the row |
| 7 | **A**, normal | 17 | **C**, normal |
| 8 | fill **C**, then X in **D** and write D beside the row | 18 | **D**, normal |
| 9 | **D**, normal | 19 | **A**, normal |
| 10 | fill **D**, then X in **A** and write A beside the row | 20 | **E**, normal |

## Testbed 10: two answers on a row, and rows left empty

Pen: **blue ballpoint pen**.

*normal*: Fill the bubble the way you usually would (a quick fill covering most of it). *double*: Fill both bubbles normally. *blank*: Leave the row empty.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **B and C**, both filled | 11 | leave empty |
| 2 | **A**, normal | 12 | **C**, normal |
| 3 | leave empty | 13 | **D and A**, both filled |
| 4 | **C**, normal | 14 | **A**, normal |
| 5 | **A and B**, both filled | 15 | leave empty |
| 6 | **A**, normal | 16 | **C**, normal |
| 7 | leave empty | 17 | **A and B**, both filled |
| 8 | **C**, normal | 18 | **B**, normal |
| 9 | **E and A**, both filled | 19 | leave empty |
| 10 | **A**, normal | 20 | **C**, normal |

## Testbed 11: the hard ones: dots, ticks and a lone X

Pen: **black Pilot Hi-Tecpoint V7**.

*very faint*: A small dot, or one very light stroke, in the bubble. *tick*: A tick mark through the bubble, nothing else. *x only*: Just an X in the bubble, nothing else on the row.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, very faint | 11 | **C**, tick |
| 2 | **B**, tick | 12 | **D**, x only |
| 3 | **A**, x only | 13 | **A**, very faint |
| 4 | **A**, very faint | 14 | **B**, tick |
| 5 | **B**, tick | 15 | **A**, x only |
| 6 | **C**, x only | 16 | **D**, very faint |
| 7 | **C**, very faint | 17 | **A**, tick |
| 8 | **B**, tick | 18 | **E**, x only |
| 9 | **A**, x only | 19 | **A**, very faint |
| 10 | **B**, very faint | 20 | **B**, tick |

## Testbed 12: nothing at all: a sheet handed in empty

Pen: **none**.
Don't write anything on it. It still goes in the stack.

## Testbed 13: a usual student, scanned upside down

Pen: **black Pilot Hi-Tecpoint V7**.
**Put this sheet into the stack upside down (turned 180 degrees).**

*strong*: Black the bubble in completely, pressing hard. *normal*: Fill the bubble the way you usually would (a quick fill covering most of it). *faint*: Two or three light, thin strokes in the bubble, little pressure. *very faint*: A small dot, or one very light stroke, in the bubble. *changed*: Fill the first bubble normally, then draw an X in the second and write its letter to the right of the row (as the legend on the sheet shows). *blank*: Leave the row empty.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **C**, normal | 11 | **A**, normal |
| 2 | **D**, normal | 12 | **B**, faint |
| 3 | fill **B**, then X in **C** and write C beside the row | 13 | **C**, normal |
| 4 | **B**, normal | 14 | **C**, normal |
| 5 | **A**, normal | 15 | **D**, normal |
| 6 | **D**, normal | 16 | **E**, normal |
| 7 | **C**, normal | 17 | **A**, strong |
| 8 | leave empty | 18 | **D**, normal |
| 9 | **C**, normal | 19 | **C**, normal |
| 10 | **D**, normal | 20 | **B**, very faint |

## Testbed 14: a usual student, folded

Pen: **blue ballpoint pen**.
**Fold this sheet in four, then unfold it, before it goes into the stack.**

*strong*: Black the bubble in completely, pressing hard. *normal*: Fill the bubble the way you usually would (a quick fill covering most of it). *faint*: Two or three light, thin strokes in the bubble, little pressure. *double*: Fill both bubbles normally.

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **D**, normal | 11 | **B**, normal |
| 2 | **A**, strong | 12 | **C**, normal |
| 3 | **B**, normal | 13 | **C**, normal |
| 4 | **D**, normal | 14 | **A**, normal |
| 5 | **D**, normal | 15 | **B**, faint |
| 6 | **A**, strong | 16 | **A**, normal |
| 7 | **B**, normal | 17 | **B**, normal |
| 8 | **C**, normal | 18 | **A**, normal |
| 9 | **C**, normal | 19 | **A**, normal |
| 10 | **A and B**, both filled | 20 | **C**, normal |

## Testbed 15: quick fills that go over the edge of the bubble

Pen: **blue Q-Connect ink roller**.

*sloppy*: A quick fill that goes over the bubble's edge into the gap beside it (not into the next bubble).

| Row | Mark | Row | Mark |
| ---: | --- | ---: | --- |
| 1 | **A**, sloppy | 11 | **C**, sloppy |
| 2 | **B**, sloppy | 12 | **A**, sloppy |
| 3 | **A**, sloppy | 13 | **A**, sloppy |
| 4 | **E**, sloppy | 14 | **B**, sloppy |
| 5 | **A**, sloppy | 15 | **C**, sloppy |
| 6 | **B**, sloppy | 16 | **B**, sloppy |
| 7 | **C**, sloppy | 17 | **A**, sloppy |
| 8 | **D**, sloppy | 18 | **B**, sloppy |
| 9 | **E**, sloppy | 19 | **B**, sloppy |
| 10 | **B**, sloppy | 20 | **B**, sloppy |

## 3. Scan

1. Put all 15 sheets in one stack, **in any order** (shuffle them). Remove staples.
   Testbed 13 goes in upside down, Testbed 14 folded and unfolded (see above).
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
