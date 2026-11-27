"""The reader on sheets filled in by hand and scanned on a printer: the testbed in
tests/scans (made by tests/scans/make_testbed.py, what to do in INSTRUCTIONS.md).
Skipped until tests/scans/testbed_scan.pdf is there. Every row must keep the rules
in yarats/scan/calibrate.py; the full report: python -m yarats.scan.calibrate tests/scans
"""
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("pypdfium2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)

from yarats.scan.calibrate import load_cases, problems, read_scans
from yarats.scan.pdf import NO_SHEET, SHEET, duplicates

SCANS = Path(__file__).parent / "scans"
CASES = load_cases(SCANS)
PDF, KEY = CASES[0]["path"], CASES[0]["key"]


@pytest.fixture(scope="module")
def pages():
    if not PDF.is_file():
        pytest.skip(f"no scan yet: tests/scans/{PDF.name} (see tests/scans/INSTRUCTIONS.md)")
    return read_scans(PDF, KEY)


def test_every_page_is_a_sheet_or_a_back(pages):
    odd = [(p.page, p.outcome, p.message) for p in pages if p.outcome not in (SHEET, NO_SHEET)]
    assert not odd, f"pages that are neither a known sheet nor a back side: {odd}"
    assert not duplicates(pages)
    assert sorted(p.sheet_id for p in pages if p.outcome == SHEET) == sorted(
        c["sheet_id"] for c in CASES if not c.get("missing"))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_sheet(pages, case):
    [read] = [p.read for p in pages if p.sheet_id == case["sheet_id"]] or [None]
    if case.get("missing"):
        assert read is None, f"{case['name']} wasn't handed in, but is in the scan"
        return
    assert read is not None, f"{case['name']} isn't in the scan"
    bad = problems(case, read)
    assert not bad, f"{case['name']} ({case['about']}, {case['pen']}):\n  " + "\n  ".join(bad)
