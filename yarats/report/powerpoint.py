"""A Report as a PowerPoint file (.pptx), with python-pptx: a title slide, then per
question a slide with the question and its options on the left and a native bar chart
on the right. The chart's data can be edited in PowerPoint, and the file opens in
Keynote, LibreOffice and Google Slides (upload) too.

With the answer revealed, a question has two slides: the question alone (the chart
would give the answer away), then the chart with the correct option's bar green and
ticked. A question with a formula has its text as a picture
(LaTeX, latex.question_pages), since PowerPoint can't show the formula; other text is
plain text (Markdown marks removed), editable like any slide.
"""
from __future__ import annotations

import io
import tempfile
from pathlib import Path

from ..build_sheets import compile_pdf
from ..latex_text import has_math
from ..stats import QuestionStats
from . import latex
from .images import render_pages
from .model import Report, plain_text

INK, MUTED, BAR, RIGHT = "18202B", "5D6673", "9AABC2", "1D7A46"
TICK = "✓"


def _rgb(hex_: str):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(hex_)


def _needs_picture(q: QuestionStats) -> bool:
    return has_math(q.question.stem) or any(has_math(o.text) for o in q.options)


def _pictures(report: Report) -> dict[tuple[str, bool], bytes]:
    """PNGs of the questions with formulas, per (question id, answer shown)."""
    items = [(q, shown) for q in report.questions if report.options.text and _needs_picture(q)
             for shown in sorted({s == "answer" for s in report.options.stages})]
    if not items:
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        latex.write_sources(report, folder)
        tex = folder / "questions.tex"
        tex.write_text(latex.question_pages(report, items), encoding="utf-8")
        pages = render_pages(compile_pdf(tex, background=True), dpi=250)
    return {(q.id, shown): png for (q, shown), png in zip(items, pages)}


def _text(slide, x, y, w, h, paragraphs, size=18):
    """A text box; `paragraphs` is a list of runs [(text, {bold, colour, size})]."""
    from pptx.util import Pt
    box = slide.shapes.add_textbox(x, y, w, h)
    frame = box.text_frame
    frame.word_wrap = True
    for i, runs in enumerate(paragraphs):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        for text, style in runs:
            run = para.add_run()
            run.text = text
            run.font.size = Pt(style.get("size", size))
            run.font.bold = style.get("bold", False)
            run.font.color.rgb = _rgb(style.get("colour", INK))
        para.space_after = Pt(runs[-1][1].get("after", 6) if runs else 0)
    return box


def _fit(slide, image: bytes | Path, x, y, w, h):
    """A picture as large as fits in the box, keeping its proportions, at the box's top left."""
    from PIL import Image
    data = image if isinstance(image, bytes) else Path(image).read_bytes()
    with Image.open(io.BytesIO(data)) as im:
        iw, ih = im.size
    scale = min(w / iw, h / ih)
    return slide.shapes.add_picture(io.BytesIO(data), x, y, int(iw * scale), int(ih * scale))


def _size(q: QuestionStats) -> int:
    n = len(q.question.stem) + sum(len(o.text) for o in q.options)
    return 14 if n > 650 else 16 if n > 380 else 18 if n > 200 else 20


def _chart(slide, report: Report, q: QuestionStats, shown: bool, x, y, w, h):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_MARK
    from pptx.util import Pt
    opts = report.options
    data = CategoryChartData(number_format='0" %"')
    data.categories = [f"{o.letter} {TICK}" if shown and o.correct else o.letter for o in q.options]
    data.add_series("Share of those who answered (%)", [o.share or 0 for o in q.options])
    chart = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, x, y, w, h, data).chart
    chart.has_legend = False
    chart.has_title = False
    chart.font.size = Pt(16)
    chart.font.color.rgb = _rgb(INK)
    values = chart.value_axis
    values.minimum_scale, values.maximum_scale = 0, 115
    values.visible = False
    values.has_major_gridlines = False
    cats = chart.category_axis
    cats.reverse_order = True                           # A at the top
    cats.major_tick_mark = XL_TICK_MARK.NONE
    cats.tick_labels.font.bold = True
    cats.tick_labels.font.size = Pt(18)
    cats.format.line.color.rgb = _rgb(MUTED)
    plot = chart.plots[0]
    plot.gap_width = 55
    series = plot.series[0]
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = _rgb(BAR)
    for i, o in enumerate(q.options):
        if shown and o.correct:
            point = series.points[i]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = _rgb(RIGHT)
    if opts.numbers != "none":
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.position = XL_LABEL_POSITION.OUTSIDE_END
        labels.font.size = Pt(16)
        if opts.numbers == "percent":
            labels.number_format, labels.number_format_is_linked = '0" %"', False
            labels.show_value = True
        else:                                           # counts: the label is text, not the bar's value
            for i, o in enumerate(q.options):
                series.points[i].data_label.text_frame.text = opts.label(o)
                series.points[i].data_label.position = XL_LABEL_POSITION.OUTSIDE_END
    return chart


def pptx(report: Report) -> bytes:
    from pptx import Presentation
    from pptx.util import Emu, Inches

    opts = report.options
    prs = Presentation()
    prs.slide_width = Inches(13.333) if opts.aspect == "16:9" else Inches(10)
    prs.slide_height = Inches(7.5)
    W, H, M = prs.slide_width, prs.slide_height, Inches(0.5)
    blank = prs.slide_layouts[6]
    pictures = _pictures(report)

    slide = prs.slides.add_slide(blank)
    _text(slide, M, Inches(2.4), W - 2 * M, Inches(2.6), [
        [(plain_text(report.title), {"bold": True, "size": 36})],
        [(f"Results · {report.subtitle}", {"colour": MUTED, "size": 20})],
        [],
        [("Shares are of the students who answered each question; blanks are left out.",
          {"colour": MUTED, "size": 14})]])

    for q in report.questions:
        for stage in opts.stages:
            shown = stage == "answer"
            slide = prs.slides.add_slide(blank)
            title = [(f"Question {q.number}", {"bold": True, "size": 30})]
            answered = f"{q.answered} answered" + ("" if q.counts else " · doesn't count")
            _text(slide, M, Inches(0.3), W - 2 * M, Inches(1.0),
                  [title, [(answered, {"colour": MUTED, "size": 14})]])
            top, height = Inches(1.5), H - Inches(2.0)
            if not opts.text:
                _chart(slide, report, q, shown, Inches(1.5), top, W - Inches(3.0),
                       min(height, Inches(0.8 * len(q.options) + 0.8)))
                continue
            left_w = int(W * 0.52) - M                  # the same on both slides: only the chart appears
            if (q.id, shown) in pictures:
                _fit(slide, pictures[(q.id, shown)], M, top, left_w, height)
            else:
                size = _size(q)
                image = report.image(q)
                paras = [[(plain_text(q.question.stem), {"size": size, "after": 12})]]
                for o in q.options:
                    runs = [(f"{o.letter}   ", {"bold": True, "size": size}),
                            (plain_text(o.text), {"size": size})]
                    if shown and o.correct:
                        runs.append((f"  {TICK}", {"bold": True, "size": size, "colour": RIGHT}))
                    paras.append(runs)
                text_h = int(height * 0.55) if image else height
                _text(slide, M, top, left_w, text_h, paras, size)
                if image:
                    _fit(slide, image, M, top + text_h, left_w, height - text_h)
            if stage == "question":
                continue
            chart_x = int(W * 0.52) + Inches(0.2)
            _chart(slide, report, q, shown, chart_x, top, W - chart_x - M,
                   Emu(min(height, Inches(0.75 * len(q.options) + 0.8))))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
