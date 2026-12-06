"""Write yarats/math_commands.py, the commands a formula may use, from the bundled KaTeX.

    python tools/math_commands.py           write it
    python tools/math_commands.py --check   exit 1 if it isn't what the bundled KaTeX gives

Run it after updating yarats/web/static/katex (the editor's preview), so that the sheets
take the same commands as the preview, then look at the diff: a new command that
programs TeX, reads or writes files or makes links must go in DENY below. Needs Node.js.

How: every string in KaTeX's (and mhchem's) source that looks like a command is tried
in KaTeX; those it doesn't call undefined are kept, minus DENY, plus EXTRA.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KATEX = ROOT / "yarats" / "web" / "static" / "katex"
OUT = ROOT / "yarats" / "math_commands.py"

# KaTeX knows these, but in LaTeX they program TeX, reach outside the formula or need
# trust: never on a sheet. (\begin and \end are checked with ENVIRONMENTS instead.)
DENY = {"def", "edef", "gdef", "xdef", "let", "futurelet", "global", "long", "expandafter", "noexpand",
        "newcommand", "renewcommand", "providecommand", "char", "message", "errmessage", "show",
        "href", "url", "includegraphics", "htmlClass", "htmlData", "htmlId", "htmlStyle", "verb",
        "TextOrMath", "begingroup", "endgroup", "begin", "end"}
# Not in KaTeX, but loaded by yarats-irat.sty (gensymb's units).
EXTRA = {"celsius", "ohm", "micro", "perthousand"}
ENVIRONMENTS = ("array matrix pmatrix bmatrix Bmatrix vmatrix Vmatrix smallmatrix subarray cases aligned "
                "alignedat gathered split")

NODE = r"""
const fs = require("fs"), vm = require("vm"), dir = process.argv[1];
const katex = require(dir + "/katex.min.js");
const chem = fs.readFileSync(dir + "/contrib/mhchem.min.js", "utf8");
vm.runInNewContext(chem, { self: { katex }, katex });
const src = fs.readFileSync(dir + "/katex.min.js", "utf8") + chem;
const names = new Set([...src.matchAll(/\\\\([A-Za-z]+)/g)].map((m) => m[1]));
const ok = [];
console.log = () => {};                                     // \message and friends print
const opts = { throwOnError: true, strict: false, trust: false };
for (const n of [...names].sort()) {
  try { katex.renderToString("\\" + n + "{x}{y}{z}", opts); ok.push(n); }
  catch (e) { if (!/Undefined control sequence/.test(e.message)) ok.push(n); }
}
const version = /version:"([0-9.]+)"/.exec(src)[1];
process.stdout.write(JSON.stringify({ version, names: ok }));
"""


def katex_names() -> tuple[str, set[str]]:
    run = subprocess.run(["node", "-e", NODE, str(KATEX)], capture_output=True, text=True, check=True)
    out = json.loads(run.stdout)
    return out["version"], set(out["names"])


def module(version: str, names: set[str]) -> str:
    missing = DENY - {"begin", "end"} - names
    if missing:                                    # KaTeX dropped one: fine, but say so
        print(f"note: KaTeX no longer has {sorted(missing)}", file=sys.stderr)
    allowed = sorted((names - DENY) | EXTRA, key=lambda s: (s.lower(), s))
    return f'''r"""The commands a formula in a question may use (without the backslash), and the
environments \\begin and \\end may name.

The commands are those KaTeX {version} with mhchem knows (the editor's preview: every
command found in its source that it doesn't call undefined), and gensymb's units, which
yarats-irat.sty loads. Left out: what programs TeX or reaches outside the formula
(\\def, \\let, \\expandafter, \\newcommand, \\char, \\message, \\href,
\\includegraphics, \\verb, ...); LaTeX has more of those (\\input, \\write, \\csname,
\\catcode, ...), and none of them is here either. A formula with any other command is
printed as plain text (latex_text.to_latex), so question text can't make pdflatex read
or write a file. \\begin and \\end are checked on their own: only the environments
below, which both KaTeX and amsmath have, and which work inside a formula.
"""

COMMANDS = frozenset("""
{textwrap.fill(" ".join(allowed), 100)}
""".split())

ENVIRONMENTS = frozenset("""
{textwrap.fill(ENVIRONMENTS, 100)}
""".split())
'''


def main() -> None:
    version, names = katex_names()
    text = module(version, names)
    if "--check" in sys.argv:
        if OUT.read_text() != text:
            raise SystemExit(f"{OUT.relative_to(ROOT)} isn't what KaTeX {version} gives: "
                             "run python tools/math_commands.py and look at the diff")
        print(f"{OUT.relative_to(ROOT)} matches KaTeX {version}")
        return
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(re.findall(r'[A-Za-z]+', text.split('COMMANDS')[1]))} words")


if __name__ == "__main__":
    main()
