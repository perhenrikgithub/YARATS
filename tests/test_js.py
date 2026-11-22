"""Run the front end (yarats/web/static/desk.js) in jsdom: tests/js/desk.test.mjs
asserts the review screen and its keyboard. Needs Node.js and, once:
cd tests/js && npm install
"""
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).parent / "js"


def test_review_screen():
    """desk.js: the review screen and its keyboard (tests/js/desk.test.mjs asserts)."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not installed")
    if not (JS / "node_modules" / "jsdom").is_dir():
        pytest.skip("jsdom not installed: cd tests/js && npm install")
    run = subprocess.run([node, str(JS / "desk.test.mjs")], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
