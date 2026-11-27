# RAT files, rosters and answer keys

## RAT file format (`yarats/rat-v1`)

One JSON file per RAT, with the questions it uses:

| Field | Meaning |
| --- | --- |
| `course` | code, name, institution, programme, semester, Canvas course id |
| `rat.id`, `rat.title`, `rat.date` | identification; `title` is printed on the sheet |
| `rat.irat.questions` | question ids in canonical order (1–20) |
| `rat.trat.questions` | `null` = same as the iRAT, or its own list |
| `rat.trat.scoring` | `first_attempt` (1 point if the first scratch is right) |
| `rat.weighting` | `irat` + `trat` = 1, e.g. 0.7 / 0.3 |
| `questions[]` | `id`, `stem`, `options[]` (2–5, each `{id, text}`), `correct` (an option id), `note` (never printed), `image` (a file next to the RAT file) and `image_size` (`small`, `half`, `full`) |
| scoring, set after the RAT | `accepted` (the option ids that give the point, when more than `correct` or another one), `counts` (`false`: the question is left out of points and maximum), `scoring_reason` |

Options have stable ids (`a`, `b`, …) rather than positions, so stored answers
stay valid if an option's text is edited later. Exactly one option is correct.

JSON is the right choice for import/export, backups and tests. Inside the web
app the live data (scans, responses, scratches, the edit log, several TAs at
once) should sit in a database — SQLite is plenty for one course, Postgres if
hosted — with this file format as the way in and out.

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

Font: Palatino with matching math, 11 pt; the scan block uses fixed sizes.
In the web form, KaTeX or MathJax renders the same syntax for the live preview.

## Roster

Either the Canvas group roster export (a `.csv`, see [canvas.md](canvas.md)), or
JSON for tests and offline use: `{"students": [{"id", "name", "student_no", "team"}]}`,
where `team` is a number (1, 2, …). Sheets are printed sorted by team, then name.

## Answer key (`yarats/key-v1`)

Written by `yarats-build` next to the PDF as `<rat id>_key.json`; the scanner and
grading read it (`yarats/key.py`). It says what was printed on each sheet:

| Field | Meaning |
| --- | --- |
| `format` | `yarats/key-v1` (keys written before this field existed load too) |
| `rat_id` | the RAT the sheets belong to; must match the RAT file |
| `layout` | sheet layout the PDF was built with (`v2`; missing = `v1`) |
| `sheets[]` | `sheet_id`, `qr` (QR text), `student` (`id`, `name`, `student_no`, `team`), `seed`, `questions[]` |
| `questions[]` | per printed position: `position`, `question_id`, `options` (option ids in printed order A, B, …) |

Sheet ids are random, so a rebuilt PDF has new ids: always scan with the key
built together with the sheets you printed.
