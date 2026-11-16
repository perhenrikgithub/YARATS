"""Pin the reader's output on the real photos in tests/images.

test_real_images checks the rules (read automatically / sent to the TA). This
test checks that nothing moves at all: per row the bubble states, the result,
the reason and every bubble's darkness (within TOL, so another OpenCV build on
another machine doesn't fail it). Use it as the safety net when restructuring.

When a change is *meant* to alter readings, regenerate and commit the file:
    YARATS_UPDATE_GOLDEN=1 python -m pytest tests/test_golden.py
"""
import json
import os
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)

from yarats.omr_prototype import find_sheet_id, read_sheet

IMAGES = Path(__file__).parent / "images"
GOLDEN = IMAGES / "golden.json"
TOL = 0.005
SHEETS = json.loads((IMAGES / "expected.json").read_text(encoding="utf-8"))["sheets"]


def reading(case) -> dict:
    gray = cv2.imread(str(IMAGES / case["file"]), cv2.IMREAD_GRAYSCALE)
    read = read_sheet(gray, case["options"], layout=case.get("layout"))
    return {"sheet_id": find_sheet_id(gray), "markers": read.markers_found,
            "rows": {str(r.position): {"states": r.states, "result": r.result, "reason": r.reason,
                                       "scores": [round(float(v), 4) for v in r.scores]}
                     for r in read.rows}}


def present():
    return [c for c in SHEETS if (IMAGES / c["file"]).is_file()]


def test_golden_readings():
    cases = present()
    if not cases:
        pytest.skip("no photos in tests/images")
    now = {c["file"]: reading(c) for c in cases}
    if os.environ.get("YARATS_UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip(f"wrote {GOLDEN.name} ({len(now)} photos)")
    assert GOLDEN.is_file(), "no golden.json yet: run with YARATS_UPDATE_GOLDEN=1"
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    diffs = []
    for name, got in now.items():
        want = golden.get(name)
        if want is None:
            diffs.append(f"{name}: not in golden.json (new photo? regenerate)")
            continue
        for key in ("sheet_id", "markers"):
            if got[key] != want[key]:
                diffs.append(f"{name}: {key} {want[key]} -> {got[key]}")
        for pos, g in got["rows"].items():
            w = want["rows"][pos]
            for key in ("states", "result", "reason"):
                if g[key] != w[key]:
                    diffs.append(f"{name} Q{pos}: {key} {w[key]!r} -> {g[key]!r}")
            moved = [f"{a:+.3f}->{b:+.3f}" for a, b in zip(w["scores"], g["scores"]) if abs(a - b) > TOL]
            if moved:
                diffs.append(f"{name} Q{pos}: darkness " + ", ".join(moved))
    assert not diffs, "reader output changed:\n  " + "\n  ".join(diffs)
