# RAT files, rosters and answer keys

## RAT file format (`yarats/rat-v1`)

A RAT is stored as one JSON document: in the site, in the `rats` table (written by
the editor); on the command line and in the tests, as a file. Staff write RATs in
the editor or as Markdown ([ratmd.py](../yarats/ratmd.py), help page
`/help/markdown`), which becomes the same document. The fields:

| Field | Meaning |
| --- | --- |
| `course` | code, semester, name (older files also have institution, programme and a Canvas course id, which are ignored) |
| `rat.id`, `rat.number`, `rat.topic`, `rat.date` | identification. `rat.title` ("RAT 4 · Transport layer", from number and topic) is printed on the sheet; a file without `number` has only `title` |
| `rat.irat.questions` | question ids in canonical order (1–20) |
| `rat.trat.questions` | the tRAT's questions, in order (`null`: the iRAT's). A question may be on one of them only; the file's `questions` keep the order they were written in |
| `rat.trat.scoring`, `rat.weighting` | checked when a file is read (the weights must add up to 1); the course's settings decide the weighting |
| `questions[]` | `id`, `stem`, `options[]` (2–5, each `{id, text}`), `correct` (an option id), `note` (never printed), `image` (a file name: in the site under `data/images/<rat id>/`, on the command line next to the RAT file; printed as wide as the column), `tags` (unused) |
| scoring, set after the RAT | `accepted` (the option ids that give the point, when more than `correct` or another one), `counts` (`false`: the question is left out of points and maximum), `scoring_reason` |

Options have stable ids (`a`, `b`, …) rather than positions, so stored answers
stay valid if an option's text is edited later. Exactly one option is `correct`;
after the RAT, `accepted` can let more than one give the point.

The live data (students, sheets, scans, answers, change logs) is in the site's
SQLite database, beside the RAT documents.

## Writing questions

Plain text with LaTeX-style math: `If $R = \frac{1}{2}$ and $k = 4$, then $n$ is`.
`$...$` / `\(...\)` inline, `$$...$$` / `\[...\]` display, `\$` for a dollar sign.
Everything outside math is escaped automatically, so `%`, `&`, `_` and `#` are safe.
Outside math, `**bold**`, `*italic*` and `` `code` `` work; `\*` and `` \` `` are a
literal `*` and `` ` ``.
`\mathbb`, `\cancel` and the usual AMS symbols are available. Chemical formulas
can be written `\ce{H2O}`; that command needs the LaTeX package `mhchem`, which
full MacTeX includes. Without it the sheets still build and `\ce{...}` prints as
plain upright text.

A formula may only use the commands the editor's preview (KaTeX) knows, without those
that program TeX or reach files (`\def`, `\newcommand`, `\href`, ...; the list is
`yarats/math_commands.py`), plus gensymb's `\celsius`, `\ohm`, `\micro`,
`\perthousand`; `\begin`/`\end` only with `array`, the `matrix` family, `cases`,
`aligned`, `alignedat`, `gathered`, `split` or `subarray`. A formula with anything else
(`\input`, TeX's `^^` notation, ...) is printed as written, as plain text, and the editor
lists it as a problem: question text can't make pdflatex read or write files.

Font: Palatino with matching math, 11 pt; the scan block uses fixed sizes.
In the editor, KaTeX (with mhchem) renders the same syntax for the live preview;
*Preview sheet* builds the real thing with LaTeX.

## Roster

Either the Canvas group roster export (a `.csv`, see [canvas.md](canvas.md)), or
JSON for tests and offline use: `{"students": [{"id", "name", "student_no", "team"}]}`,
where `team` is a number (1, 2, …). Sheets are printed sorted by team, then name.

## Answer key (`yarats/key-v1`)

Made with the sheets: in the site, stored in the database when *Build sheets*
runs; on the command line, written by `yarats-build` next to the PDF as
`<rat id>_key.json`. The scanner and grading read it (`yarats/key.py`). It says what was printed on each sheet:

| Field | Meaning |
| --- | --- |
| `format` | `yarats/key-v1` (keys written before this field existed load too) |
| `rat_id` | the RAT the sheets belong to; must match the RAT file |
| `layout` | sheet layout the PDF was built with (`v2`; missing = `v1`) |
| `sheets[]` | `sheet_id`, `qr` (QR text), `student` (`id`, `name`, `student_no`, `team`), `seed`, `questions[]` |
| `questions[]` | per printed position: `position`, `question_id`, `options` (option ids in printed order A, B, …) |

Sheet ids are random, so a rebuilt PDF has new ids: always scan with the key
built together with the sheets you printed.
