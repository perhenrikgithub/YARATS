"""Build a real PDF, simulate a student's marks and a phone photo, read it back.

Needs pdflatex and pdftoppm (poppler) and opencv-contrib; skipped otherwise."""
import json
import shutil

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)
if not (shutil.which("pdflatex") and shutil.which("pdftoppm")):
    pytest.skip("pdflatex/pdftoppm not installed", allow_module_level=True)

from yarats.build_sheets import build
from yarats.layout import load_layout
from yarats.scan import find_sheet_id, read_sheet

from . import photo_sim as sim
from .photo_sim import PX


def test_scan_roundtrip(filled_rat, roster, tmp_path):
    res = build(filled_rat, roster, tmp_path / "out")
    key = json.loads(res["key"].read_text())
    sheet = key["sheets"][0]
    page = sim.render_page(res["pdf"], 1, tmp_path)

    lay = load_layout()
    counts = [len(q["options"]) for q in sheet["questions"]]
    rng = np.random.default_rng(1)
    expected = {}
    for pos, n in enumerate(counts, start=1):
        k = int(rng.integers(n))
        sim.fill(page, pos, k)                                             # pen fill
        expected[pos] = "ABCDE"[k]

    # row 3: changed mind -> old bubble solid, X in the new one, letter written beside it
    old = "ABCDE".index(expected[3])
    new = (old + 1) % counts[2]
    sim.cross(page, 3, new)
    lx, ly = lay.bubble(3, counts[2] - 1)
    cv2.putText(page, "ABCDE"[new], sim.p(lx + 4.5, ly + 1.8), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 30, 3)
    expected[3] = "review"

    # row 7: left empty (erase the fill drawn above). The scanner never scores a
    # row blank on its own: an empty row goes to the TA, who confirms it.
    x, y = lay.bubble(7, "ABCDE".index(expected[7]))
    cv2.circle(page, sim.p(x, y), int(2.35 * PX), 255, -1)
    cv2.circle(page, sim.p(x, y), int(lay.bubble_radius * PX), 0, 2)
    expected[7] = "review"

    photo = sim.phone_image(page, rng, shade=0.72, scale=0.55)
    sid = find_sheet_id(photo)
    assert sid == sheet["sheet_id"]
    read = read_sheet(photo, option_counts=counts, sheet_id=sid)
    got = {r.position: r.result for r in read.rows}
    assert got == expected, [(r.position, r.states, r.result) for r in read.rows]
    assert read.needs_ta == [3, 7]
    assert {r.position: r.reason for r in read.rows if r.reason} == {3: "multiple", 7: "empty"}

    # decode an automatic row back to canonical question/option via the key
    q1 = sheet["questions"][0]
    canonical_option = q1["options"]["ABCDE".index(got[1])]
    bank = {q["id"]: q for q in json.loads(filled_rat.read_text())["questions"]}
    assert canonical_option in {o["id"] for o in bank[q1["question_id"]]["options"]}
