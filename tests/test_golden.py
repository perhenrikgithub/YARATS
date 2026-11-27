"""Pin the reader's output on the printer scan in tests/scans (testbed_scan.pdf).

test_printer_scans checks the rules (read automatically / sent to the TA). This
test checks that nothing moves at all: per sheet and row the bubble states, the
result, the reason and every bubble's darkness (within TOL, so another OpenCV or
PDFium build on another machine doesn't fail it). The safety net when changing
the reader.

When a change is *meant* to alter readings, regenerate and commit the file:
    YARATS_UPDATE_GOLDEN=1 python -m pytest tests/test_golden.py
"""
import json
import os
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("pypdfium2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)

from yarats.scan.calibrate import read_scans

SCANS = Path(__file__).parent / "scans"
PDF, KEY, GOLDEN = SCANS / "testbed_scan.pdf", SCANS / "testbed_key.json", SCANS / "golden.json"
TOL = 0.005


def reading() -> dict:
    out = {}
    for p in read_scans(PDF, KEY):
        if p.read is None:
            continue
        rows = {str(r.position): {"states": r.states, "result": r.result, "reason": r.reason,
                                  "scores": [round(float(v), 4) for v in r.scores]} for r in p.read.rows}
        out[p.sheet_id] = {"markers": p.markers, "blank": p.read.blank, "rows": rows}
    return out


def test_golden_readings():
    if not PDF.is_file():
        pytest.skip("no printer scan in tests/scans")
    now = reading()
    if os.environ.get("YARATS_UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip(f"wrote {GOLDEN.name} ({len(now)} sheets)")
    assert GOLDEN.is_file(), "no golden.json yet: run with YARATS_UPDATE_GOLDEN=1"
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    diffs = [f"{sid}: not in the scan any more" for sid in golden if sid not in now]
    for sid, got in now.items():
        want = golden.get(sid)
        if want is None:
            diffs.append(f"{sid}: not in golden.json (regenerate)")
            continue
        for key in ("markers", "blank"):
            if got[key] != want[key]:
                diffs.append(f"{sid}: {key} {want[key]} -> {got[key]}")
        for pos, g in got["rows"].items():
            w = want["rows"][pos]
            for key in ("states", "result", "reason"):
                if g[key] != w[key]:
                    diffs.append(f"{sid} Q{pos}: {key} {w[key]!r} -> {g[key]!r}")
            moved = [f"{a:+.3f}->{b:+.3f}" for a, b in zip(w["scores"], g["scores"]) if abs(a - b) > TOL]
            if moved:
                diffs.append(f"{sid} Q{pos}: darkness " + ", ".join(moved))
    assert not diffs, "reader output changed:\n  " + "\n  ".join(diffs)
