"""Read the photos of real pen-filled sheets in tests/images and check every row against
tests/images/expected.json (rules: yarats/scan/calibrate.py). A sheet whose photo
isn't there yet is skipped. Full report: python -m yarats.scan.calibrate
"""
import pytest

cv2 = pytest.importorskip("cv2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)

from yarats.scan import find_sheet_id
from yarats.scan.calibrate import load_cases, problems, read_case

CASES = load_cases()


@pytest.mark.parametrize("case", CASES, ids=[c["file"] for c in CASES])
def test_real_image(case):
    if not case["path"].is_file():
        pytest.skip(f"no photo yet: tests/images/{case['file']}")
    gray, read = read_case(case)
    assert find_sheet_id(gray) == case["sheet_id"]
    bad = problems(case, read)
    assert not bad, f"{case['file']} ({case['name']}):\n  " + "\n  ".join(bad)
