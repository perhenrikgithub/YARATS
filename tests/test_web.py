"""The scanning website, end to end: real sheets, simulated phone photos, the API."""
import json
import shutil

import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("fastapi")
if not shutil.which("pdflatex"):
    pytest.skip("pdflatex not installed", allow_module_level=True)

from fastapi.testclient import TestClient

from yarats.build_sheets import build
from yarats.grading import grade_sheet
from yarats.key import KeySheet
from yarats.ratfile import load_rat
from yarats.web.app import create_app

from . import photo_sim as sim

CODE = "test-code-123"


@pytest.fixture
def env(filled_rat, roster, tmp_path):
    res = build(filled_rat, roster, tmp_path / "out")
    key = json.loads(res["key"].read_text())
    app = create_app(filled_rat, res["key"], tmp_path / "data", token=CODE)
    client = TestClient(app)
    assert client.get(f"/?t={CODE}", follow_redirects=False).status_code == 303
    pages = {}

    def page(i):                     # sheet i (0-based) starts on PDF page 2*i+1
        if i not in pages:
            pages[i] = sim.render_page(res["pdf"], 2 * i + 1, tmp_path)
        return pages[i].copy()

    return {"client": client, "key": key, "rat": load_rat(filled_rat), "page": page,
            "media": tmp_path / "data" / "scans"}


def counts(sheet):
    return [len(q["options"]) for q in sheet["questions"]]


def confirm(client, sid):
    return client.post(f"/api/sheet/{sid}/confirm").json()


def images(env, sid):
    return sorted(env["media"].glob(f"{sid}-*.jpg"))


def upload(client, jpg, **form):
    return client.post("/api/scan", files={"photo": ("p.jpg", jpg, "image/jpeg")},
                       data={k: str(v) for k, v in form.items()}).json()


def test_access_code_required(env, filled_rat, tmp_path):
    fresh = TestClient(env["client"].app)
    assert fresh.get("/").status_code == 401
    assert fresh.get("/api/progress").status_code == 401
    assert fresh.get("/?t=wrong").status_code == 401
    r = fresh.get(f"/scan?t={CODE}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/scan")
    assert fresh.get("/scan").status_code == 200           # cookie set
    assert fresh.get("/static/app.css").status_code == 200  # static needs no code


def test_clean_sheet_is_graded_automatically(env):
    c, key, rat = env["client"], env["key"], env["rat"]
    sheet = key["sheets"][0]
    img = env["page"](0)
    letters = {}
    for pos, n in enumerate(counts(sheet), start=1):
        k = (pos * 7) % n
        sim.fill(img, pos, k)
        letters[pos] = "ABCDE"[k]
    s = upload(c, sim.phone(img))
    assert s["ok"], s
    sid = sheet["sheet_id"]
    assert s["sheet_id"] == sid and not s["pending"]
    assert s["needs_confirm"] and s["status"] == "to_confirm"  # clean, but every scan is confirmed by a TA
    assert [r["final"] for r in s["rows"]] == [letters[p] for p in sorted(letters)]
    assert s["points"] == grade_sheet(rat, KeySheet.from_dict(sheet), letters).points
    assert c.get(s["overlay"]).status_code == 200
    assert len(images(env, sid)) == 2 + len(letters)          # photo, overlay, one crop per row

    dup = upload(c, sim.phone(img, seed=2))                  # same sheet again
    assert dup["duplicate"] and not dup["ok"]
    again = upload(c, sim.phone(img, seed=2), replace="true")
    assert again["ok"] and again["replaced"] and again["needs_confirm"]

    done = confirm(c, sid)                   # the data stays, the photos go (both scans)
    assert done["status"] == "done" and not done["needs_confirm"]
    assert images(env, sid) == [] and done["overlay"] is None
    assert all(r["crop"] is None for r in done["rows"])
    assert [r["final"] for r in done["rows"]] == [letters[p] for p in sorted(letters)]
    assert c.get(s["overlay"]).status_code == 404
    assert c.get("/api/progress").json() == {"expected": 4, "scanned": 1, "needs_ta": 0,
                                             "to_confirm": 0, "done": 1, "missing": 3,
                                             "finished": 1, "flagged": 0, "flagged_left": 0}
    assert c.get(f"/sheet/{sid}").status_code == 200


def test_changed_answer_goes_to_ta_then_resolves(env):
    c, sheet = env["client"], env["key"]["sheets"][1]
    img = env["page"](1)
    n = counts(sheet)
    for pos in range(1, len(n) + 1):
        sim.fill(img, pos, 0)
    sim.cross(img, 3, 1)          # changed mind on row 3: X in B
    s = upload(c, sim.phone(img))
    assert s["ok"] and s["status"] == "needs_ta" and s["pending"] == [3] and s["needs_confirm"]
    row3 = s["rows"][2]
    assert row3["auto"] == "review" and row3["crop"] and c.get(row3["crop"]).status_code == 200

    bad = c.post(f"/api/sheet/{sheet['sheet_id']}/answer", json={"position": 3, "value": "Z"})
    assert bad.status_code == 422
    early = confirm(c, sheet["sheet_id"])
    assert not early["ok"] and early["pending"] == [3] and "3" in early["hint"]
    assert images(env, sheet["sheet_id"])                    # still there for the review
    s = c.post(f"/api/sheet/{sheet['sheet_id']}/answer", json={"position": 3, "value": "B"}).json()
    assert s["rows"][2]["final"] == "B" and s["rows"][2]["source"] == "ta"
    assert s["status"] == "to_confirm" and s["needs_confirm"] and not s["pending"]
    s = confirm(c, sheet["sheet_id"])
    assert s["status"] == "done" and images(env, sheet["sheet_id"]) == []
    page = c.get(f"/sheet/{sheet['sheet_id']}")
    assert page.status_code == 200 and "Change log" in page.text


def test_empty_and_dotted_rows_go_to_ta(env):
    """Every question should be answered: an empty row or a mere dot is never scored
    blank automatically; the TA decides."""
    c, sheet = env["client"], env["key"]["sheets"][1]
    sid = sheet["sheet_id"]
    img = env["page"](1)
    for pos in range(1, len(counts(sheet)) + 1):
        if pos not in (7, 9):
            sim.fill(img, pos, 0)
    sim.dot(img, 9, 2)            # row 9: just a dot; row 7: nothing at all
    s = upload(c, sim.phone(img))
    assert s["ok"] and s["status"] == "needs_ta" and s["pending"] == [7, 9]
    r7, r9 = s["rows"][6], s["rows"][8]
    assert r7["auto"] == "review" and r7["reason"] == "empty" and r7["reason_text"]
    assert r9["auto"] == "review" and r9["reason"] in ("empty", "faint")
    assert r7["crop"] and c.get(r7["crop"]).status_code == 200

    c.post(f"/api/sheet/{sid}/answer", json={"position": 7, "value": "blank"})
    s = c.post(f"/api/sheet/{sid}/answer", json={"position": 9, "value": "C"}).json()
    assert not s["pending"] and confirm(c, sid)["status"] == "done"
    assert s["rows"][6]["final"] == "blank" and s["rows"][6]["source"] == "ta"
    assert s["rows"][8]["final"] == "C"


def test_unreadable_photos_give_hints(env):
    c, sheet = env["client"], env["key"]["sheets"][3]
    white = cv2.imencode(".jpg", 255 * (env["page"](3) * 0 + 1))[1].tobytes()
    s = upload(c, white)
    assert not s["ok"] and "corner" in s["hint"]
    assert not upload(c, b"not a picture")["ok"]

    img = env["page"](3)
    sim.blank_qr(img)
    for pos in range(1, len(counts(sheet)) + 1):
        sim.fill(img, pos, 2)
    s = upload(c, sim.phone(img))
    assert not s["ok"] and s["ask_sheet_id"]
    typed = sheet["sheet_id"][:4].lower() + "-" + sheet["sheet_id"][4:8] + "-" + sheet["sheet_id"][8]
    s = upload(c, sim.phone(img), sheet_id=typed)
    assert s["ok"] and s["sheet_id"] == sheet["sheet_id"] and not s["pending"]
    assert not upload(c, sim.phone(img), sheet_id="XXXX-XXXX-X")["ok"]


def test_manual_entry_and_export(env):
    c, sheet = env["client"], env["key"]["sheets"][0]
    sid = sheet["sheet_id"]
    assert c.get(f"/manual?q={sid[:4]}-{sid[4:8]}-{sid[8]}", follow_redirects=False).status_code == 303
    assert "a valid sheet ID" in c.get("/manual?q=nonsense").text
    for pos in range(1, len(counts(sheet)) + 1):
        s = c.post(f"/api/sheet/{sid}/answer", json={"position": pos, "value": "A"}).json()
    assert s["status"] == "done" and s["rows"][0]["source"] == "manual"
    csv = c.get("/export.csv")
    assert csv.status_code == 200 and sheet["student"]["name"] in csv.text
    for url in ("/", "/scan", "/manual", f"/sheet/{sid}"):
        assert c.get(url).status_code == 200, url
    assert c.get("/media/../yarats.db").status_code == 404
    assert c.get("/sheet/NOTASHEET").status_code == 404


def test_retake_discards_the_scan(env):
    """Retake photo: the scan waiting for confirmation is dropped, the sheet is not
    scanned again, and the next photo goes in as a first scan (no duplicate prompt)."""
    c, sheet = env["client"], env["key"]["sheets"][2]
    sid = sheet["sheet_id"]
    img = env["page"](2)
    for pos in range(1, len(counts(sheet)) + 1):
        sim.fill(img, pos, 1)
    s = upload(c, sim.phone(img))
    assert s["ok"] and s["status"] == "to_confirm" and s["progress"]["scanned"] >= 1
    d = c.post(f"/api/sheet/{sid}/discard").json()
    assert d["status"] == "not_scanned" and images(env, sid) == []
    assert d["progress"]["missing"] == d["progress"]["expected"] - d["progress"]["scanned"]
    again = upload(c, sim.phone(img, seed=3))
    assert again["ok"] and not again.get("duplicate") and again["status"] == "to_confirm"
    done = confirm(c, sid)
    assert done["status"] == "done" and "progress" in done
    late = c.post(f"/api/sheet/{sid}/discard").json()      # confirmed: replace by scanning instead
    assert late["ok"] is False
    assert any(ch["new"] == "scan discarded (retake)" for ch in c.app.state.store.changes(sid))
