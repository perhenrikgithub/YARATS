# Making RATs in the site: plan

> **2026-12-15:** a RAT with built sheets can be deleted too, a day after asking
> (courses.py; *Keep the RAT* undoes it), and once its sheets were downloaded, deleting
> it or going back to draft asks for its number to be typed.
>
> **Status 2026-11-27: done**, all eight steps below. Changed on the way: images
> always fill the column (no sizes), questions can't be moved (every sheet is
> shuffled anyway), and Markdown import came with its own syntax rather than the
> course's files. [scanning.md](scanning.md) describes what exists.

Drafted 2026-11-26. Replaces "The RAT editor" in
[pdf-scanning-plan.md](pdf-scanning-plan.md) (phase 3 there).

Today a RAT gets into the site only as a RAT file (`yarats/rat-v1` JSON), on
*Add a RAT*. This plan replaces that with ways in that are all done in the site:

- **New RAT**: write it in an editor, with a live preview of the math and a
  sample sheet built with the real LaTeX.
- **Copy a RAT** from another course or semester (last year's RAT 3), which
  opens as a draft in the same editor.
- **Import from Markdown**: upload `.md` files (and their images), or `.zip`
  files. Planned to wait for the course's own files; built on 2026-11-27 with its
  own syntax (below).

Uploading a RAT file goes away from the site. The JSON format stays as the way
a RAT is stored, and for the command line and the tests (`yarats-build`,
`yarats-web --rat --key`, `tests/demo.py`).

Not in this plan: the tRAT, a question bank shared between RATs, Canvas.

## What a RAT holds

**The RAT**

| Field | Required | Notes |
| --- | --- | --- |
| Number | yes | The next free number in the course is filled in (RAT 4 after RAT 3). Gives the id: `ttm4100-2027v-rat04`. |
| Topic | no | "Transport layer". The printed title is `RAT 4 · Transport layer`, or `RAT 4` without a topic. |
| Date | no | Printed on the sheet. A RAT with a date ahead shows as *Coming up* on the home page. |

Course code, name and semester come from the course and aren't asked for again.
Gone from what the file has today: institution and programme, points per correct
answer (always 1; scores are in percent), weighting (lives in Canvas), tags,
the tRAT settings (the tRAT uses the iRAT's questions), and the Canvas ids.

**Each question** (1 to 20: the answer grid holds 20)

| Field | Required | Notes |
| --- | --- | --- |
| Text | yes | Plain text with math, as today: `$…$` inline, `$$…$$` display (see [rat-file-format.md](rat-file-format.md)), and `**bold**`, `*italic*` and `` `code` `` (nothing else of Markdown). The same in options. |
| Image | no | One at most, PNG or JPG, between the text and the options, printed as wide as the column. |
| Options | yes | 2 to 5, 4 to start with. Each needs text. No letters and no order: they are shuffled per student. |
| Correct | yes | Exactly one option, marked by clicking its circle. |
| Note | no | For the authors: an explanation, a source, why an option is wrong. Never printed; copied with the RAT. |

Questions are shuffled per student as well, so their order in the editor doesn't
matter either, and they can't be moved.

## Where it starts

On the course page (admins), *Run the course* gets **New RAT** and **Copy a RAT**
in place of *Add a RAT*, and **Import .md / .zip**.

- **New RAT** creates a draft at once (next number, no topic, one empty question)
  and opens the editor. There is no separate "create" form.
- **Copy a RAT** lists the RATs of every course you are admin on, the same
  course code first and newest first ("TTM4100 2026V · RAT 3 · Transport layer ·
  10 questions"), with a look at the questions before choosing. The copy is a
  draft in this course: next number, the same topic, questions, options, images
  and notes, no date. Nothing of the old course's students or scores comes along.
  Any RAT can be copied, drafts too, and RATs of archived courses.
- **Import .md / .zip** takes `.md` files with their images, or `.zip` files, and
  makes each `.md` a draft. One that imports cleanly opens in the editor; otherwise
  a page lists per file what wasn't understood, with line numbers. Problems such as
  a missing correct option don't stop the import; they show in the editor.

Drafts are listed on the course page as today, and on the home page card as
*No sheets yet*. A draft can be deleted; a RAT with sheets can't.

## The editor

```
┌──────────────────────┬───────────────────────────────────────────────────────────┐
│ RAT 4 · Transport    │ RAT 4                                                     │
│ Draft · Saved ✓      │ Number [ 4 ]  Topic [ Transport layer      ]  Date [    ] │
│                      │                                                           │
│ Questions 9 / 20     │ 1 ─────────────────────────────────────────────────── 🗑    │
│  1 ✓ Which layer…    │ ┌───────────────────────────────────────────────────────┐ │
│  2 ✓ A TCP segment…  │ │ If $R = \frac{1}{2}$ and $k = 4$, then $n$ is         │ │
│  3 ! If R = ½ and…   │ └───────────────────────────────────────────────────────┘ │
│  4 ✓ …               │   If R = ½ and k = 4, then n is              (preview)    │
│ [ + Question ]       │   [ + Image ]                                             │
│                      │   ◉ [ 8                    ]  8                           │
│ Problems (1)         │   ○ [ 4                    ]  4                           │
│  3: no correct option│   ○ [ $\infty$             ]  ∞                           │
│                      │   [ + Option ]   Options are shuffled on every sheet.     │
│ [ Preview sheet ]    │                                                           │
│ [ Build sheets ]     │ 2 ─────────────────────────────────────────────────── 🗑    │
│ [ Download .md ]     │ …                                                         │
└──────────────────────┴───────────────────────────────────────────────────────────┘
```

- **One page with every question**, the list on the left as jump links that
  stay in view. At 10 to 20 questions this reads better than one question at a
  time, and the browser's search works across all of it.
- **Under every text field, the preview** rendered with KaTeX (and its mhchem
  extension for `\ce`), as you type. The source stays what is saved; it isn't a
  WYSIWYG editor. An unclosed `$` shows as plain text until it is closed; a
  KaTeX error shows in red under the field.
- **Options**: the circle marks the correct one. Removing the correct option
  leaves the question with a problem until another is marked.
- **Problems** lists everything that stops *Build sheets*, each a link to its
  field: an empty text or option, no correct option, an odd number of `$`, a
  number another RAT has; the editor adds the formulas KaTeX can't read. The question
  list marks each question ✓ or !.
- **Saved as you type**: a second after the last keystroke the whole RAT is
  saved, and the sidebar says *Saving…* / *Saved*. Two admins editing the same
  RAT: the second save gets "changed by Kari a moment ago: reload", rather than
  silently overwriting. A closed tab loses at most that last second.
- **Keys**: Ctrl/⌘+Enter adds a question, and Tab moves through the fields in
  order.
- TAs can open the editor read-only (they print the sheets and may want to see
  the questions). Only admins change anything.

## Preview

Two kinds, because KaTeX and LaTeX don't agree on everything:

- **Live, per field** (KaTeX, in the browser): instant, for typing.
- **Preview sheet** (pdflatex, on the server): one sample sheet, built exactly
  as a student's (for "Sample Student", team 0, the questions and options in the
  order written, a sheet id that is never stored). It takes a few seconds and
  shows beside the editor in the browser's PDF viewer. It answers what only
  LaTeX knows: does every formula compile, and does the sheet fit on its two
  sides? With a tRAT, a sample team sheet follows in the same PDF (the tRAT's
  questions in its order, a QR code that opens nothing), and its length is given
  too (added 2026-12-05). A LaTeX error is shown with the question it came from, when it can be
  found. It also says how long a student's sheet is: "2 pages (one A4 sheet,
  both sides)" or "3 pages: printed as 4 (two A4 sheets)".

A RAT may be longer than one A4 sheet. Every student's sheet starts on a new A4
sheet (a blank page is added after an odd page), so a 3-page RAT is 4 PDF pages
per student, printed two-sided as two A4 sheets. Only the first page has the QR
code and the answer grid; the reader skips the other pages like back sides. The
site's build shows the length too, for every student, since the shuffled order
can move a page break (today only the command-line build mentions it).

## After the sheets are built

| State | What can change |
| --- | --- |
| Draft | Everything. The RAT can be deleted. |
| Sheets built, nothing scanned | Text and images (a typo; the printed sheets keep the old text). Adding, removing or reordering questions or options needs **Edit the questions**, which throws the built sheets away after a confirm; build again afterwards. |
| Answers in | Text and images; and the scoring of a question (step 7: another correct option, more than one accepted, or not counted), which recomputes every score. Nothing is added or removed. |
| Closed | The scoring (step 7), still: a complaint can come after the scores are final. Nothing else. |

Every change after the sheets are built goes in the RAT's change log, with who
and when, like the answers' log, and shows under the editor.

## Adjusting the scoring of a question (step 7)

After a RAT, a question can turn out to be badly worded: the answer key said A,
but B can be argued for too, and the course responsible accepts both. Or a
question is so unclear that it shouldn't count at all. Both are decided per
question, after the sheets are built (scanned or not, closed or not), by the
course's admins:

| Scoring | Who gets the point | Max points |
| --- | --- | --- |
| **Normal** | those who chose the correct option | unchanged |
| **Also accept** B (C, …) | those who chose the correct option *or* any accepted one | unchanged |
| **Doesn't count** | nobody; the question is left out | one less for everyone |

The correct option itself can also be changed (the key was simply wrong): that is
*Also accept* with the old one no longer accepted, so it is the same tool.

- **Where**: in the editor, which is otherwise locked once the sheets are built,
  each question gets a **Scoring** button. It opens the options with a tick box per
  option ("gives the point") and a switch *This question doesn't count*, and a
  required **reason** ("B is also right: 'reliable' wasn't defined"). The question
  then shows a badge (*2 options accepted*, *Doesn't count*), here and in the
  question list.
- **Before saving**, the confirm says what it does: "12 students get a point more;
  scores go from 61 % to 64 % on average". Everything is recomputed at once: the
  sheet list, the review screen, the home page's cards and the scores CSV, which
  then has to go to Canvas again (the RAT's page says so until it is downloaded).
- **The change log** keeps who changed the scoring, when, and why, and the
  reason shows to the course's staff beside the question. Undoing it is another
  change, logged the same way.
- **Doesn't count**: scores are in percent, so a student with 8 of 10 who got the
  dropped question right now has 7 of 9 (78 %), and one who got it wrong 8 of 9
  (89 %). The other policy, *everyone gets the point*, is not offered unless asked
  for (see Still open).
- **Scores entered by hand** (*Sheet missing*) were given out of the old maximum,
  so they aren't changed; the RAT's page lists them after a scoring change: "3
  scores entered by hand were given out of 10 points, now 9: check them".
- **Stored** in the RAT document, per question: `accepted` (option ids that give
  the point; empty = only `correct`) and `counts` (false = left out), with the
  reason. `grading.py` reads them: a row gives the point if its option is
  `correct` or in `accepted`; a question that doesn't count gives no row to the
  max. The printed sheets and the answer key don't change.
- **Review screen**: a TA still answers what is on the paper; the scoring only
  changes the points. A question that doesn't count still needs its row read (it
  may be counted again), but is marked so in the review screen.
- **Later, the tRAT**: the same adjustment will have to apply to the team's
  scratch cards.

## Markdown

Built on 2026-11-27, before the course's own Markdown files were available, with
the syntax below (`yarats/ratmd.py`, `yarats/web/mdfiles.py`; for users:
/help/markdown). **Import .md** on the course page makes a draft; **Download .md**
in the editor gives the same syntax back (a .zip with `figures/` when the RAT has
images). [examples/test_example.md](../examples/test_example.md) is the example RAT
in this syntax. Beyond the sketch: `>` lines are the note, an option continues on
lines indented by two spaces, `<!-- -->` is a comment, and a text line that would
read as a question, option or note starts with `\`. The scoring adjustments are
not in the file.

Changed on 2026-12-02: a top part of fields ended by `---`, and the question's text
on its `##` line (no question numbers).

```markdown
name: Transport layer
date: 2027-02-10
rat_number: 4
---
## Which layer is responsible for end-to-end delivery between processes?

- [ ] Network layer
- [x] Transport layer
- [ ] Link layer
- [ ] Application layer

## If $R = \frac{1}{2}$ and $k = 4$, then $n$ is

![](figures/sliding-window.png)

- [x] 8
- [ ] 4
- [ ] $\infty$
```

- The top part, up to `---`: `name:` (the topic), `date:` and `rat_number:`, each
  optional. Without a number, or with one the course has already, the RAT gets
  the next free one; a download includes it, so it is best left out when
  writing. A `---` line before the fields is accepted too (YAML front matter).
- `## ` starts a question and the rest of the line is its text; lines below it,
  up to the options, continue it. The order is what counts.
- Options are a task list: `- [x]` for the correct one, `- [ ]` for the others.
  This is also how GitHub and Obsidian show a checklist, so the file reads well there.
- Line breaks in the text are kept. Math as in the editor.
- An image is `![](file)`, printed as wide as the column.
  If the file isn't among the uploaded images, the question gets a "missing
  image" problem and the image can be added in the editor.
- Anything the importer doesn't understand is reported with its line number,
  and the rest is still imported.

## How it is built

- **Storage**: a RAT stays one JSON document in `rats.data` (the `rat-v1` format
  without the fields listed as gone above). Everything that builds sheets,
  grades and scans already reads that format, so the editor only has to write
  it. New columns on `rats`: `number`, `revision` (raised on every save; the
  "changed by someone else" check), `updated_by`. Images are files in
  `data/images/<rat id>/` named in the document (no table), deleted with the RAT
  or its course. Questions and options get their own tables only if a
  question bank comes later.
- **Routes**:
  - `POST /courses/<id>/rats/new` creates the draft and opens `/rats/<id>/edit`.
  - `PUT /api/rats/<id>` takes the RAT and the revision it started from,
    validates and saves, and answers with the problems.
  - `POST /api/rats/<id>/images` uploads an image.
  - `POST /rats/<id>/preview` builds the sample sheet, which `GET` then serves.
  - `POST /courses/<id>/rats/copy` copies a RAT (with its images) into the course as a draft.
  - `POST /courses/<id>/rats/import` takes the Markdown (`mdfiles.py`).
  - `GET /rats/<id>/markdown` gives the Markdown back; `GET /courses/<id>/rats/template.md` an empty one.
  - `POST /rats/<id>/delete` removes a draft.
- **Sheets**: images need `\includegraphics` in `yarats-irat.sty` and
  `build_sheets.py` (which ignores `image` today); the build copies the RAT's
  images next to the `.tex`.
- **Front end**: `static/editor.js`, a plain ES module like `desk.js` (the
  front-end decision in pdf-scanning-plan.md). KaTeX with mhchem is bundled into
  the site like Font Awesome, not loaded from a CDN. Tested in jsdom: preview,
  problems, autosave and the conflict message.
- **Text formatting**: `latex_text.py` turns `**…**`, `*…*` and `` `…` `` into
  `\textbf`, `\emph` and `\texttt`, outside math; the editor's preview does the
  same. A test pins that both agree on the tricky cases (`*` in math, `\*`).
- **Markdown**: `yarats/ratmd.py`, both ways (import and export), and a test that
  an export imports back unchanged; the routes in `yarats/web/mdfiles.py`.

## Steps

| # | Step | Done when |
| --- | --- | --- |
| 1 | Server side: draft creation, save with revision and validation, problems, delete a draft; *Add a RAT* (JSON upload) removed | A RAT can be made and changed through the API |
| 2 | The editor: fields, notes, bold/italic/code, KaTeX preview, problems, autosave | A RAT is written in the site and its sheets built without touching a file |
| 3 | Copy a RAT | Last semester's RAT 3 is this semester's draft RAT 3 in two clicks |
| 4 | Preview sheet, and the page count (also on *Build sheets*) | LaTeX errors and a sheet's length show before printing |
| 5 | Images: upload, in the preview and on the sheets | A question with a figure prints and scans |
| 6 | Changes after the sheets are built: the locks, fixing text, the change log | A typo found after printing is fixed in the site, logged |
| 7 | Adjusting the scoring of a question: another correct option, more than one accepted, or not counted, with a reason | Accepting B as well as A after scanning rescores the class, logged with the reason; a question that doesn't count is left out of every student's max |
| 8 | Markdown import and export (2026-11-27) | A downloaded RAT imports back the same |

Steps 1 and 2 together replace *Add a RAT*; the rest can follow in any order.

**Status 2026-11-27: steps 1 to 8 are done.**
Images: PNG or JPG, one per question, printed as wide as the column (sizes dropped 2026-11-27),
kept in `data/images/<rat id>/`; copied with the RAT, kept when its course is archived.

Before that the same day: steps 1 to 4. *New RAT* and the editor replace
*Add a RAT*; RAT files only come in from the command line (`yarats-web --rat --key`,
tests, the demo). *Copy a RAT* lists the RATs of every course you are admin on
(archived ones too). *Preview sheet* builds one sample sheet at once and says how
long it is; a LaTeX error names its question when LaTeX gives a line. The RAT's
page says how long the built sheets are (from LaTeX's warning per sheet that runs
over one A4 sheet). Left: images (step 5) and fixing text after the sheets are
built (step 6: until then the questions are locked once built).

## Decided on 2026-11-26

- Text: `**bold**`, `*italic*` and `` `code` `` work, in the editor and on the sheets.
- Markdown import waited for the course's Markdown files; built on 2026-11-27 with
  its own syntax instead (the course's files may need converting to it).
- RATs can be copied from other courses and semesters.
- Each question has a note that is never printed.
- A RAT may run over one A4 sheet; the preview and the build say how long it is.
- A course ends by being **archived** (its RATs kept for copying, its students'
  data deleted) or **deleted** (everything). Built on 2026-11-26, see
  [scanning.md](scanning.md); *Copy a RAT* copies from archived courses too.
- Step 7 (asked for 2026-11-26): after the RAT, a question's scoring can be
  adjusted: more than one option accepted, or the question not counted. A question
  that doesn't count is left out of the maximum (not a free point for everyone).

## Still open

- Nothing for now.
