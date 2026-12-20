# YARATS | Yet Another RAT System

YARATS runs Readiness Assurance Tests (RATs) for team-based learning courses (<a href="https://en.wikipedia.org/wiki/Team-based_learning">TBL on Wikipedia</a>). Students take
the individual test (iRAT) on a personal paper sheet and the team test (tRAT) on a phone.
TAs scan the stack on a campus printer, check what the reader wasn't sure of, and
download the scores for Canvas.

YARATS was built with AI coding agents and is meant to be maintained by them. See
[docs/ai-development.md](docs/ai-development.md).

<p align="center">
  <img src="docs/images/irat-sheet.png" alt="A printed iRAT sheet: QR code, answer grid and questions" width="330">
  &nbsp;
  <img src="docs/images/course-page.png" alt="A course page: setup steps, upload scans, scores and RATs" width="470">
</p>

## Features

- **Personal iRAT sheets.** Each student gets their own A4 sheet with name, team and a QR
  code. Questions and options are shuffled per student.
- **Scanning that copes with real paper.** Upload the printer's PDF in any page order or
  orientation. Only rows with one clear mark are scored automatically. The rest go to a
  TA with a zoomed crop and a reason.
- **Fast review.** One flagged sheet at a time, answered from the keyboard. Several TAs
  can review at once.
- **The tRAT on phones.** Each team scans a QR code and scratches answers as on a paper
  scratch card. No accounts or app. The server decides every scratch, and only the first
  earns the point.
- **A RAT editor in the browser.** Math (KaTeX), images, live preview, a sample sheet built
  with the real LaTeX, and Markdown import and export.
- **Scores and results.** iRAT/tRAT weighting per course, best-n totals, a CSV for Canvas,
  and per-question results as slides, handouts or CSV.
- **Courses, roles and privacy.** Course admins and TAs per course. Archiving a course
  keeps its questions and deletes its students' data.
- **Built to survive.** Hourly backups, and iRAT scores can be recovered from the paper
  sheets alone if the server and its backups are lost.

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
| Using the site | [docs/website.md](docs/website.md), and the site's *Help* tab |
| Running it on a server | [docs/deploy.md](docs/deploy.md) |
| Changing and maintaining it | [docs/ai-development.md](docs/ai-development.md) |
| The tests | [tests/README.md](tests/README.md) |
| RAT files, rosters, answer keys | [docs/rat-file-format.md](docs/rat-file-format.md) |
| The sheet and how it is read | [docs/sheet-layout.md](docs/sheet-layout.md) |
| Canvas in and out | [docs/canvas.md](docs/canvas.md) |
| Scores when the server is gone | [recovery/README.md](recovery/README.md) |
| Why it is built this way | [docs/decisions.md](docs/decisions.md) |
| What may come next | [docs/roadmap.md](docs/roadmap.md) |
