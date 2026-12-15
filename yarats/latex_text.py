"""Make question text from the web form safe for LaTeX while keeping its math.

Authors write ordinary text with LaTeX-style math, e.g.
    "If $R = \\frac{1}{2}$ and $I = 3\\,\\text{A}$, then"
Math is passed through unchanged:
    $...$  and  \\(...\\)   -> inline math
    $$...$$ and \\[...\\]   -> display math
Everything outside math is escaped, so a stray %, &, _ or # can't break the build.
A literal dollar sign is written \\$.

Outside math, three bits of Markdown work: **bold**, *italic* and `code`
(\\textbf, \\emph, \\texttt). \\* and \\` are a literal * and `. Bold and italic
don't reach across math: "**$x$ is**" stays as written. The editor's preview
(static/editor.js) follows the same rules.
The same syntax is what KaTeX/MathJax render in the browser, so the web preview
matches the printout.

Math may only use the commands in math_commands (what the preview's KaTeX knows,
without those that program TeX or reach files): a formula with any other command,
or with TeX's ^^ notation for a character, is printed as plain text (bad_math says
which). Everything printed goes through to_latex (names and teams too), so nothing
sent to pdflatex can read or write a file on the server.
"""
from __future__ import annotations

import re

from .math_commands import COMMANDS, ENVIRONMENTS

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


_LITERAL = {r"\$": ("\x00", r"\$"), r"\*": ("\x01", "*"), "\\`": ("\x02", r"\textasciigrave{}")}
_FORMAT = re.compile(
    r"`([^`]+)`"                                   # `code`
    r"|\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*"             # ***bold italic***
    r"|\*\*(?=\S)(.+?)(?<=\S)\*\*"                 # **bold**
    r"|\*(?=[^\s*])(.+?)(?<=[^\s*])\*",              # *italic*
    re.S,
)


def _escape_text(s: str) -> str:
    for literal, (mark, _out) in _LITERAL.items():
        s = s.replace(literal, mark)               # protect \$, \* and \`
    s = _format(s)
    for _literal, (mark, out) in _LITERAL.items():
        s = s.replace(mark, out)
    return s


def _escape(s: str) -> str:
    return "".join(_TEXT_ESCAPES.get(ch, _TEXT_UNICODE.get(ch, ch)) for ch in s)


def _format(s: str) -> str:
    """Escape text, turning `code`, **bold** and *italic* into LaTeX."""
    out, pos = [], 0
    for m in _FORMAT.finditer(s):
        out.append(_escape(s[pos:m.start()]))
        code, both, bold, italic = m.groups()
        if code is not None:
            out.append(r"\texttt{" + _escape(code) + "}")
        elif both is not None:
            out.append(r"\textbf{\emph{" + _format(both) + "}}")
        elif bold is not None:
            out.append(r"\textbf{" + _format(bold) + "}")
        else:
            out.append(r"\emph{" + _format(italic) + "}")
        pos = m.end()
    out.append(_escape(s[pos:]))
    return "".join(out)


_TOKEN = re.compile(r"\\(?:([A-Za-z]+)|.)", re.S)        # a control word, or a control symbol (\, \\, \{)
_ENV = re.compile(r"\s*\{([A-Za-z]+\*?)\}")


def _bad_in(math: str) -> list[str]:
    """What, in one formula, isn't allowed, as written: "\\input", "\\begin{filecontents}", "^^"."""
    bad = ["^^"] if "^^" in math else []                   # ^^5c is a backslash to TeX
    for m in _TOKEN.finditer(math):
        name = m.group(1)
        if name in ("begin", "end"):                       # only {an environment of ours} right after it
            env = _ENV.match(math, m.end())
            if not env or env.group(1) not in ENVIRONMENTS:
                bad.append(f"\\{name}" + (f"{{{env.group(1)}}}" if env else ""))
        elif name is not None and name not in COMMANDS:
            bad.append(f"\\{name}")
    return list(dict.fromkeys(bad))


def bad_math(s: str) -> list[str]:
    """The commands in the text's formulas that the sheets won't run (each once)."""
    return list(dict.fromkeys(b for m in _MATH.finditer(s) for b in _bad_in(next(g for g in m.groups()
                                                                                 if g is not None))))


def to_latex(s: str) -> str:
    """Return LaTeX source for one piece of question text. A formula that uses a
    command that isn't allowed (bad_math) is printed as it was written, as text."""
    out, pos = [], 0
    for m in _MATH.finditer(s):
        out.append(_escape_text(s[pos:m.start()]))
        disp1, disp2, inl1, inl2 = m.groups()
        if _bad_in(next(g for g in m.groups() if g is not None)):
            out.append(_escape(m.group(0).replace("$", "\x00")).replace("\x00", r"\$"))
            pos = m.end()
            continue
        if disp1 is not None or disp2 is not None:
            out.append(r"\[" + (disp1 if disp1 is not None else disp2) + r"\]")
        else:
            out.append("$" + (inl1 if inl1 is not None else inl2) + "$")
        pos = m.end()
    out.append(_escape_text(s[pos:]))
    return "".join(out)


_PLAIN = re.compile(r"[A-Za-z0-9 .:/_-]*")


def plain(s: str) -> str:
    """`s` unchanged, for what goes into LaTeX as it is (an image's file name, the team
    sheets' link): only letters, digits, spaces and . : / _ -, else ValueError."""
    if not _PLAIN.fullmatch(s):
        raise ValueError(f"can't be put on a sheet as it is: {s!r}")
    return s


def has_math(s: str) -> bool:
    """Whether the text has a formula ($...$, \\(...\\), $$...$$ or \\[...\\])."""
    return bool(_MATH.search(s or ""))


def unbalanced_dollars(s: str) -> bool:
    """True if the text has an odd number of unescaped $ (a likely typo)."""
    return len(re.findall(r"(?<!\\)\$", s)) % 2 == 1
