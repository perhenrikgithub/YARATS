"""Run the front end in jsdom: tests/js/desk.test.mjs asserts the review screen and
its keyboard (static/desk.js), tests/js/editor.test.mjs the RAT editor
(static/editor.js), tests/js/scratch.test.mjs the tRAT scratchcard (static/scratch.js).
Needs Node.js and, once:
cd tests/js && npm install
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

JS = Path(__file__).parent / "js"


@pytest.mark.parametrize("script", ["desk.test.mjs", "editor.test.mjs", "scratch.test.mjs"])
def test_front_end(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not installed")
    if not (JS / "node_modules" / "jsdom").is_dir():
        pytest.skip("jsdom not installed: cd tests/js && npm install")
    run = subprocess.run([node, str(JS / script)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr


def test_the_formula_allowlist_matches_the_bundled_katex():
    """yarats/math_commands.py is what tools/math_commands.py makes from static/katex: the
    sheets take the commands the editor's preview knows (minus those that reach files)."""
    if not shutil.which("node"):
        pytest.skip("Node.js not installed")
    tool = Path(__file__).resolve().parent.parent / "tools" / "math_commands.py"
    run = subprocess.run([sys.executable, str(tool), "--check"], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr + run.stdout
