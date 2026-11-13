"""Make question text from the web form safe for LaTeX while keeping its math.

Authors write ordinary text with LaTeX-style math, e.g.
    "If $R = \\frac{1}{2}$ and $I = 3\\,\\text{A}$, then"
Math is passed through unchanged:
    $...$  and  \\(...\\)   -> inline math
    $$...$$ and \\[...\\]   -> display math
Everything outside math is escaped, so a stray %, &, _ or # can't break the build.
A literal dollar sign is written \\$.
The same syntax is what KaTeX/MathJax render in the browser, so the web preview
matches the printout.
"""
from __future__ import annotations

import re

_TEXT_ESCAPES = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "%": r"\%", "&": r"\&",
    "#": r"\#", "_": r"\_", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
}
# Unicode that pdflatex cannot print in text mode by default
_TEXT_UNICODE = {
    "²": r"\textsuperscript{2}", "³": r"\textsuperscript{3}", "⁺": r"\textsuperscript{+}",
    "⁻": r"\textsuperscript{-}", "→": r"$\rightarrow$", "←": r"$\leftarrow$",
    "↔": r"$\leftrightarrow$", "≈": r"$\approx$", "≤": r"$\leq$", "≥": r"$\geq$",
    "≠": r"$\neq$", "±": r"$\pm$", "×": r"$\times$", "·": r"$\cdot$", "∞": r"$\infty$",
    "µ": r"\textmu{}", "μ": r"\textmu{}", "Δ": r"$\Delta$", "Ω": r"$\Omega$",
    "π": r"$\pi$", "λ": r"$\lambda$", "−": "--",
}

_MATH = re.compile(
    r"(?<!\\)\$\$(.+?)(?<!\\)\$\$"     # $$ display $$
    r"|\\\[(.+?)\\\]"                  # \[ display \]
    r"|(?<!\\)\$(.+?)(?<!\\)\$"        # $ inline $
    r"|\\\((.+?)\\\)",                 # \( inline \)
    re.S,
)


def _escape_text(s: str) -> str:
    s = s.replace(r"\$", "\x00")       # protect literal dollars
    s = "".join(_TEXT_ESCAPES.get(ch, _TEXT_UNICODE.get(ch, ch)) for ch in s)
    return s.replace("\x00", r"\$")


def to_latex(s: str) -> str:
    """Return LaTeX source for one piece of question text."""
    out, pos = [], 0
    for m in _MATH.finditer(s):
        out.append(_escape_text(s[pos:m.start()]))
        disp1, disp2, inl1, inl2 = m.groups()
        if disp1 is not None or disp2 is not None:
            out.append(r"\[" + (disp1 if disp1 is not None else disp2) + r"\]")
        else:
            out.append("$" + (inl1 if inl1 is not None else inl2) + "$")
        pos = m.end()
    out.append(_escape_text(s[pos:]))
    return "".join(out)


def unbalanced_dollars(s: str) -> bool:
    """True if the text has an odd number of unescaped $ (a likely typo)."""
    return len(re.findall(r"(?<!\\)\$", s)) % 2 == 1
