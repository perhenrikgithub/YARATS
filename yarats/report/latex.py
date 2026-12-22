"""A Report in LaTeX: a Beamer deck (one frame per question: the question and its
options beside a bar chart), a handout (the same, 4 frames per A4 page), the charts as
figures, and all of it as a zip of sources.

The sources, as written by write_sources() and as in the zip:

    results.tex                the deck; handout.tex: the same as a handout
    figures/q03-chart.tex      question 3's chart, the correct answer not shown
    figures/q03-answer.tex     the same with the correct answer (green bar, tick)
    images/<name>              the questions' images
    yarats-results.sty         the colours and sizes (from latex/)
    results.csv                the numbers (tables.rows)

The charts are plain tikzpictures (pgfplots), \\input by the deck, so a lecturer can
\\input them into their own slides too. With the answer revealed, a question has two
overlays: the question alone, then the chart with the answer (the chart alone would
give the answer away); a handout shows the second only. The zip has both charts anyway,
for one's own slides.

Every text from the RAT goes through latex_text.to_latex (formulas only with the
allowlist), and file names through plain(): nothing sent to pdflatex can reach the
server's files.
"""
from __future__ import annotations

import csv
import io
import shutil
import tempfile
import zipfile
from pathlib import Path

from .. import LATEX_DIR
from ..build_sheets import compile_pdf
from ..csv_cells import csv_cell
from ..latex_text import plain, to_latex
from ..stats import QuestionStats
from .model import Report
from .tables import rows

STY = "yarats-results.sty"
README = """YARATS: question results as LaTeX
==================================

results.tex      the slides (Beamer): pdflatex results.tex
handout.tex      the same slides, 4 per A4 page
figures/         one bar chart per question, without (qNN-chart.tex) and with the
                 correct answer (qNN-answer.tex): \\input them into your own slides
                 after \\usepackage{yarats-results}
yarats-results.sty   colours and sizes of the slides and the charts
results.csv      the numbers: per option, how many chose it, and their share of those
                 who answered (blanks left out)

Needs pdflatex with beamer and pgfplots (TeX Live).
"""


def _name(q: QuestionStats, stage: str | bool) -> str:
    """A figure's name: qNN-question (no chart), qNN-chart (no answer) or qNN-answer;
    a bool is "is the answer shown" (the charts' files)."""
    if isinstance(stage, bool):
        stage = "answer" if stage else "chart"
    return f"q{q.number:02d}-{stage}"


def chart(report: Report, q: QuestionStats, shown: bool, width: str = "0.78\\linewidth") -> str:
    """One question's bar chart (a tikzpicture): a bar per option, A at the top, its
    number beside it; with `shown`, the correct options' bars green and ticked."""
    opts = report.options
    letters = ",".join(o.letter for o in q.options)
    ticks = ",".join(f"{{\\textcolor{{yaratscorrect}}{{{o.letter}\\,\\checkmark}}}}" if shown and o.correct
                     else o.letter for o in q.options)
    bars = " ".join(f"({o.share or 0},{o.letter}) [{to_latex(opts.label(o))}]" for o in q.options)
    right = " ".join(f"({o.share or 0},{o.letter})" for o in q.options if o.correct)
    lines = [r"\begin{tikzpicture}",
             f"\\begin{{axis}}[yarats bars={{{width}}}, height={0.8 * len(q.options):.1f}cm,",
             f"  symbolic y coords={{{letters}}}, yticklabels={{{ticks}}}]",
             f"\\addplot[yarats bar] coordinates {{{bars}}};"]
    if shown and right:
        lines.append(f"\\addplot[yarats bar correct] coordinates {{{right}}};")
    lines += [r"\end{axis}", r"\end{tikzpicture}", ""]
    return "\n".join(lines)


def _size(q: QuestionStats) -> str:
    """A smaller font for a long question, so that it fits on the slide."""
    n = len(q.question.stem) + sum(len(o.text) for o in q.options)
    return (r"\scriptsize" if n > 650 else r"\footnotesize" if n > 380 else r"\small" if n > 200
            else r"\normalsize")


def _mark(o, shown: bool | None) -> str:
    """After a correct option: the tick (`shown`), on the second overlay (None), or nothing."""
    if not o.correct or shown is False:
        return ""
    return r"\yaratsright" if shown else r"\only<2| handout:1>{\yaratsright}"


def _question(report: Report, q: QuestionStats, shown: bool | None) -> list[str]:
    """The question's text, image and options (`shown`: True, False, or None = on overlay 2)."""
    out = [_size(q), f"\\par\\noindent {to_latex(q.question.stem)}\\par\\medskip"]
    if report.image(q):
        out.append(f"{{\\centering\\includegraphics[width=0.8\\linewidth,height=0.28\\textheight,"
                   f"keepaspectratio]{{images/{plain(q.question.image)}}}\\par}}\\medskip")
    out += [f"\\yaratsoption{{{o.letter}}}{{{to_latex(o.text)}}}{{{_mark(o, shown)}}}" for o in q.options]
    return out


def _charts(q: QuestionStats, report: Report) -> str:
    """\\input of the chart; when the answer is revealed, only on the second overlay
    (\\visible: its space is kept on the first, so the question doesn't move)."""
    stages = report.options.stages
    if len(stages) == 1:
        return f"\\input{{figures/{_name(q, stages[0])}}}"
    return f"\\visible<2| handout:1>{{\\input{{figures/{_name(q, True)}}}}}"


def _frame(report: Report, q: QuestionStats) -> list[str]:
    opts = report.options
    shown = None if len(opts.stages) == 2 else opts.stages[0] == "answer"
    answered = f"{q.answered} answered" + ("" if q.counts else " · doesn't count")
    out = [f"\\begin{{frame}}{{Question {q.number}}}",
           f"{{\\small\\color{{yaratsmuted}}{answered}\\par}}\\medskip"]
    if opts.text:
        out += [r"\begin{columns}[T]", r"\begin{column}{0.53\textwidth}", *_question(report, q, shown),
                r"\end{column}", r"\begin{column}{0.45\textwidth}", r"\vspace*{2mm}", _charts(q, report),
                r"\end{column}", r"\end{columns}"]
    else:
        out += [r"\begin{center}", _charts(q, report), r"\end{center}"]
    return out + [r"\end{frame}", ""]


def slides(report: Report, handout: bool = False) -> str:
    """The Beamer deck: a title frame, then a frame per question."""
    ratio = "169" if report.options.aspect == "16:9" else "43"
    head = [f"\\documentclass[{'handout,' if handout else ''}aspectratio={ratio},11pt]{{beamer}}",
            r"\usepackage{yarats-results}"]
    if handout:
        head += [r"\usepackage{pgfpages}", r"\pgfpagesuselayout{4 on 1}[a4paper,landscape,border shrink=5mm]"]
    head += [f"\\title{{{to_latex(report.title)}}}",
             f"\\subtitle{{Results · {to_latex(report.subtitle)}}}", r"\date{}",
             r"\begin{document}", r"\begin{frame}\titlepage", r"\centering\footnotesize\color{yaratsmuted}",
             "Shares are of the students who answered each question; blanks are left out.",
             r"\end{frame}", ""]
    body = [line for q in report.questions for line in _frame(report, q)]
    return "\n".join(head + body + [r"\end{document}", ""])


def figures(report: Report) -> str:
    """Every chart as a page of its own (standalone), for images: per question, each
    stage of options.stages; with the question's text unless options.text is off, and
    the chart unless the stage is "question"."""
    out = [r"\documentclass[border=10pt,multi=yaratspage]{standalone}", r"\usepackage{yarats-results}",
           r"\newenvironment{yaratspage}{}{}", r"\begin{document}"]
    for q in report.questions:
        for stage in report.options.stages:
            shown = stage == "answer"
            out.append(r"\begin{yaratspage}")
            if stage == "question":
                out += [r"\begin{minipage}{8.6cm}", f"\\textbf{{Question {q.number}}}\\par\\smallskip",
                        *_question(report, q, False), r"\end{minipage}"]
            elif report.options.text:
                out += [r"\begin{minipage}{17cm}", f"\\textbf{{Question {q.number}}}\\par\\smallskip",
                        r"\begin{minipage}[t]{8.6cm}", *_question(report, q, shown), r"\end{minipage}\hfill",
                        r"\begin{minipage}[t]{8cm}\vspace{0pt}", f"\\input{{figures/{_name(q, stage)}}}",
                        r"\end{minipage}", r"\end{minipage}"]
            else:
                out.append(f"\\input{{figures/{_name(q, stage)}}}")
            out.append(r"\end{yaratspage}")
    return "\n".join(out + [r"\end{document}", ""])


def question_pages(report: Report, items: list[tuple[QuestionStats, bool]]) -> str:
    """Questions' text and options alone, a page each (standalone), for programs that
    can't show formulas (PowerPoint): per item, the question and whether its correct
    option is ticked. Narrow (7.5 cm), so that the picture, fitted to the slide's text
    column, has letters as large as the slides' plain text."""
    out = [r"\documentclass[border=4pt,multi=yaratspage]{standalone}", r"\usepackage{yarats-results}",
           r"\newenvironment{yaratspage}{}{}", r"\begin{document}"]
    for q, shown in items:
        out += [r"\begin{yaratspage}", r"\begin{minipage}{7.5cm}", *_question(report, q, shown),
                r"\end{minipage}", r"\end{yaratspage}"]
    return "\n".join(out + [r"\end{document}", ""])


def figure_names(report: Report) -> list[str]:
    """The pages of figures(), in order: "q03-question", "q03-answer", ..."""
    return [_name(q, stage) for q in report.questions for stage in report.options.stages]


def write_sources(report: Report, folder: Path) -> None:
    """Every source file of the zip into `folder` (see the module's docstring)."""
    (folder / "figures").mkdir(parents=True, exist_ok=True)
    for q in report.questions:
        for shown in (False, True):
            path = folder / "figures" / f"{_name(q, shown)}.tex"
            path.write_text(chart(report, q, shown), encoding="utf-8")
        if (image := report.image(q)) is not None:
            (folder / "images").mkdir(exist_ok=True)
            shutil.copyfile(image, folder / "images" / image.name)
    (folder / "results.tex").write_text(slides(report), encoding="utf-8")
    (folder / "handout.tex").write_text(slides(report, handout=True), encoding="utf-8")
    shutil.copyfile(LATEX_DIR / STY, folder / STY)
    buf = io.StringIO()
    csv.writer(buf).writerows([csv_cell(v) for v in row] for row in rows(report))
    (folder / "results.csv").write_text(buf.getvalue(), encoding="utf-8")
    (folder / "README.txt").write_text(README, encoding="utf-8")


def source_zip(report: Report) -> bytes:
    """The LaTeX sources as a zip, in a folder of their own."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write_sources(report, folder)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    z.write(path, f"results/{path.relative_to(folder)}")
        return buf.getvalue()


def pdf(report: Report, handout: bool = False) -> bytes:
    """The deck (or handout) compiled: pdflatex twice is not needed (no references)."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write_sources(report, folder)
        tex = folder / ("handout.tex" if handout else "results.tex")
        return compile_pdf(tex, background=True).read_bytes()


def compile_figures(report: Report, folder: Path) -> Path:
    """figures() compiled in `folder` (after write_sources): one page per figure_names()."""
    tex = folder / "figures-all.tex"
    tex.write_text(figures(report), encoding="utf-8")
    return compile_pdf(tex, background=True)
