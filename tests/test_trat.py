"""The tRAT (docs/website.md, The tRAT): team cards, scratching from several phones with the
server deciding, the staff's fixes, and each student's tRAT score."""
import json
import re
import shutil
import threading

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from yarats.build_sheets import plan_sheet
from yarats.key import AnswerKey
from yarats.layout import load_layout
from yarats.ratfile import RatFileError, Student, load_rat
from yarats.trat import grade_card, plan_card
from yarats.web.results import course_scores
from yarats.web.trat import card_of, digest, new_credentials
from yarats.web.workflow import stage

from .conftest import EXAMPLES, sign_in, site_with_sheets

RAT = EXAMPLES / "test_example.json"


# ---- the card and its score (the library) --------------------------------------------
def test_a_card_shuffles_options_per_team_and_keeps_the_question_order():
    rat = load_rat(RAT)
    a, b = plan_card(rat, "1", seed=1), plan_card(rat, "2", seed=2)
    assert [q.question_id for q in a.questions] == rat.trat_questions == [q.question_id for q in b.questions]
    assert [q.options for q in a.questions] != [q.options for q in b.questions]
    assert plan_card(rat, "1", seed=1).questions == a.questions                  # same seed, same card
    assert a.option(1, next(iter(a.winning(rat, 1)))) == rat.questions["q01"].correct


def test_only_the_first_scratch_gives_the_point():
    rat = load_rat(RAT)
    card = plan_card(rat, "1", seed=7)
    right = {q.position: next(iter(card.winning(rat, q.position))) for q in card.questions}
    wrong = {p: next(x for x in card.letters(p) if x != right[p]) for p in right}
    g = grade_card(rat, card, {1: [right[1]], 2: [wrong[2], right[2]], 3: [wrong[3]]})
    assert (g.points, g.max_points) == (1, 10)
    assert [(r.found, r.first_right) for r in g.rows[:4]] == [(True, True), (True, False), (False, False),
                                                              (False, False)]
    rat.questions["q02"].accepted = [card.option(2, wrong[2]), rat.questions["q02"].correct]  # adjusted later
    rat.questions["q01"].counts = False
    g = grade_card(rat, card, {1: [right[1]], 2: [wrong[2], right[2]]})
    assert (g.points, g.max_points) == (1, 9)


# ---- the site ------------------------------------------------------------------------
@pytest.fixture
def site(tmp_path):
    """The example RAT with sheets for four students (teams 1, 1, 2 and 3), team sheets for
    the three teams (made here, without LaTeX), an admin signed in, and two phones."""
    students = [Student("s1", "Kari Nordmann", "kari", "1"), Student("s2", "Ola Ås", "ola", "1"),
                Student("s3", "Per Berg", "per", "2"), Student("s4", "Siv Dal", "siv", "3")]
    site = site_with_sheets(tmp_path, RAT, students)
    app, c, rat = site["app"], site["c"], site["rat"]
    links, rows = {}, []
    for team in ("1", "2", "3"):
        card = plan_card(rat, team)
        token, code = new_credentials()
        links[team] = {"token": token, "code": code}
        rows.append({"team": team, "token_hash": digest(token), "code_hash": digest(code),
                     "seed": str(card.seed),
                     "questions": json.dumps([{"position": q.position, "question_id": q.question_id,
                                               "options": q.options} for q in card.questions])})
    c.store.save_team_sheets(rat.id, None, rows)
    cards = {r["team"]: card_of(r) for r in c.store.team_sheets(rat.id)}
    return {**site, "links": links, "cards": cards, "phone1": TestClient(app), "phone2": TestClient(app)}


def letters(site, team, position):
    """(right letter, wrong letters) for a question on a team's card."""
    card = site["cards"][team]
    win = card.winning(site["rat"], position)
    return next(iter(win)), [x for x in card.letters(position) if x not in win]


def team_rat(client, rat_id, has=True, extra=None):
    """Save the RAT from the editor with its Team RAT box set so."""
    doc = client.get(f"/api/rats/{rat_id}").json()
    return client.put(f"/api/rats/{rat_id}", json={**doc, "team_rat": {"has": has, "extra": extra}})


def scratch(client, token, question, letter, seen):
    r = client.post(f"/t/{token}/scratch", json={"question": question, "letter": letter, "seen": seen})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_card_waits_for_the_tra_to_open_and_closes(site):
    phone, staff, rid, token = site["phone1"], site["staff"], site["rat"].id, site["links"]["1"]["token"]
    page = phone.get(f"/t/{token}")
    assert page.status_code == 200 and "Team 1" in page.text and "yarats_device" in page.headers["set-cookie"]
    card = phone.get(f"/t/{token}/card").json()
    assert card["state"] == "waiting" and "questions" not in card                 # nothing before it opens
    assert scratch(phone, token, 1, "A", 0)["result"] == "closed"

    assert staff.post(f"/rats/{rid}/trat/open").status_code == 200
    card = phone.get(f"/t/{token}/card").json()
    assert card["state"] == "open" and len(card["questions"]) == 10 and card["points"] == 0
    q1 = card["questions"][0]
    assert q1 == {"n": 1, "letters": "ABCD", "seen": 0, "scratched": [], "found": False, "point": False,
                  "counts": True}                                                  # no answer given away

    right, _ = letters(site, "1", 1)
    out = scratch(phone, token, 1, right, 0)
    assert out["result"] == "right" and out["card"]["points"] == 1
    assert staff.post(f"/rats/{rid}/trat/close").status_code == 200
    out = phone.get(f"/t/{token}/card").json()
    assert len(out.pop("v")) == 16                                                  # the card's version
    assert out == {"team": "1", "title": site["rat"].title, "state": "closed", "points": 1, "max": 10,
                   "done": False}
    assert scratch(phone, token, 2, "A", 0)["result"] == "closed"
    assert [(a["field"], a["new"]) for a in site["c"].store.audit("rat", rid)][:2] == [
        ("trat_state", "closed"), ("trat_state", "open")]


def test_a_poll_with_the_cards_version_says_same_until_something_changes(site):
    """Most polls: the phone sends its card's version; unchanged, the answer is only
    "same" (and the time left). Any change shows: another phone's scratch, a void, the
    time limit, the scoring, closing, opening again."""
    c, staff, rid = site["c"], site["staff"], site["rat"].id
    phone, other, token = site["phone1"], site["phone2"], site["links"]["1"]["token"]
    poll = lambda v: phone.get(f"/t/{token}/card", params={"v": v}).json()     # noqa: E731
    v0 = phone.get(f"/t/{token}/card").json()["v"]
    assert poll(v0) == {"v": v0, "same": True}                                    # waiting: nothing new
    assert staff.post(f"/rats/{rid}/trat/open").status_code == 200
    card = poll(v0)
    assert "same" not in card and card["state"] == "open" and len(card["questions"]) == 10
    v1 = card["v"]
    assert poll(v1) == {"v": v1, "same": True}
    assert poll("an-old-version")["v"] == v1 and "questions" in poll("an-old-version")
    assert "questions" in phone.get(f"/t/{token}/card").json()                    # no version: the card

    _, wrong = letters(site, "1", 1)
    out = scratch(other, token, 1, wrong[0], 0)                                   # another phone scratches
    assert out["result"] == "wrong" and out["card"]["v"] != v1
    card = poll(v1)
    assert card["v"] == out["card"]["v"] and card["questions"][0]["seen"] == 1
    v2 = card["v"]
    assert poll(v2)["same"] and site["links"]["2"]["token"] != token
    scratch(other, site["links"]["2"]["token"], 1, "A", 0)                         # another team's card: same
    assert poll(v2) == {"v": v2, "same": True}

    sid = c.store.scratches(team_sheet_id=c.trat.lookup(token)["id"])[0]["id"]
    c.store.void_scratch(sid, "a mis-tap", site["uid"])                           # a void
    card = poll(v2)
    assert card["v"] != v2 and card["questions"][0]["scratched"] == []
    v3 = card["v"]

    staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "10"})                 # a time limit
    card = poll(v3)
    assert card["v"] != v3 and 590 <= card["left"] <= 600
    v4 = card["v"]
    same = poll(v4)
    assert same["same"] and 590 <= same["left"] <= 600                            # "same" carries the time

    data = json.loads(c.store.rat(rid)["data"])
    data["questions"][0]["note"] = "a typo fixed"                                 # the RAT itself changed
    c.store.save_rat_data(rid, data, site["rat"].title, None, site["uid"])
    card = poll(v4)
    assert card["v"] != v4 and "questions" in card
    v5 = card["v"]

    staff.post(f"/rats/{rid}/trat/close")
    card = poll(v5)
    assert card["state"] == "closed" and "same" not in card
    assert poll(card["v"]) == {"v": card["v"], "same": True}                      # closed: no time left


def test_two_phones_scratching_the_same_question(site):
    p1, p2, token = site["phone1"], site["phone2"], site["links"]["2"]["token"]
    site["staff"].post(f"/rats/{site['rat'].id}/trat/open")
    p1.get(f"/t/{token}"), p2.get(f"/t/{token}")             # each phone gets its id (a cookie)
    right, wrong = letters(site, "2", 3)
    first = scratch(p1, token, 3, wrong[0], 0)
    assert first["result"] == "wrong"
    late = scratch(p2, token, 3, wrong[1], 0)                 # p2 didn't know of p1's scratch
    assert late["result"] == "stale"
    q3 = late["card"]["questions"][2]
    assert q3["scratched"] == [{"letter": wrong[0], "right": False}] and q3["seen"] == 1
    assert scratch(p1, token, 3, wrong[0], 0)["result"] == "repeat"   # a retry after a lost answer
    assert scratch(p2, token, 3, right, 1)["result"] == "right"
    out = scratch(p1, token, 3, wrong[1], 1)
    assert out["result"] == "found" and out["card"]["questions"][2]["point"] is False
    assert p1.post(f"/t/{token}/scratch", json={"question": 11, "letter": "A", "seen": 0}).status_code == 422
    assert p1.post(f"/t/{token}/scratch", json={"question": 3, "letter": "F", "seen": 2}).status_code == 422
    rows = site["c"].store.scratches(rat_id=site["rat"].id)
    assert [(r["attempt"], r["letter"]) for r in rows] == [(1, wrong[0]), (2, right)]
    assert len({r["device"] for r in rows}) == 2 and all(r["device"] for r in rows)


def test_many_phones_at_once_make_one_first_attempt(site):
    c, rid = site["c"], site["rat"].id
    site["staff"].post(f"/rats/{rid}/trat/open")
    view = c.rats.get(rid)
    row = next(r for r in c.store.team_sheets(rid) if r["team"] == "3")
    results = []
    gate = threading.Barrier(8)

    def go(letter):
        gate.wait()
        results.append(c.trat.scratch(view, row, 5, letter, 0, device=f"phone-{letter}"))
    threads = [threading.Thread(target=go, args=(x,)) for x in "ABCDABCD"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r in ("right", "wrong") for r in results) == 1
    assert all(r in ("stale", "repeat", "found") for r in results if r not in ("right", "wrong"))
    assert [s["attempt"] for s in c.store.scratches(team_sheet_id=row["id"])] == [1]


def test_the_short_code_and_wrong_links(site):
    phone, code = site["phone1"], site["links"]["1"]["code"]
    typed = f"{code[:4].lower()}-{code[4:8]}-{code[8]}"
    r = phone.post("/t", data={"code": typed}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/t/{code}"
    assert phone.get(f"/t/{code}/card").json()["team"] == "1"
    r = phone.post("/t", data={"code": "AAAA-AAAA-A"})
    assert r.status_code == 404 and "No team sheet has this code" in r.text
    assert phone.get("/t/notatokenatall").status_code == 404
    assert "Type the code" in phone.get("/t").text
    r = phone.post(f"/t/{site['links']['1']['token']}/scratch",
                   content='{"question": 1, "letter": "A", "seen": 0}',
                   headers={"Content-Type": "text/plain"})
    assert r.status_code in (415, 422) and not site["c"].store.scratches(rat_id=site["rat"].id)


def test_the_staff_fix_cards_and_set_scores(site):
    c, staff, rid, token = site["c"], site["staff"], site["rat"].id, site["links"]["1"]["token"]
    staff.post(f"/rats/{rid}/trat/open")
    right, wrong = letters(site, "1", 1)
    scratch(site["phone1"], token, 1, wrong[0], 0)                       # a mis-tap
    mistap = c.store.scratches(rat_id=rid)[0]
    void = f"/rats/{rid}/trat/void"
    assert staff.post(void, data={"scratch": mistap["id"], "reason": ""}).status_code == 422
    assert staff.post(void,
                      data={"scratch": mistap["id"], "reason": "tapped by the TA's elbow"}).status_code == 200
    assert scratch(site["phone1"], token, 1, right, 1)["card"]["points"] == 1   # first one that counts
    log = c.store.audit("scratch", f"{rid}/1")[0]
    assert (log["field"], log["old"], log["new"], log["user_id"]) == (
        "question 1", wrong[0], "voided: tapped by the TA's elbow", site["uid"])

    r2, _ = letters(site, "2", 1)
    scratch(site["phone2"], site["links"]["2"]["token"], 1, r2, 0)
    gone = staff.post(f"/rats/{rid}/trat/scratch", data={"card": 1, "question": 1, "letter": "A"})
    assert gone.status_code in (404, 405)                                 # TAs don't scratch for a team
    staff.post(f"/rats/{rid}/trat/close")

    page = staff.get(f"/rats/{rid}/trat")
    assert page.status_code == 200 and "Team 3" in page.text and "Kari Nordmann" in page.text
    assert "Team 1" in staff.get(f"/rats/{rid}/trat/cards").text

    # each student's score: Kari absent, Ola sat with team 2 (by hand), Per team 2, Siv team 3 (nothing)
    kari = next(s.sheet_id for s in c.store.answer_key(rid).sheets if s.student.id == "s1")
    staff.post(f"/sheet/{kari}/no-sheet", data={"kind": "absent"})
    assert staff.post(f"/rats/{rid}/trat/score", data={"student_id": "s2", "points": "4"}).status_code == 422
    assert staff.post(f"/rats/{rid}/trat/score", data={"student_id": "s2", "points": "11",
                                                     "reason": "x"}).status_code == 422
    staff.post(f"/rats/{rid}/trat/score",
               data={"student_id": "s2", "points": "1", "reason": "sat with team 2"})
    view = c.rats.get(rid)
    scores = c.trat.student_scores(view, view.sheets.states())
    assert {s: v["points"] for s, v in scores.items()} == {"s1": 0, "s2": 1, "s3": 1, "s4": 0}
    assert scores["s2"]["how"] == "set by hand: sat with team 2"
    assert c.store.audit("trat_score", f"{rid}/s2")[0]["new"] == "1: sat with team 2"
    staff.post(f"/rats/{rid}/trat/score", data={"student_id": "s2", "points": ""})   # back to the team's
    assert c.trat.student_scores(view, view.sheets.states())["s2"]["points"] == 1

    table = course_scores(c, site["course"])
    rats = [(r["label"], r["max"], r["trat"]["max"], r["included"], r["why"]) for r in table["rats"]]
    assert rats == [("RAT 3", 10, 10, False, "3 of 4 sheets not finished yet")]
    cells = {s["id"]: s["cells"][0] for s in table["students"]}
    assert cells["s1"] == {"irat": 0, "trat": 0, "total": 0.0, "dropped": False}   # given 0: no sheet
    assert {s: cell["trat"] for s, cell in cells.items()} == {"s1": 0, "s2": 1, "s3": 1, "s4": 0}
    assert cells["s2"]["total"] is None                                    # no iRAT score yet
    assert all(s["total"] is None for s in table["students"])              # the RAT doesn't count yet
    csv = staff.get(f"/courses/{site['course']}/scores.csv").text.splitlines()
    assert csv[0] == "student_id,name,login,team,Total (%)"               # only what is ready
    assert "not finished yet" in staff.get(f"/courses/{site['course']}/scores").text
    staff.post(f"/rats/{rid}/in-scores", data={"include": "0"})          # left out by hand
    table = course_scores(c, site["course"])
    assert [r["why"] for r in table["rats"]] == ["Left out by hand"] and not table["any"]


def test_cancelling_the_trat_counts_the_irat(site):
    c, staff, rid, token = site["c"], site["staff"], site["rat"].id, site["links"]["1"]["token"]
    staff.post(f"/rats/{rid}/trat/open")
    right, _ = letters(site, "1", 1)
    scratch(site["phone1"], token, 1, right, 0)
    assert staff.post(f"/rats/{rid}/trat/cancel").status_code == 200
    assert staff.post(f"/rats/{rid}/trat/cancel").status_code == 409
    assert site["phone1"].get(f"/t/{token}/card").json()["state"] == "cancelled"
    assert scratch(site["phone1"], token, 2, "A", 0)["result"] == "closed"
    sheets = {s.student.id: s.sheet_id for s in c.store.answer_key(rid).sheets}
    staff.post(f"/sheet/{sheets['s2']}/no-sheet", data={"kind": "score", "points": "7"})
    staff.post(f"/sheet/{sheets['s3']}/no-sheet", data={"kind": "absent"})
    view = c.rats.get(rid)
    scores = c.trat.student_scores(view, view.sheets.states())
    assert {s: v["points"] for s, v in scores.items()} == {"s1": None, "s2": 7, "s3": 0, "s4": None}
    assert scores["s2"]["how"] == "tRAT cancelled: the iRAT score"
    assert "Cancelled" in staff.get(f"/rats/{rid}").text
    staff.post(f"/rats/{rid}/trat/open")                                 # undone
    assert site["phone1"].get(f"/t/{token}/card").json()["points"] == 1


def test_scores_wait_for_the_close_and_team_sheets_stay_once_scratched(site):
    c, rid = site["c"], site["rat"].id
    site["staff"].post(f"/rats/{rid}/trat/open")
    right, _ = letters(site, "3", 1)
    scratch(site["phone1"], site["links"]["3"]["token"], 1, right, 0)
    view = c.rats.get(rid)
    assert c.trat.student_scores(view, view.sheets.states())["s4"]["points"] is None   # still open
    with pytest.raises(ValueError):
        c.store.save_team_sheets(rid, None, [])
    with pytest.raises(ValueError):
        c.store.discard_sheets(rid)
    with pytest.raises(RatFileError, match="scratched"):
        c.builds.start(rid)
    c.rats.close(rid, site["uid"])                                     # closing the RAT closes its tRAT
    view = c.rats.get(rid)
    assert view.row["trat_state"] == "closed"
    assert c.trat.student_scores(view, view.sheets.states())["s4"]["points"] == 1
    assert site["staff"].post(f"/rats/{rid}/trat/open").status_code == 409


def test_a_new_roster_leaves_a_closed_rats_scores_alone(site):
    """Also a student whose sheet was printed without a team: they don't get the tRAT score
    of a team they join later."""
    c, rid, course = site["c"], site["rat"].id, site["course"]
    late = Student("s5", "Eli Vik", "eli", None)
    c.store.save_students(course, [late])
    c.rats.import_key(AnswerKey(rid, "v2", [plan_sheet(site["rat"], late)]), add=True)
    site["staff"].post(f"/rats/{rid}/trat/open")
    right, _ = letters(site, "1", 1)
    scratch(site["phone1"], site["links"]["1"]["token"], 1, right, 0)
    for s in c.store.answer_key(rid).sheets:
        c.store.set_no_sheet(s.sheet_id, "score", 5)
    c.rats.close(rid, site["uid"])

    def scores():
        return {s["id"]: (s["team"], s["cells"][0]["irat"], s["cells"][0]["trat"], s["total"])
                for s in course_scores(c, course)["students"]}
    before = scores()
    assert before["s1"] == ("1", 5, 1, 38.0)
    assert before["s5"] == (None, 5, None, 50.0)                       # no team card: the iRAT alone
    c.store.save_students(course, [Student("s1", "Kari Nordmann", "kari", "2"),
                                   Student("s5", "Eli Vik", "eli", "1")])
    assert {i: v[1:] for i, v in scores().items()} == {i: v[1:] for i, v in before.items()}
    assert (scores()["s1"][0], scores()["s5"][0]) == ("2", "1")        # the table shows today's teams


def test_the_rat_page_shows_its_steps_and_the_trat(site):
    c, staff, rid = site["c"], site["staff"], site["rat"].id
    page = staff.get(f"/rats/{rid}").text
    assert 'class="steps-bar"' in page and 'id="trat"' in page and "Open the tRAT" in page
    assert "Cancel the tRAT" in page and "Delete this RAT" in page
    st = stage(c.store, c.rats.get(rid))
    assert st["current"] == "print" and st["headline"][0] == "Ready to print"
    build = c.store.new_build(rid, "v2", site["uid"])
    c.store.add_download(build, site["uid"])
    st = stage(c.store, c.rats.get(rid))
    assert st["current"] == "class" and st["steps"][2]["detail"] == "Downloaded by Boss"
    staff.post(f"/rats/{rid}/trat/open")
    assert "Teams are scratching" in staff.get(f"/rats/{rid}").text
    assert stage(c.store, c.rats.get(rid))["headline"][0] == "tRAT open"
    course = staff.get(f"/courses/{site['course']}").text
    assert "tRAT open" in course and "Details" in course and "See all sheets" not in course
    assert team_rat(staff, rid, has=False).status_code == 409                    # built: decided already
    assert team_rat(staff, rid).status_code == 200                                # as it is: fine


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex not installed")
def test_the_team_sheets_come_with_the_students_sheets(site):
    c, staff = site["c"], site["staff"]
    data = json.loads(RAT.read_text())
    data["rat"]["id"], data["rat"]["title"] = "rat-four", "RAT 4 · Again"
    rat = load_rat(RAT)
    rat.id, rat.title = "rat-four", "RAT 4 · Again"
    c.rats.import_rat(rat, data, site["course"])
    assert "The RAT will include a Team RAT" in staff.get("/rats/rat-four").text
    draft = stage(c.store, c.rats.get("rat-four"))
    assert [st["state"] for st in draft["steps"]] == ["current"] + ["todo"] * 6
    assert staff.post("/rats/rat-four/build", follow_redirects=False).status_code == 303
    build = c.store.builds("rat-four")[0]["id"]
    assert c.builds.wait(build) == "done"
    tex = (c.builds.folder / str(build) / "sheets.tex").read_text()
    assert tex.count(r"\begin{iratsheet}") == 4 and tex.count(r"\begin{tratsheet}") == 3
    order = [m.group(1) for m in re.finditer(r"\\begin\{(tratsheet|tratcopy|iratsheet)\}", tex)]
    assert order == ["tratsheet", "iratsheet", "iratsheet",                        # a stack per team: teams
                     "tratsheet", "iratsheet", "tratsheet", "iratsheet"]           # of 1-2 share the QR sheet
    assert "url={http://testserver/t/" in tex and "where={testserver/t}" in tex
    assert [r["build_id"] for r in c.store.team_sheets("rat-four")] == [build] * 3
    token = tex.split("url={http://testserver/t/")[1].split("}")[0]
    assert site["phone1"].get(f"/t/{token}/card").json()["team"] == "1"

    assert c.store.downloads("rat-four") == []
    assert staff.get(f"/builds/{build}/sheets.pdf").status_code == 200
    assert [d["name"] for d in c.store.downloads("rat-four")] == ["Boss"]
    assert "Downloaded by <b>Boss</b>" in staff.get("/rats/rat-four").text

    c.store.save_students(site["course"], [Student("s5", "Nora Ny", "nora", "4")])   # a new team joins
    staff.post("/rats/rat-four/build", data={"missing": "1"})
    late = c.store.builds("rat-four")[0]["id"]
    assert late != build and c.builds.wait(late) == "done"
    tex = (c.builds.folder / str(late) / "sheets.tex").read_text()
    assert tex.count(r"\begin{iratsheet}") == 1 and tex.count(r"\begin{tratsheet}") == 1
    assert tex.count(r"\begin{tratcopy}") == 0
    assert sorted(r["team"] for r in c.store.team_sheets("rat-four")) == ["1", "2", "3", "4"]

    data["rat"]["id"], rat.id = "rat-five", "rat-five"
    data["rat"]["title"] = rat.title = "RAT 5 · Alone"
    c.rats.import_rat(rat, data, site["course"])
    assert team_rat(staff, "rat-five", has=False).json()["has_trat"] is False
    assert "The RAT has no Team RAT" in staff.get("/rats/rat-five").text
    staff.post("/rats/rat-five/build")
    assert c.builds.wait(c.store.builds("rat-five")[0]["id"]) == "done"
    assert c.store.team_sheets("rat-five") == [] and 'id="trat"' not in staff.get("/rats/rat-five").text


def _finish_irat(site, points: dict[str, int]) -> None:
    """Every student's iRAT finished with a score by hand."""
    c = site["c"]
    for s in c.store.answer_key(site["rat"].id).sheets:
        c.store.set_no_sheet(s.sheet_id, "score", points[s.student.id])


def test_the_scores_have_a_total_per_rat_and_a_weighting(site):
    c, staff, rid, course = site["c"], site["staff"], site["rat"].id, site["course"]
    _finish_irat(site, {"s1": 10, "s2": 5, "s3": 0, "s4": 8})
    table = course_scores(c, course)
    assert table["weight"] == 30 and table["rats"][0]["why"] == "The tRAT hasn't been held"
    staff.post(f"/rats/{rid}/trat/open")
    right, _ = letters(site, "1", 1)
    scratch(site["phone1"], site["links"]["1"]["token"], 1, right, 0)         # team 1: 1 of 10
    assert course_scores(c, course)["rats"][0]["why"] == "The tRAT is still open"
    staff.post(f"/rats/{rid}/trat/close")
    table = course_scores(c, course)
    by = {s["id"]: s for s in table["students"]}
    assert table["rats"][0]["included"] and table["any"]
    assert by["s1"]["cells"][0] == {"irat": 10, "trat": 1, "total": 73.0, "dropped": False}   # .7*100 + .3*10
    assert by["s1"]["total"] == 73.0
    page = staff.get(f"/courses/{course}/scores").text
    assert "iRAT 70 % and tRAT 30 %" in page and "73.0 %" in page

    settings = f"/courses/{course}/scores/settings"
    assert 'data-dialog="scores-settings"' in page                          # the cogwheel
    assert 'name="best" type="number" min="1" max="99" step="1" value="" required\n          disabled' in page
    assert staff.post(settings, data={"trat": "101"}).status_code == 422
    assert staff.post(settings, data={"trat": "50", "best": "0"}).status_code == 422
    staff.post(settings, data={"trat": "50", "best": ""})
    by = {s["id"]: s for s in course_scores(c, course)["students"]}
    assert by["s1"]["cells"][0]["total"] == 55.0                             # .5 * 100 + .5 * 10
    csv = staff.get(f"/courses/{course}/scores.csv").text.splitlines()
    assert csv[0] == "student_id,name,login,team,Total (%),iRAT 3 (of 10),tRAT 3 (of 10),RAT 3 total (%)"
    assert "s1,Kari Nordmann,kari,1,55.0,10,1,55.0" in csv

    assert staff.post(f"/rats/{rid}/trat/cancel").status_code == 409         # completed: can't be cancelled
    assert "Cancel the tRAT" not in staff.get(f"/rats/{rid}").text
    live = staff.get(f"/rats/{rid}/trat").text                               # done: back to the RAT
    assert f'class="btn primary" href="/rats/{rid}#trat"' in live and "Cancel the tRAT" not in live
    ta = TestClient(site["app"])
    sign_in(ta, "ta@example.com", course=course)
    assert ta.post(settings, data={"trat": "10"}).status_code == 403                    # admins only
    assert 'data-dialog="scores-settings"' not in ta.get(f"/courses/{course}/scores").text
    assert ta.post(f"/rats/{rid}/close", follow_redirects=False).status_code == 303      # TAs close


def test_a_cancelled_trat_counts_the_irat_alone(site):
    c, staff, rid, course = site["c"], site["staff"], site["rat"].id, site["course"]
    _finish_irat(site, {"s1": 10, "s2": 5, "s3": 0, "s4": 8})
    staff.post(f"/rats/{rid}/trat/cancel")
    table = course_scores(c, course)
    by = {s["id"]: s for s in table["students"]}
    assert table["rats"][0]["included"] and not table["rats"][0]["trat_counts"]
    assert by["s2"]["cells"][0] == {"irat": 5, "trat": "-", "total": 50.0, "dropped": False}
    csv = staff.get(f"/courses/{course}/scores.csv").text.splitlines()
    assert csv[0] == "student_id,name,login,team,Total (%),iRAT 3 (of 10),RAT 3 total (%)"


def test_only_the_best_n_rats_count(site):
    """Two RATs: with the best 1 counting, each student's total is their better RAT, and
    the other is marked as dropped (each student their own)."""
    c, staff, course = site["c"], site["staff"], site["course"]
    staff.post(f"/rats/{site['rat'].id}/trat/cancel")                         # RAT 3: the iRAT alone
    _finish_irat(site, {"s1": 10, "s2": 2, "s3": 6, "s4": 8})
    data = json.loads(RAT.read_text())
    data["rat"]["id"], data["rat"]["title"] = "rat-five", "RAT 5 · Again"
    rat = load_rat(RAT)
    rat.id, rat.title = "rat-five", "RAT 5 · Again"
    c.rats.import_rat(rat, data, course)
    students = [s.student for s in c.store.answer_key(site["rat"].id).sheets]
    c.rats.import_key(AnswerKey(rat.id, load_layout().version, [plan_sheet(rat, s) for s in students]))
    for sheet in c.store.answer_key(rat.id).sheets:                           # no team sheets: no tRAT
        c.store.set_no_sheet(sheet.sheet_id, "score", {"s1": 4, "s2": 9, "s3": 6, "s4": 8}[sheet.student.id])
    table = course_scores(c, course)
    by = {s["id"]: s for s in table["students"]}
    assert [r["label"] for r in table["rats"]] == ["RAT 3", "RAT 5"] and table["best"] is None
    assert by["s1"]["total"] == 70.0 and by["s2"]["total"] == 55.0          # (100 + 40) / 2, (20 + 90) / 2

    staff.post(f"/courses/{course}/scores/settings", data={"trat": "30", "best": "1"})
    table = course_scores(c, course)
    by = {s["id"]: s for s in table["students"]}
    assert table["best"] == 1
    assert by["s1"]["total"] == 100.0 and [cell["dropped"] for cell in by["s1"]["cells"]] == [False, True]
    assert by["s2"]["total"] == 90.0 and [cell["dropped"] for cell in by["s2"]["cells"]] == [True, False]
    page = staff.get(f"/courses/{course}/scores").text
    assert "best 1</b> RAT" in page and 'class="rat dropped"' in page
    assert 'id="set-best-on" checked' in page and 'value="1" required\n          >' in page   # on, editable
    csv = staff.get(f"/courses/{course}/scores.csv").text.splitlines()
    assert csv[0].startswith('student_id,name,login,team,"Total (%, best 1 RATs)"')
    staff.post(f"/courses/{course}/scores/settings", data={"trat": "30", "best": ""})   # all again
    assert course_scores(c, course)["best"] is None


def test_the_question_only_sheets_per_team(site):
    from yarats.web.builds import extra_sheets
    assert [extra_sheets(n) for n in (1, 2, 3, 4, 5, 6, 7)] == [0, 0, 1, 1, 2, 2, 3]   # one sheet per two,
    rat = load_rat(RAT)                                                                # the QR sheet counted
    card = plan_card(rat, "1", seed=3)
    from yarats.trat import render_card
    tex = render_card(rat, card, "http://x/t/abc", "7K3F9QX2M", "x/t", extra=2)
    assert tex.count(r"\begin{tratcopy}") == 2 and tex.count("abc") == 1        # no QR code on the copies
    assert tex.count(r"\begin{tratquestion}") == 3 * len(card.questions)


def _opened_minutes_ago(site, minutes: int) -> None:
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    from yarats.web.db import Rat
    at = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with site["c"].store._write() as conn:
        rats = Rat.__table__
        conn.execute(update(rats).where(rats.c.id == site["rat"].id).values(trat_opened_at=at))


def test_the_time_limit_and_closing_by_itself(site):
    phone, staff, rid, token = site["phone1"], site["staff"], site["rat"].id, site["links"]["1"]["token"]
    assert staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "0"}).status_code == 422
    assert staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "181"}).status_code == 422
    staff.post(f"/rats/{rid}/trat/open")
    assert "left" not in phone.get(f"/t/{token}/card").json()                    # no limit: no countdown
    live = staff.get(f"/rats/{rid}/trat").text
    assert 'id="ttimer"' in live and "Time limit:" in live                       # the live view counts up

    staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "10"})                # stays at 00:00 when up
    assert 590 <= phone.get(f"/t/{token}/card").json()["left"] <= 600
    _opened_minutes_ago(site, 11)
    card = phone.get(f"/t/{token}/card").json()
    assert card["state"] == "open" and card["left"] == 0
    assert "of 10 min" in staff.get(f"/rats/{rid}/trat").text

    staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "10", "autoclose": "1"})   # closes by itself
    assert site["c"].store.rat(rid)["trat_autoclose"] is True
    assert phone.get(f"/t/{token}/card").json()["state"] == "closed"
    assert scratch(phone, token, 1, "A", 0)["result"] == "closed"
    log = site["c"].store.audit("rat", rid)
    assert (log[0]["field"], log[0]["new"], log[0]["user_id"]) == ("trat_state", "closed", None)

    staff.post(f"/rats/{rid}/trat/open")                                          # opened again: a new count
    card = phone.get(f"/t/{token}/card").json()
    assert card["state"] == "open" and 590 <= card["left"] <= 600
    staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "", "autoclose": "1"})    # no limit, so no closing
    row = site["c"].store.rat(rid)
    assert (row["trat_minutes"], row["trat_autoclose"]) == (None, False)


def _finish(site, phone, team, but_last=False):
    """Scratch the right letter on every question of a team's card (all but the last)."""
    token, n = site["links"][team]["token"], len(site["cards"][team].questions)
    out = None
    for position in range(1, n if but_last else n + 1):
        out = scratch(phone, token, position, letters(site, team, position)[0], 0)
    return out


def test_teams_done_and_closing_when_every_team_is_done(site):
    phone, staff, rid, c = site["phone1"], site["staff"], site["rat"].id, site["c"]
    staff.post(f"/rats/{rid}/trat/open")
    out = _finish(site, phone, "1")
    assert out["card"]["done"] is True and out["card"]["state"] == "open"
    assert phone.get(f"/t/{site['links']['2']['token']}/card").json()["done"] is False
    live = staff.get(f"/rats/{rid}/trat").text
    assert "· 1 done" in live and live.count('class="card tcard done"') == 1 and "card ok alldone" not in live

    _finish(site, phone, "2")                       # every team done, the setting off: the TA is told
    _finish(site, phone, "3")
    live = staff.get(f"/rats/{rid}/trat").text
    assert "· 3 done" in live and "card ok alldone" in live and live.count(">Done ") == 3
    assert c.store.rat(rid)["trat_state"] == "open"

    staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "", "whendone": "1"})   # on: the view closes it
    assert c.store.rat(rid)["trat_close_when_done"] is True
    live = staff.get(f"/rats/{rid}/trat").text
    assert c.store.rat(rid)["trat_state"] == "closed" and "card ok alldone" not in live
    assert "closes by itself when every team is done" in live and 'name="whendone" value="1" checked' in live
    log = c.store.audit("rat", rid)
    assert (log[0]["field"], log[0]["new"], log[0]["user_id"]) == ("trat_state", "closed", None)
    card = phone.get(f"/t/{site['links']['1']['token']}/card").json()
    assert (card["state"], card["done"]) == ("closed", True)   # the phone still says "Nice job"

    last = len(site["cards"]["3"].questions)        # a mis-tap voided: team 3 isn't done, so it stays open
    card3 = next(r["id"] for r in c.store.team_sheets(rid) if r["team"] == "3")
    sid = next(s["id"] for s in c.store.scratches(team_sheet_id=card3) if s["position"] == last)
    staff.post(f"/rats/{rid}/trat/void", data={"scratch": sid, "reason": "a mis-tap"})
    staff.post(f"/rats/{rid}/trat/open")
    staff.get(f"/rats/{rid}/trat")
    assert c.store.rat(rid)["trat_state"] == "open"
    out = scratch(phone, site["links"]["3"]["token"], last, letters(site, "3", last)[0], 1)
    assert out["result"] == "right" and out["card"]["state"] == "closed"   # the last scratch closes it
    assert out["card"]["done"] is True


def test_closing_when_done_waits_for_every_team(site):
    phone, staff, rid, c = site["phone1"], site["staff"], site["rat"].id, site["c"]
    staff.post(f"/rats/{rid}/trat/timer", data={"minutes": "", "whendone": "1"})
    staff.post(f"/rats/{rid}/trat/open")
    _finish(site, phone, "1")
    _finish(site, phone, "2")
    out = _finish(site, phone, "3", but_last=True)  # team 3 has one question left
    assert out["card"]["state"] == "open" and out["card"]["done"] is False
    assert c.store.rat(rid)["trat_state"] == "open"
    assert "· 2 done" in staff.get(f"/rats/{rid}/trat").text
    staff.post(f"/rats/{rid}/trat/timer", data={"minutes": ""})                    # off again
    assert c.store.rat(rid)["trat_close_when_done"] is False


def test_a_message_to_the_teams_phones(site):
    phone, staff, rid, c = site["phone1"], site["staff"], site["rat"].id, site["c"]
    token = site["links"]["1"]["token"]
    card = phone.get(f"/t/{token}/card").json()
    assert "message" not in card
    live = staff.get(f"/rats/{rid}/trat").text
    assert "Message to the teams' phones" in live and "On the phones since" not in live

    r = staff.post(f"/rats/{rid}/trat/message", data={"text": "  Starting\n in 2   minutes "})
    assert r.status_code == 200
    row = c.store.rat(rid)
    assert row["trat_message"] == "Starting in 2 minutes" and row["trat_message_at"]
    again = phone.get(f"/t/{token}/card", params={"v": card["v"]}).json()     # a new version: the whole card
    assert "same" not in again and again["state"] == "waiting"                 # before it opens too
    assert again["message"] == {"text": "Starting in 2 minutes", "at": row["trat_message_at"]}
    assert phone.get(f"/t/{token}/card", params={"v": again["v"]}).json()["same"] is True
    page = phone.get(f"/t/{token}").text
    assert '"text": "Starting in 2 minutes"' in page and 'id="message"' in page
    live = staff.get(f"/rats/{rid}/trat").text
    assert "On the phones since" in live and "<b>Starting in 2 minutes</b>" in live

    staff.post(f"/rats/{rid}/trat/open")
    staff.post(f"/rats/{rid}/trat/message", data={"text": "5 minutes left"})
    right, _ = letters(site, "1", 1)
    out = scratch(phone, token, 1, right, 0)                                    # every team, every answer
    assert out["card"]["message"]["text"] == "5 minutes left"
    assert phone.get(f"/t/{site['links']['3']['token']}/card").json()["message"]["text"] == "5 minutes left"
    staff.post(f"/rats/{rid}/trat/message", data={"text": "<b>Hand in</b> & go"})
    assert "<b>Hand in</b>" not in staff.get(f"/rats/{rid}/trat").text               # escaped
    staff.post(f"/rats/{rid}/trat/close")
    card = phone.get(f"/t/{token}/card").json()
    assert card["message"]["text"] == "<b>Hand in</b> & go"                    # closed: still there

    v = phone.get(f"/t/{token}/card").json()["v"]
    staff.post(f"/rats/{rid}/trat/message", data={"text": ""})                 # cleared
    card = phone.get(f"/t/{token}/card", params={"v": v}).json()
    assert "same" not in card and "message" not in card
    row = c.store.rat(rid)
    assert (row["trat_message"], row["trat_message_at"]) == (None, None)
    log = [a for a in c.store.audit("rat", rid) if a["field"] == "trat_message"]
    assert [a["new"] for a in log] == [None, "<b>Hand in</b> & go", "5 minutes left", "Starting in 2 minutes"]
    assert all(a["user_id"] for a in log)                                      # who sent it


def test_a_message_too_long_or_from_outside(site):
    staff, rid, c = site["staff"], site["rat"].id, site["c"]
    r = staff.post(f"/rats/{rid}/trat/message", data={"text": "x" * 141})
    assert r.status_code == 422 and c.store.rat(rid)["trat_message"] is None
    assert staff.post(f"/rats/{rid}/trat/message", data={"text": "x" * 140}).status_code == 200
    r = site["phone1"].post(f"/rats/{rid}/trat/message", data={"text": "hi"})     # no account: refused
    assert r.status_code >= 400 and c.store.rat(rid)["trat_message"] == "x" * 140


def test_wrong_codes_from_the_classroom_dont_stop_the_teams(site, monkeypatch):
    """Every phone in the room has the campus network's one address."""
    from yarats.web import scratch as phones
    from yarats.web.auth import Throttle
    monkeypatch.setattr(phones, "LOOKUPS", Throttle(3, 600))
    site["staff"].post(f"/rats/{site['rat'].id}/trat/open")
    phone, link = site["phone1"], site["links"]["1"]
    codes = [phone.get(f"/t/wrong{n}/card").status_code for n in range(5)]
    assert codes == [404] * 3 + [429] * 2
    assert phone.get(f"/t/{link['token']}/card").status_code == 200
    assert phone.get(f"/t/{link['code']}/card").status_code == 200
    right, _ = letters(site, "1", 1)
    assert scratch(phone, link["token"], 1, right, 0)["result"] == "right"


def test_nothing_by_hand_changes_a_closed_rats_scores(site):
    c, staff, rid = site["c"], site["staff"], site["rat"].id
    staff.post(f"/rats/{rid}/trat/open")
    _, wrong = letters(site, "1", 1)
    scratch(site["phone1"], site["links"]["1"]["token"], 1, wrong[0], 0)
    first, other, *_ = [s.sheet_id for s in c.store.answer_key(rid).sheets]
    staff.post(f"/sheet/{first}/no-sheet", data={"kind": "score", "points": "3"})
    staff.post(f"/rats/{rid}/trat/score", data={"student_id": "s2", "points": "1", "reason": "x"})
    page = staff.get(f"/rats/{rid}/trat").text
    assert "Set by hand" in page and "Void a scratch" in page
    c.store.set_trat_state(rid, "closed", None)
    c.store.update_rat(rid, state="closed")

    before = course_scores(c, site["course"])
    void = {"scratch": c.store.scratches(rat_id=rid)[0]["id"], "reason": "x"}
    for r in (staff.post(f"/api/sheet/{other}/answer", json={"position": 1, "value": "A"}),
              staff.post(f"/api/sheet/{other}/accept"),
              staff.post(f"/sheet/{other}/no-sheet", data={"kind": "score", "points": "10"}),
              staff.post(f"/sheet/{first}/no-sheet/undo"),
              staff.post(f"/rats/{rid}/trat/void", data=void),
              staff.post(f"/rats/{rid}/trat/score", data={"student_id": "s3", "points": "9", "reason": "x"}),
              staff.post(f"/rats/{rid}/trat/score", data={"student_id": "s2", "points": ""})):
        assert r.status_code == 409 and "its scores are final" in r.text, r.request.url
    assert course_scores(c, site["course"]) == before
    page = staff.get(f"/rats/{rid}/trat").text                              # and nothing offers it
    assert "Set by hand" not in page and "Void a scratch" not in page
    assert "/no-sheet/undo" not in staff.get(f"/rats/{rid}").text
    assert "can't be\n  changed" in staff.get(f"/review/{first}").text
