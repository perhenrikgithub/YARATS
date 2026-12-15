"""Exports of a RAT's question results (yarats/stats.py), for showing in class or for
the lecturer's own use:

    model.py        Options (what to show) and Report (the RAT, the questions picked)
    tables.py       CSV rows and JSON: every option's count and share
    latex.py        a Beamer deck (slides or a handout, 4 per page), one pgfplots figure
                    per question, and the LaTeX source as a zip
    images.py       the figures as PNG, from their PDF (pypdfium2)
    powerpoint.py   a .pptx with native, editable charts (python-pptx)

No names, sheet ids or teams are ever in a Report: only the questions, their options
and how many chose each. Text goes into LaTeX only through latex_text.to_latex.
"""
