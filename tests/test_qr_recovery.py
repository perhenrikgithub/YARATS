"""The answer key in the sheet's QR ("Y2", yarats/qrkey.py) and scoring scanned sheets
without the database (recovery/recover.py): the record, sealed with the public key, sheets
sealed with a site's own key (2026-12-15 to -17) still opening with its old keyring, sheet
ids read from both QR formats, a 300 dpi scan read back to scores, and the site's sheets."""
import base64
import csv
import importlib.util
import json
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from yarats import qrkey
from yarats.qrkey import QR_SIZES, Keyring, QrKeyError, Record, Row, open_blob, pack, seal, unpack
from yarats.sheet_ids import is_valid, new_sheet_id, normalise, parse_qr

RECOVER = Path(__file__).resolve().parent.parent / "recovery" / "recover.py"


def _recover():
    """recovery/recover.py: a script beside the package, not a module in it."""
    if "recover" not in sys.modules:
        spec = importlib.util.spec_from_file_location("recover", RECOVER)
        sys.modules["recover"] = module = importlib.util.module_from_spec(spec)   # dataclasses look it up
        spec.loader.exec_module(module)
    return sys.modules["recover"]


def _record(**changes) -> Record:
    rows = (Row(3, (2, 0, 1, 3), frozenset({2})), Row(0, (1, 0), frozenset({0, 1}), counts=False),
            Row(19, (4, 3, 2, 1, 0), frozenset()))
    base = dict(layout="v2", course_code="TTM4100", semester="2027V", rat_number=4, rat_date="2027-02-03",
                login="karinor", rows=rows)
    return Record(**{**base, **changes})


def _ring() -> Keyring:
    return Keyring({1: secrets.token_bytes(32)})


def _old_blob(rec: Record, sid: str, ring: Keyring, number: int = 1) -> str:
    """A blob as sheets built 2026-12-15 to -17 had it: a site's own key, a random nonce."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    box = AESGCM(ring.keys[number]).encrypt(nonce, pack(rec), qrkey._aad(sid, number))
    return base64.b32encode(bytes([number]) + nonce + box).decode().rstrip("=")


def test_a_record_packs_and_unpacks():
    for rec in (_record(), _record(rat_number=None, rat_date=None, login=""),
                _record(login="øystein.ås", semester="", rat_date="2020-01-01"),
                _record(rows=tuple(Row(i, (1, 0, 2), frozenset({1})) for i in range(20)))):
        assert unpack(pack(rec)) == rec
    assert unpack(pack(_record(rat_date="1 Jan 2027"))).rat_date is None      # not a date: left out
    assert len(pack(_record(rows=tuple(Row(i, (0, 1, 2, 3), frozenset({0})) for i in range(20))))) == 28 + 50
    with pytest.raises(QrKeyError):
        unpack(b"\x09rest")                                                   # a later version


def test_the_public_key_hides_the_record_from_a_glance_and_checks_it():
    sid = new_sheet_id()
    blob = seal(_record(), sid)
    assert set(blob) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567")               # QR alphanumeric mode
    raw = base64.b32decode(blob + "=" * (-len(blob) % 8))
    assert raw[0] == qrkey.PUBLIC and b"TTM4100" not in raw and b"karinor" not in raw   # not plain text
    assert open_blob(blob, sid) == _record() and seal(_record(), sid) == blob   # no key; the same each time
    with pytest.raises(QrKeyError, match="doesn't match"):
        open_blob(blob, new_sheet_id())                                       # moved to another sheet
    with pytest.raises(QrKeyError, match="doesn't match"):
        open_blob(blob[:-2] + ("A" if blob[-2] != "A" else "B") + blob[-1], sid)   # misread
    with pytest.raises(QrKeyError):
        open_blob("AA", sid)


def test_sheets_sealed_with_a_sites_own_key_still_open_with_it():
    ring, sid = _ring(), new_sheet_id()
    blob = _old_blob(_record(), sid, ring)
    with pytest.raises(QrKeyError, match="own key 1"):
        open_blob(blob, sid)                                                  # without the old keyring
    assert open_blob(blob, sid, ring) == _record()
    with pytest.raises(QrKeyError, match="doesn't match"):
        open_blob(blob, sid, _ring())                                         # another site's key 1
    assert open_blob(seal(_record(), sid), sid, ring) == _record()            # new sheets: the ring is idle


def test_the_old_keyring_file(tmp_path):
    ring = _ring()
    path = tmp_path / qrkey.KEYRING
    path.write_text(json.dumps({**ring.to_dict(), "about": "...", "fingerprint": "1a2b-3c4d"}))   # downloaded
    assert Keyring.load(path).keys == ring.keys
    path.write_text('{"format": "something else"}')
    with pytest.raises(QrKeyError):
        Keyring.load(path)


def test_sheet_ids_read_both_qr_formats():
    sid = new_sheet_id()
    blob = seal(_record(), sid)
    text = qrkey.qr_text(sid, blob)
    assert text == f"Y2:{sid}.{blob}" and parse_qr(text) == (sid, blob)
    assert normalise(text) == sid and is_valid(text)
    assert parse_qr(f"Y1:{sid}") == (f"Y1:{sid}", None) and normalise(f"Y1:{sid}") == sid
    assert not is_valid(f"Y2:{sid[:-1]}X.{blob}") or sid.endswith("X")
    assert len(qrkey.qr_modules(text)) == 37                                  # 3 questions: version 5
    for n, (version, side) in QR_SIZES.items():                               # as qrkey.py says
        rec = _record(rows=tuple(Row(i, (4, 3, 2, 1, 0), frozenset({1})) for i in range(n)), login="x" * 8)
        modules = qrkey.qr_modules(qrkey.qr_text(sid, seal(rec, sid)))
        assert len(modules) == side == 17 + 4 * version and modules[0].startswith("1111111")
    rec = _record(rows=rec.rows, login="x" * 20)
    assert len(qrkey.qr_modules(qrkey.qr_text(sid, seal(rec, sid)))) == 53    # a long login: version 9


# ---- a stack of scans, scored without the database ---------------------------------------
cv2 = pytest.importorskip("cv2")
needs_latex = pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")


@needs_latex
def test_scores_come_back_from_300_dpi_scans_without_the_database(filled_rat, roster, built_class, tmp_path,
                                                                    monkeypatch):
    from yarats.build_sheets import build
    from yarats.grading import grade_sheet
    from yarats.key import AnswerKey
    from yarats.ratfile import load_rat
    main = _recover().main

    from . import scan_sim as sim
    monkeypatch.setattr(sim, "DPI", 300)                     # the printers scan at 300 dpi
    monkeypatch.setattr(sim, "PX", 300 / 25.4)
    res = build(filled_rat, roster, tmp_path / "out", answers_in_qr=True)
    key, rat = AnswerKey.load(res["key"]), load_rat(filled_rat)
    assert all(s.qr.startswith("Y2:") for s in key.sheets)
    fronts = sim.fronts(res["pdf"])
    rng = np.random.default_rng(5)
    pages, expected = [], {}
    for i, (page, sheet) in enumerate(zip(fronts, key.sheets)):
        img = sim.render_page(res["pdf"], page)
        if i == 3:
            expected[sheet.student.student_no] = None                       # left blank
        else:
            read = sim.answer_sheet(img, sheet.option_counts, rng, change_rows=(2,) if i == 1 else ())
            grade = grade_sheet(rat, sheet, {p: (None if a == "review" else a) for p, a in read.items()})
            expected[sheet.student.student_no] = (grade.points, grade.max_points, read, sheet)
        pages.append(sim.scanner_image(img, rng, angle=float(rng.uniform(-1.5, 1.5)), upside_down=i % 2 == 1))
    pages.append(pages[0].copy())                                            # scanned twice: counts once
    pages.append(np.full_like(pages[0], 250))                                # a back side
    old = sim.render_page(built_class["pdf"], 1)                             # a sheet from before (Y1)
    pages.append(sim.scanner_image(old, rng))
    scans = tmp_path / "scans.pdf"
    scans.write_bytes(sim.scanner_pdf(pages, dpi=300))

    out = tmp_path / "scores.csv"
    assert main([str(scans), "--out", str(out)]) == 0                         # no key needed
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert sorted(r["login"] for r in rows) == sorted(expected)              # one row per student
    for r in rows:
        want = expected[r["login"]]
        assert r["course"] == "TEST" and r["sheet_id"] and r["file"] == "scans.pdf"
        if want is None:
            assert (r["status"], r["score"], r["max"]) == ("blank", "0", "14")
            continue
        points, most, read, sheet = want
        assert (int(r["score"]), int(r["max"])) == (points, most), r
        check = [p for p, a in read.items() if a == "review"]
        assert r["status"] == ("check" if check else "ok") and r["check_rows"] == " ".join(map(str, check))
        place = {qid: i for i, qid in enumerate(rat.irat_questions)}
        for q in sheet.questions:                                             # each answer, as written
            letter = read[q.position]
            got = r[f"q{place[q.question_id] + 1}"]
            assert got == ("?" if letter == "review" else "ABCDE"["abcde".index(sheet.decode(q.position,
                                                                                            letter)[1])])
    bad = list(csv.DictReader((tmp_path / "scores-unreadable.csv").open(encoding="utf-8")))
    assert [(b["page"], "printed before" in b["reason"]) for b in bad] == [(str(len(pages)), True)]


@needs_latex
def test_sheets_built_with_a_sites_own_key_score_with_keys(filled_rat, roster, tmp_path, monkeypatch):
    from yarats.build_sheets import build
    main = _recover().main

    from . import scan_sim as sim
    ring = _ring()
    keys = tmp_path / "qr_keys.json"
    keys.write_text(json.dumps(ring.to_dict()))
    monkeypatch.setattr(qrkey, "seal", lambda rec, sid: _old_blob(rec, sid, ring))   # as 2026-12-15 to -17
    res = build(filled_rat, roster, tmp_path / "out", answers_in_qr=True)
    rng = np.random.default_rng(3)
    pages = [sim.scanner_image(sim.render_page(res["pdf"], page), rng) for page in sim.fronts(res["pdf"])[:2]]
    scans = tmp_path / "scans.pdf"
    scans.write_bytes(sim.scanner_pdf(pages))
    out = tmp_path / "scores.csv"
    assert main([str(scans), "--out", str(out)]) == 0
    bad = list(csv.DictReader((tmp_path / "scores-unreadable.csv").open(encoding="utf-8")))
    assert len(bad) == 2 and all("own key 1" in b["reason"] for b in bad)
    assert main(["--keys", str(keys), str(scans), "--out", str(out)]) == 0
    assert [r["status"] for r in csv.DictReader(out.open(encoding="utf-8"))] == ["blank", "blank"]


def test_duplicates_are_marked():
    recover = _recover()
    Sheet, mark_duplicates = recover.Sheet, recover.mark_duplicates
    rec = _record()
    a = Sheet("a.pdf", 1, "S1", rec, readings=("A",))
    same = Sheet("a.pdf", 7, "S1", rec, readings=("A",))
    other = Sheet("b.pdf", 2, "S1", rec, readings=("B",))
    assert mark_duplicates([a, same]) == [a] and a.status == "ok"
    assert mark_duplicates([a, other]) == [a, other] and a.status == other.status == "duplicate"
    rebuilt = Sheet("b.pdf", 3, "S2", rec, readings=("A",))                   # two sheets, one student
    c = Sheet("a.pdf", 1, "S1", rec, readings=("A",))
    assert [s.status for s in mark_duplicates([c, rebuilt])] == ["duplicate", "duplicate"]


def test_the_script_runs_from_anywhere_and_takes_folders_and_patterns(tmp_path):
    run = subprocess.run([sys.executable, str(RECOVER), "--help"], cwd=tmp_path, capture_output=True,
                         text=True)
    assert run.returncode == 0 and "--keys" in run.stdout                     # finds yarats beside it
    scans = tmp_path / "scans"
    scans.mkdir()
    for name in ("b.pdf", "a.PNG", "notes.txt"):
        (scans / name).write_bytes(b"")
    files = _recover().scan_files([str(scans), str(scans / "*.pdf"), str(tmp_path / "missing.pdf")])
    assert [f.name for f in files] == ["a.PNG", "b.pdf", "b.pdf", "missing.pdf"]


# ---- the site -------------------------------------------------------------------------
@needs_latex
def test_the_site_puts_the_answer_key_in_the_qr_and_needs_no_key_for_it(tmp_path, filled_rat):
    from fastapi.testclient import TestClient

    from yarats.web.app import create_app

    from .conftest import sign_in
    from .test_course_admin import GROUPS, add_rat, roster
    data = tmp_path / "data"
    app = create_app(data)
    store = app.state.yarats.store
    store.add_course("ttm4100-2027v", "TTM4100", "2027V", "Kommunikasjon")
    admin, boss = TestClient(app), TestClient(app)
    sign_in(boss, "boss@example.com", course="ttm4100-2027v", role="admin")
    sign_in(admin, "root@example.com", site_admin=True)
    _, token = roster(boss, GROUPS.read_bytes())
    boss.post("/courses/ttm4100-2027v/students/apply", data={"token": token})
    add_rat(app, filled_rat)
    boss.post("/rats/test-rat/build")
    [build] = store.builds("test-rat")
    assert app.state.yarats.builds.wait(build["id"]) == "done", store.build(build["id"])["error"]
    sheet = app.state.yarats.rats.get("test-rat").key.sheets[0]
    sid, blob = parse_qr(sheet.qr)
    assert sheet.qr.startswith("Y2:") and sid == sheet.sheet_id
    rec = open_blob(blob, sid)                                                # no key
    assert (rec.course_code, rec.semester, rec.login) == ("TTM4100", "2027V", "karinor")
    irat = app.state.yarats.rats.get("test-rat").rat.irat_questions
    assert [row.question for row in rec.rows] == [irat.index(q.question_id) for q in sheet.questions]
    assert not (data / qrkey.KEYRING).exists()                               # no key file made
    assert admin.post("/admin/recovery-key").status_code in (404, 405)       # nor offered
    page = admin.get("/help/site").text
    assert "recovery/README.md" in page and "Recovery key" not in page and "--keys" not in page
