"""The charts as images: latex.figures() compiled, each page rendered to a PNG
(pypdfium2, which the scanner already uses for PDFs). For slides in any program, a
post in the LMS, or a document.

    q03-question.png question 3 alone, no chart (when the answer is revealed)
    q03-chart.png    its chart without the correct answer (when the answer is hidden)
    q03-answer.png   its chart with the correct answer (revealed or marked)
    figures.pdf      the same pages as a PDF (vector), for LaTeX or print
"""
from __future__ import annotations

import io
import tempfile
import zipfile
from pathlib import Path

from . import latex
from .model import Report

DPI = 200


def render_pages(pdf: Path, dpi: int = DPI) -> list[bytes]:
    """Every page of a PDF as PNG bytes."""
    import pypdfium2 as pdfium  # the scan extra; imported here, not on import

    doc = pdfium.PdfDocument(str(pdf))
    try:
        out = []
        for i in range(len(doc)):
            image = doc[i].render(scale=dpi / 72).to_pil()
            buf = io.BytesIO()
            image.save(buf, "PNG", optimize=True)
            out.append(buf.getvalue())
        return out
    finally:
        doc.close()


def figures_zip(report: Report) -> bytes:
    """A zip with a PNG per question (and stage) and figures.pdf."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        latex.write_sources(report, folder)
        pdf = latex.compile_figures(report, folder)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, png in zip(latex.figure_names(report), render_pages(pdf)):
                z.writestr(f"results/{name}.png", png)
            z.write(pdf, "results/figures.pdf")
        return buf.getvalue()
