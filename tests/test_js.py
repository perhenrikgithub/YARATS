"""Run the front end (yarats/web/static/app.js) in jsdom and compare every step
with tests/js/app.snapshot.txt: the sheet page, and the scan screen through
scan, answer, confirm, retake, "confirm and scan next", duplicate and an
unreadable photo. Needs Node.js and, once:  cd tests/js && npm install
Regenerate after an intended change:  node tests/js/app.test.mjs > tests/js/app.snapshot.txt
"""
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).parent / "js"


def test_front_end_snapshot():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not installed")
    if not (JS / "node_modules" / "jsdom").is_dir():
        pytest.skip("jsdom not installed: cd tests/js && npm install")
    run = subprocess.run([node, str(JS / "app.test.mjs")], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    want = (JS / "app.snapshot.txt").read_text(encoding="utf-8")
    if run.stdout != want:
        import difflib
        diff = "".join(difflib.unified_diff(want.splitlines(True), run.stdout.splitlines(True),
                                            "app.snapshot.txt", "now", n=2))
        pytest.fail("front end changed:\n" + diff[:4000])


def test_review_screen():
    """desk.js: the review screen and its keyboard (tests/js/desk.test.mjs asserts)."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not installed")
    if not (JS / "node_modules" / "jsdom").is_dir():
        pytest.skip("jsdom not installed: cd tests/js && npm install")
    run = subprocess.run([node, str(JS / "desk.test.mjs")], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
