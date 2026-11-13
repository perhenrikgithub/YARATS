"""Build a real PDF, simulate a student's marks and a phone photo, read it back.

Needs pdflatex and pdftoppm (poppler) and opencv-contrib; skipped otherwise."""
import json
import shutil
import subprocess

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)
if not (shutil.which("pdflatex") and shutil.which("pdftoppm")):
    pytest.skip("pdflatex/pdftoppm not installed", allow_module_level=True)

from yarats.build_sheets import build
from yarats.layout import load_layout
from yarats.omr_prototype import find_sheet_id, read_sheet

DPI = 200
PX = DPI / 25.4


def _p(x, y):
    return int(round(x * PX)), int(round(y * PX))


def _phone(img, rng):
    """Perspective, uneven light, blur, noise and low resolution."""
    h, w = img.shape
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[80, 40], [w - 30, 110], [w - 120, h - 20], [20, h - 90]])
    out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=110)
    out = (out * np.tile(np.linspace(0.72, 1.0, w), (h, 1))).astype(np.uint8)
    out = cv2.GaussianBlur(out, (5, 5), 0)
    out = np.clip(out + rng.normal(0, 8, out.shape), 0, 255).astype(np.uint8)
    return cv2.resize(out, None, fx=0.55, fy=0.55)        # ~4.3 px/mm, like a video frame


def test_scan_roundtrip(filled_rat, roster, tmp_path):
    res = build(filled_rat, roster, tmp_path / "out")
    key = json.loads(res["key"].read_text())
    sheet = key["sheets"][0]
    subprocess.run(["pdftoppm", "-r", str(DPI), "-f", "1", "-l", "1", "-gray", "-png",
                    str(res["pdf"]), str(tmp_path / "pg")], check=True)
    page = cv2.imread(str(next(tmp_path.glob("pg*.png"))), cv2.IMREAD_GRAYSCALE)

    lay = load_layout()
    counts = [len(q["options"]) for q in sheet["questions"]]
    rng = np.random.default_rng(1)
    expected = {}
    for pos, n in enumerate(counts, start=1):
        k = int(rng.integers(n))
        cv2.circle(page, _p(*lay.bubble(pos, k)), int(2.0 * PX), 35, -1)   # pen fill
        expected[pos] = "ABCDE"[k]

    # row 3: changed mind -> old bubble solid, X in the new one, letter written beside it
    old = "ABCDE".index(expected[3])
    new = (old + 1) % counts[2]
    x, y = lay.bubble(3, new)
    for a, b in (((-1.7, -1.7), (1.7, 1.7)), ((-1.7, 1.7), (1.7, -1.7))):
        cv2.line(page, _p(x + a[0], y + a[1]), _p(x + b[0], y + b[1]), 30, 4)
    lx, ly = lay.bubble(3, counts[2] - 1)
    cv2.putText(page, "ABCDE"[new], _p(lx + 4.5, ly + 1.8), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 30, 3)
    cv2.circle(page, _p(*lay.review_bubble), int(2.0 * PX), 35, -1)
    expected[3] = "review"

    # row 7: left empty (erase the fill drawn above). The scanner never scores a
    # row blank on its own: an empty row goes to the TA, who confirms it.
    x, y = lay.bubble(7, "ABCDE".index(expected[7]))
    cv2.circle(page, _p(x, y), int(2.35 * PX), 255, -1)
    cv2.circle(page, _p(x, y), int(lay.bubble_radius * PX), 0, 2)
    expected[7] = "review"

    photo = _phone(page, rng)
    sid = find_sheet_id(photo)
    assert sid == sheet["sheet_id"]
    read = read_sheet(photo, option_counts=counts, sheet_id=sid)
    got = {r.position: r.result for r in read.rows}
    assert got == expected, [(r.position, r.states, r.result) for r in read.rows]
    assert read.review_bubble
    assert read.needs_ta == [3, 7]
    assert {r.position: r.reason for r in read.rows if r.reason} == {3: "multiple", 7: "empty"}

    # decode an automatic row back to canonical question/option via the key
    q1 = sheet["questions"][0]
    canonical_option = q1["options"]["ABCDE".index(got[1])]
    bank = {q["id"]: q for q in json.loads(filled_rat.read_text())["questions"]}
    assert canonical_option in {o["id"] for o in bank[q1["question_id"]]["options"]}
