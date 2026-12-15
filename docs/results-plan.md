# iRAT question results and exports: plan

> **Status 2026-12-14: built** (branch `question-results`): the results page, the easy
> and hard flags with their hover text, every export below, and the results kept when a
> course is archived. Built differently from the first draft: exports run in the request
> (a few seconds), not as a background job; images are PNG plus a PDF of all the figures
> (no SVG, which would have needed another program in the image); the export's options
> aren't remembered per lecturer yet. Not built yet: the per-tag report for a semester
> and a question's results across courses (see *Later*). Decided with the course's lecturer on 2026-12-14: iRAT
> only, English only, blanks left out of the shares, only two flags, no present mode.

Two uses, both iRAT only:

1. **For the lecturer**: how the class answered each question (share per option), to
   spot what needs more time now, or a change next year.
2. **For the students**: a file to show in class or hand out, in the format the
   lecturer uses: PDF (Beamer) slides (the default), PowerPoint, a PDF handout, LaTeX
   source, images or plain data.

Nothing here changes scanning, grading or the Canvas download.

## Rules

- **One source of numbers.** `yarats/stats.py` counts and flags; the results page and
  every export call it. Results are computed, never stored, except the snapshot kept
  when a course is archived.
- **Shares of those who answered.** A question's shares are over the students who chose
  an option on it; TA-confirmed blanks are left out of both counts. Only finished sheets
  count (read, reviewed and accepted, or entered by hand); students without a sheet are
  left out. The page says how many ("27 of 30 sheets finished") and *so far* until all
  are finished.
- **Whole percents, rounded half up, and the flags go by the number shown**: a question
  shown as 90 % is never flagged "> 90 %".
- **Letters students can recognise.** Each student's iRAT had its own letters, so results
  use the order the options were written in: A is the first option written (the tRAT
  team sheet's order by default, and the editor's). The option's text is always beside
  its letter.
- **No names for the class.** Exports hold only the questions and the counts. The item
  matrix (every student's answer) is a separate staff-only CSV.
- **Same math everywhere.** Text goes through `latex_text.to_latex` for LaTeX, PDF and
  images (formulas only with the allowlist), through KaTeX on the page; PowerPoint shows
  a question with a formula as a picture made by LaTeX.

## Flags

| Flag | Rule | Hover text |
| --- | --- | --- |
| Easy | correct share > 90 % | "> 90 % answered correctly" |
| Hard | correct share < 50 % | "< 50 % answered correctly" |

Thresholds and words are `stats.FLAGS`; the hover text is built from the threshold. The
badge uses the site's tooltip (`.tip`, on hover and keyboard focus) and an `aria-label`.
A question that doesn't count (its scoring adjusted) has no flag; a question with
several accepted options counts them all as correct.

## The page: `/rats/<id>/results`

Course staff (TAs and admins), from a *Results* button on the RAT's page (and on an
archived RAT's page when results were kept).

- A sortable table: Q, the question, answered, correct, the most chosen wrong option,
  the flag.
- A card per question: its text (KaTeX), image, and per option a bar with the share and
  the count; the correct option(s) green and ticked.
- The Export form, and two CSVs: every option's count and share, and (staff only, not
  for an archived RAT) every student's answer to every question.

## Exports: `/rats/<id>/results/export`

| Format | What |
| --- | --- |
| PDF slides | the default: Beamer, 16:9 or 4:3, a frame per question |
| PowerPoint | a title slide, then per question its text and options beside a native, editable bar chart; opens in PowerPoint, Keynote, LibreOffice, Google Slides (upload) |
| PDF handout | the same, 4 per landscape A4 page, with the answers shown |
| LaTeX source | zip: `results.tex`, `handout.tex`, `figures/qNN-chart.tex` and `qNN-answer.tex` (plain tikzpictures to `\input` into one's own slides), `yarats-results.sty`, `results.csv` |
| Images | zip: a PNG per question and stage (`qNN-question`, `qNN-chart` or `qNN-answer`), `figures.pdf` |
| Data | CSV (one row per option) or JSON |

Options: which questions (all, hard, easy, chosen), the correct answer (on a second slide,
marked at once, not shown; on a second slide means the first shows the question alone,
since the chart would give the answer away, decided 2026-12-15), the question's text or the chart only, numbers on the bars
(percent, count, both, none), 16:9 or 4:3. The Easy and Hard flags are for the staff: on
the page and in the CSV/JSON data, never on the slides, handout or images (decided
2026-12-14).

## Kept when the course is archived

Archiving deletes the students, sheets and answers. Before that, `courses.py` stores
each printed or closed RAT's snapshot in `rats.results` (migration 0014): the count per
option of each iRAT question, the number of sheets, when. No names, no sheet ids. The
results page and every export then read the snapshot. A RAT archived before this has
none and says so.

## Where it lives

```
yarats/stats.py            tally, question_stats, FLAGS
yarats/report/             model, tables, latex, images, powerpoint
latex/yarats-results.sty   colours and sizes of the slides and charts
yarats/web/stats.py        results (live or snapshot), snapshot, answer_matrix
yarats/web/statpages.py    the routes
yarats/web/templates/results.html
```

New dependency: python-pptx (with lxml, Pillow and XlsxWriter), in the `web` extra and
pinned in `deploy/constraints.txt`. The LaTeX packages (beamer, pgfplots, standalone)
are already in the image's TeX Live.

## Later

- **A question's results across years** and **a per-tag report for a semester**. A copy
  already carries each question's `history` of scoring changes (`ratdoc.copied_question`,
  shown in the editor); the copy could add the source RAT's results to it the same way
  ("TTM4100 2026V · RAT 3: 41 % correct, hard"), from the live results or the snapshot.
- Remember the export's options per lecturer.
- The tRAT's per-question results in the same page (the live view has its own counts).
