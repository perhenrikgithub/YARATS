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
from collections.abc import Iterator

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


class _Pairs:
    """Finds text between an opening and a closing mark, like re.finditer with `open(.+?)close`
    for each kind, tried in order. That pattern takes quadratic time on marks that are never
    closed ("\\(" 10 000 times): from each one it looks through all the rest. Here the first
    one that finds no closing mark settles it for every later one of its kind."""

    def __init__(self, *kinds: tuple[str, str]):
        self.start = re.compile("|".join(f"({opening})" for opening, _ in kinds), re.S)
        self.ends = [re.compile(closing, re.S) for _, closing in kinds]
        self.opens = [re.compile(opening, re.S) for opening, _ in kinds]

    def find(self, s: str) -> Iterator[tuple[int, int, int, str]]:
        """(start, end, which kind, what is between the marks) for each, left to right."""
        pos, unclosed = 0, set()
        while m := self.start.search(s, pos):
            pos = m.start() + 1
            for kind, opening in enumerate(self.opens):
                if kind in unclosed or not (o := opening.match(s, m.start())):
                    continue
                end = self.ends[kind].search(s, o.end() + 1)           # at least one character between
                if end is None:
                    unclosed.add(kind)
                    continue
                yield m.start(), end.end(), kind, s[o.end():end.start()]
                pos = end.end()
                break


_MATH = _Pairs((r"(?<!\\)\$\$", r"(?<!\\)\$\$"),      # $$ display $$
               (r"\\\[", r"\\\]"),                    # \[ display \]
               (r"(?<!\\)\$", r"(?<!\\)\$"),          # $ inline $
               (r"\\\(", r"\\\)"))                    # \( inline \)
_DISPLAY = (0, 1)

_LITERAL = {r"\$": ("\x00", r"\$"), r"\*": ("\x01", "*"), "\\`": ("\x02", r"\textasciigrave{}")}
_FORMAT = _Pairs((r"`(?=[^`]+`)", r"`"),                               # `code`
                 (r"\*\*\*(?=\S)", r"(?<=\S)\*\*\*"),                 # ***bold italic***
                 (r"\*\*(?=\S)", r"(?<=\S)\*\*"),                     # **bold**
                 (r"\*(?=[^\s*])", r"(?<=[^\s*])\*"))                  # *italic*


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
    for start, end, kind, inner in _FORMAT.find(s):
        out.append(_escape(s[pos:start]))
        if kind == 0:
            out.append(r"\texttt{" + _escape(inner) + "}")
        elif kind == 1:
            out.append(r"\textbf{\emph{" + _format(inner) + "}}")
        elif kind == 2:
            out.append(r"\textbf{" + _format(inner) + "}")
        else:
            out.append(r"\emph{" + _format(inner) + "}")
        pos = end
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
    return list(dict.fromkeys(b for *_, math in _MATH.find(s) for b in _bad_in(math)))


def to_latex(s: str) -> str:
    """Return LaTeX source for one piece of question text. A formula that uses a
    command that isn't allowed (bad_math) is printed as it was written, as text."""
    out, pos = [], 0
    for start, end, kind, math in _MATH.find(s):
        out.append(_escape_text(s[pos:start]))
        if _bad_in(math):
            out.append(_escape(s[start:end].replace("$", "\x00")).replace("\x00", r"\$"))
        elif kind in _DISPLAY:
            out.append(r"\[" + math + r"\]")
        else:
            out.append("$" + math + "$")
        pos = end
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
    return next(_MATH.find(s or ""), None) is not None


def unbalanced_dollars(s: str) -> bool:
    """True if the text has an odd number of unescaped $ (a likely typo)."""
    return len(re.findall(r"(?<!\\)\$", s)) % 2 == 1
