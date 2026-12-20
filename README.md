# YARATS | Yet Another RAT System

YARATS runs Readiness Assurance Tests (RATs) for team-based learning courses (<a href="https://en.wikipedia.org/wiki/Team-based_learning">TBL on Wikipedia</a>). Students take
the individual test (iRAT) on a personal paper sheet and the team test (tRAT) on a phone.
TAs scan the stack on a campus printer, review what the reader/auto-grader wasn't sure of, and
download the scores (to be imported into Canvas or elsewhere).

YARATS was built with AI coding agents and is meant to be maintained by them. See
[docs/ai-development.md](docs/ai-development.md).

<p align="center">
  <img src="docs/images/irat-sheet.png" alt="A printed iRAT sheet: QR code, answer grid and questions" width="330">
  &nbsp;
  <img src="docs/images/course-page.png" alt="A course page: setup steps, upload scans, scores and RATs" width="470">
</p>

## Features

- **Personal iRAT sheets** Each student gets their own A4 sheet with name, team and a QR
  code. Questions and options are shuffled per student.
- **Autograding** Each iRAT sheet is scanned and read by the server. Autograded by OCR with 
  confidence scores. Uncertain answers are flagged for review by a TA.
- **Fast review** Only flagged questions are reviewed. Quickly answered (by TA) from the keyboard. 
- **The tRAT scratch card online (on phones)** Each team scans a QR code and scratches answers
  (no accounts). Only first answers count (no double commit).
- **A RAT editor in the browser** Math (KaTeX), images, live preview, sample sheet, and Markdown 
  import and export.
- **Scores and results** iRAT/tRAT weighting per course, best-n totals, a CSV for Canvas,
  and per-question results as slides (for <a href="https://en.wikipedia.org/wiki/Team-based_learning#Clarification_session">Clarification session</a>).
- **Courses and roles** Course admins and TAs per course. Archiving a course
  keeps its questions and deletes its students' data.
- **Backup** Auto backup, and iRAT scores can be recovered from the paper
  sheets alone if the server and its backups are lost.

<p align="center">
  <img src="docs/images/review-what-was-seen.png" alt="What the scanner saw: a student's answer grid with two marks on questions 2 and 5, both flagged" width="320">
  &nbsp;
  <img src="docs/images/review-focus.png" alt="Manual review of the same sheet: the flagged rows zoomed in, with buttons for each option and Blank" width="300">
</p>
<p align="center"><em>Review: what the scanner saw (left), and a TA settling the flagged questions (right).</em></p>

## Quick start

Needs Python 3.10+ and `pdflatex` (TeX Live or MacTeX).

```sh
pip install -e ".[dev]"
yarats-web adduser you@example.com --name "Your Name" --site-admin   # the first account
yarats-web                                                           # http://localhost:8000/
```

To see everything at once, build the demo (three courses, six accounts, RATs at every
stage) and follow its story in [demo/DEMO_README.md](demo/DEMO_README.md):

```sh
python -m demo.make_demo                                 # into out/demo, a few minutes
yarats-web --data out/demo --host 0.0.0.0 --port 8001
```

The command-line tools (`yarats-build`, `yarats-scan-pdf`) are described in
[docs/website.md](docs/website.md).

## Documentation

| Topic | Read |
|---|---|
| Using the site | [docs/website.md](docs/website.md) (there is also a *Help* tab on the site) |
| Running it on a server | [docs/deploy.md](docs/deploy.md) |
| Changing and maintaining it | [docs/ai-development.md](docs/ai-development.md) |
| Testsuite | [tests/README.md](tests/README.md) |
| RAT files, rosters, answer keys | [docs/rat-file-format.md](docs/rat-file-format.md) |
| The sheet layout design and how it is read | [docs/sheet-layout.md](docs/sheet-layout.md) |
| Canvas in and out | [docs/canvas.md](docs/canvas.md) |
| Recovery | [recovery/README.md](recovery/README.md) |
| Why it is built this way | [docs/decisions.md](docs/decisions.md) |
| What may come next | [docs/roadmap.md](docs/roadmap.md) |
