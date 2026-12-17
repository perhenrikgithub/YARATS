"""A simulated stack of scanned sheets in one PDF, read page by page.

Needs pdflatex, pypdfium2 and opencv-contrib; skipped otherwise."""
import json
import shutil

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("pypdfium2")
if not hasattr(cv2, "aruco"):
    pytest.skip("opencv without aruco", allow_module_level=True)
if not shutil.which("pdflatex"):
    pytest.skip("pdflatex not installed", allow_module_level=True)

from yarats.build_sheets import build
from yarats.key import AnswerKey
from yarats.scan import pdf as scanpdf

from . import scan_sim as sim
from .conftest import EXAMPLES, write_filled_rat


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    """Four students' sheets (two pages each), their key, and a second build of the
    same RAT, whose sheet ids that key doesn't know."""
    tmp = tmp_path_factory.mktemp("pdf")
    rat = write_filled_rat(tmp)
    res = {"rat": rat, **build(rat, EXAMPLES / "test_roster.json", tmp / "out")}
    other = build(rat, EXAMPLES / "test_roster.json", tmp / "other")
    return res, AnswerKey.load(res["key"]), other


def test_pdf_of_a_class(stack):
    res, key, other = stack
    rng = np.random.default_rng(7)
    s = key.sheets                                    # four students, sorted by team and name

    fronts = {i: sim.render_page(res["pdf"], 2 * i + 1) for i in range(4)}
    expected = {}
    expected[0] = sim.answer_sheet(fronts[0], s[0].option_counts, rng)                    # clean
    expected[1] = sim.answer_sheet(fronts[1], s[1].option_counts, rng,   # flagged: a changed answer,
                                   change_rows=(4,), skip_rows=(9,))        # and a row left empty
    # fronts[2] stays untouched: a sheet handed in blank
    # student 3: front with the QR scrubbed (the TA has to pick the student)
    sim.answer_sheet(fronts[3], s[3].option_counts, rng)
    sim.blank_qr(fronts[3])
    back = sim.render_page(res["pdf"], 2)             # a back side (questions only)
    stranger = sim.render_page(other["pdf"], 1)       # a sheet from another build

    pages = [
        sim.scanner_image(fronts[1], rng, angle=-0.6),
        sim.scanner_image(back, rng),
        sim.scanner_image(fronts[0], rng, upside_down=True),     # fed the wrong way round
        sim.scanner_image(fronts[2], rng, angle=1.2),
        sim.scanner_image(fronts[3], rng),
        sim.scanner_image(stranger, rng),
        sim.scanner_image(fronts[1], rng, angle=0.3, shift_mm=(-2, 2)),   # scanned twice
    ]
    data = sim.scanner_pdf(pages)
    assert scanpdf.page_count(data) == 7

    read = list(scanpdf.read_pdf(data, scanpdf.key_lookup(key)))
    assert [p.outcome for p in read] == ["sheet", "no_sheet", "sheet", "sheet", "unreadable", "unknown",
                                         "sheet"]
    stranger_id = AnswerKey.load(other["key"]).sheets[0].sheet_id
    assert [p.sheet_id for p in read] == [s[1].sheet_id, None, s[0].sheet_id, s[2].sheet_id, None,
                                          stranger_id, s[1].sheet_id]

    by_page = {p.page: p for p in read}
    got0 = {r.position: r.result for r in by_page[3].read.rows}
    assert got0 == expected[0]
    got1 = {r.position: r.result for r in by_page[1].read.rows}
    assert got1 == expected[1]
    assert by_page[1].read.needs_ta == [4, 9]               # an empty row is never scored blank by itself
    assert {r.position: r.reason for r in by_page[1].read.rows if r.reason} == {4: "multiple", 9: "empty"}
    assert by_page[3].read.blank is False and by_page[4].read.blank is True
    assert by_page[4].read.needs_ta == list(range(1, 15))     # blank: every row empty, but no TA work
    assert by_page[5].markers == 4 and "QR" in by_page[5].message
    assert scanpdf.same_answers(by_page[1].read, by_page[7].read)

    # a letter read off the sheet is one of that question's options in the RAT
    qid, option = s[0].decode(1, got0[1])
    bank = {q["id"]: q for q in json.loads(res["rat"].read_text())["questions"]}
    assert option in {o["id"] for o in bank[qid]["options"]}

    summary = scanpdf.summary(read, key)
    assert [it["sheet_id"] for it in summary["sheets"]["clean"]] == [s[0].sheet_id]
    assert [it["sheet_id"] for it in summary["sheets"]["flagged"]] == [s[1].sheet_id] * 2
    assert [it["sheet_id"] for it in summary["sheets"]["blank"]] == [s[2].sheet_id]
    assert summary["duplicates"] == {s[1].sheet_id: [1, 7]}
    assert summary["not_scanned"] == [s[3].sheet_id]
    assert [it["page"] for it in summary["no_sheet"]] == [2]


def test_command_line(stack, tmp_path, capsys):
    res, key, _ = stack
    rng = np.random.default_rng(3)
    front = sim.render_page(res["pdf"], 1)
    sim.answer_sheet(front, key.sheets[0].option_counts, rng, change_rows=(2,))
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(sim.scanner_pdf([sim.scanner_image(front, rng)]))
    assert scanpdf.main([str(pdf), "--key", str(res["key"]), "--json", str(tmp_path / "s.json")]) == 0
    out = capsys.readouterr().out
    assert "Flagged: 1" in out and "rows 2" in out and key.sheets[0].student.name in out
    assert "Not scanned: 3" in out
    assert (tmp_path / "s.json").exists()


def test_fake_scan_reads_a_built_pdf_like_the_key(built_class):
    """tests/fake_scan.py (for trying the site without paper) finds the fronts and each
    row's bubbles from the printed PDF alone; they must match the answer key."""
    from . import fake_scan
    key = AnswerKey.load(built_class["key"])
    pdf = built_class["pdf"]
    pages = [sim.render_page(pdf, i) for i in range(1, scanpdf.page_count(pdf) + 1)]
    fronts = [p for p in pages if fake_scan.is_front(p)]
    assert len(fronts) == len(key.sheets)
    assert [fake_scan.option_counts(f) for f in fronts] == [s.option_counts for s in key.sheets]
