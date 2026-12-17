import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


def _q(qid, stem, options, correct):
    return {"id": qid, "stem": stem,
            "options": [{"id": "abcde"[i], "text": t} for i, t in enumerate(options)],
            "correct": correct, "tags": [], "image": None}


@pytest.fixture
def filled_rat(tmp_path) -> Path:
    """A small filled-in RAT for tests: 14 questions, 3-5 options, math and odd characters."""
    return write_filled_rat(tmp_path)


def write_filled_rat(folder: Path) -> Path:
    qs = [
        _q("m1", "Shannon: $C = B\\log_2(1+\\mathrm{SNR})$. With $B = 1$ MHz and SNR $= 15$, $C$ is",
           ["$4$ Mbit/s", "$15$ Mbit/s", "$1$ Mbit/s", "$16$ Mbit/s"], "a"),
        _q("m2", "If $R = \\frac{1}{2}$ and $k = 4$, then $n = k/R$ is", ["$2$", "$8$", "$6$", "$4$"], "b"),
        _q("m3", "$10\\log_{10}(2) \\approx$", ["$3$ dB", "$2$ dB", "$6$ dB"], "a"),
        _q("m4", "Costs 100 % & more_than #1?", ["yes", "no", "maybe", "never", "always"], "b"),
    ] + [_q(f"q{i}", f"Plain question {i}", ["one", "two", "three", "four"], "c") for i in range(5, 15)]
    data = {"format": "yarats/rat-v1", "course": {"code": "TEST"},
            "rat": {"id": "test-rat", "title": "Test RAT · Math $x^2$", "date": "1 Jan 2027",
                    "irat": {"questions": [q["id"] for q in qs]}, "trat": {"questions": None},
                    "weighting": {"irat": 0.7, "trat": 0.3}},
            "questions": qs}
    p = folder / "rat.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


@pytest.fixture
def roster() -> Path:
    return EXAMPLES / "test_roster.json"


@pytest.fixture(scope="session")
def built_class(tmp_path_factory) -> dict:
    """The filled RAT and the example roster, built once for the whole run (pdflatex
    takes a couple of seconds): {"rat", "pdf", "key"} paths. Read them, don't change them."""
    from yarats.build_sheets import build
    folder = tmp_path_factory.mktemp("class")
    rat = write_filled_rat(folder)
    return {"rat": rat, **build(rat, EXAMPLES / "test_roster.json", folder / "out")}


PASSWORD = "correct horse battery"


def sign_in(client, email: str, *, course: str | None = None, role: str = "ta", site_admin: bool = False,
            password: str = PASSWORD) -> int:
    """Create (or reuse) an account, put it on a course, and sign the test client in
    through the sign-in form. Later requests carry the CSRF token as a header."""
    import re

    from yarats.web.auth import hash_password
    store = client.app.state.yarats.store
    user = store.user_by_email(email)
    uid = user["id"] if user else store.add_user(email, email.split("@")[0].title(), hash_password(password),
                                                 site_admin=site_admin)
    if course:
        store.set_role(course, uid, role)
    client.headers.pop("X-CSRF-Token", None)
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text).group(1)
    r = client.post("/login", data={"email": email, "password": password, "csrf": token, "next": "/"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get("/help/scanning").text
    client.headers["X-CSRF-Token"] = re.search(r'<meta name="csrf" content="([^"]+)"', page).group(1)
    return uid


def site_with_course(tmp_path: Path, course: str = "ttm4100-2027v"):
    """A new site with one empty course and its admin signed in: (app, admin client)."""
    from fastapi.testclient import TestClient

    from yarats.web.app import create_app
    app = create_app(tmp_path / "data")
    app.state.yarats.store.add_course(course, "TTM4100", "2027V", "Kommunikasjon")
    admin = TestClient(app)
    sign_in(admin, "boss@example.com", course=course, role="admin")
    return app, admin


def site_with_sheets(tmp_path: Path, rat_path: Path, students) -> dict:
    """A new site with the RAT in `rat_path` in its course, an answer key planned (not
    built: no LaTeX) for `students`, and an admin signed in:
    {"app", "c", "rat", "course", "planned", "staff", "uid"}."""
    from fastapi.testclient import TestClient

    from yarats.build_sheets import plan_sheet
    from yarats.key import AnswerKey
    from yarats.layout import load_layout
    from yarats.ratfile import load_rat
    from yarats.web.app import create_app
    app = create_app(tmp_path / "data")
    c = app.state.yarats
    rat = load_rat(rat_path)
    course = c.rats.course_of_file(rat)
    c.rats.import_rat(rat, json.loads(rat_path.read_text()), course)
    c.store.save_students(course, students)
    planned = [plan_sheet(rat, s) for s in students]
    c.rats.import_key(AnswerKey(rat.id, load_layout().version, planned))
    staff = TestClient(app)
    uid = sign_in(staff, "boss@example.com", course=course, role="admin")
    return {"app": app, "c": c, "rat": rat, "course": course, "planned": planned, "staff": staff, "uid": uid}
