"""Hardening from the security review: sessions that end (signing out, a new password,
12 hours after signing in), sign-in counted before the argon2 check and limited in how
many checks run at once, GETs from other sites that note nothing, CSV cells a
spreadsheet won't run, messages that only the site can put on a page, roster previews
that don't outlive an hour, and huge PDF pages rendered smaller."""
import io
import json
import os
import re
import shutil
import time

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("argon2")
if not shutil.which("pdflatex"):
    pytest.skip("pdflatex not installed", allow_module_level=True)

from fastapi.testclient import TestClient

from yarats.web import auth
from yarats.web.app import create_app
from yarats.web.courses import pending_roster, sweep_rosters
from yarats.web.views import csv_cell, csv_download

from .conftest import PASSWORD, sign_in


@pytest.fixture
def site(built_class, tmp_path):
    res, filled_rat = built_class, built_class["rat"]
    app = create_app(tmp_path / "data", rat_path=filled_rat, key_path=res["key"])
    for throttle in (auth.BY_PAIR, auth.BY_EMAIL, auth.BY_ADDRESS):
        throttle._failures.clear()
    sids = [s["sheet_id"] for s in json.loads(res["key"].read_text())["sheets"]]
    return {"client": lambda: TestClient(app), "app": app, "sids": sids, "data": tmp_path / "data"}


def csrf_of(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def signed_in(client) -> bool:
    return client.get("/courses/test", follow_redirects=False).status_code == 200


# ---- sessions ---------------------------------------------------------------------------
def test_signing_out_ends_a_stolen_cookie_too(site):
    me = site["client"]()
    sign_in(me, "ta@example.com", course="test")
    thief = site["client"]()
    thief.cookies.update(me.cookies)                  # a copy of the session cookie
    assert signed_in(thief)
    me.post("/logout")
    assert not signed_in(me) and not signed_in(thief)
    sign_in(me, "ta@example.com")                     # signing in again works
    assert signed_in(me) and not signed_in(thief)


def test_a_new_password_ends_every_other_session(site):
    laptop = site["client"]()
    uid = sign_in(laptop, "ta@example.com", course="test")
    admin = site["client"]()
    sign_in(admin, "boss@example.com", course="test", role="admin")
    r = admin.post(f"/courses/test/staff/{uid}/link")
    path = re.search(r'value="http[^"]+?(/invite/[^"]+)"', r.text).group(1)
    phone = site["client"]()
    page = phone.get(path).text
    phone.post(path, data={"password": "a brand new password", "again": "a brand new password",
                           "csrf": csrf_of(page)})
    assert signed_in(phone) and not signed_in(laptop)


def test_a_session_lasts_12_hours_from_signing_in_however_busy(site, monkeypatch):
    c = site["client"]()
    sign_in(c, "ta@example.com", course="test")
    start = time.time()
    monkeypatch.setattr(time, "time", lambda: start + 11 * 3600)
    assert signed_in(c)                               # the cookie is sent back, renewed
    monkeypatch.setattr(time, "time", lambda: start + 13 * 3600)
    assert not signed_in(c)


def test_a_cookie_from_before_generations_is_signed_out(site):
    c = site["client"]()
    sign_in(c, "ta@example.com", course="test")
    store = site["app"].state.yarats.store
    store.end_sessions(store.user_by_email("ta@example.com")["id"])
    assert not signed_in(c)


# ---- signing in ----------------------------------------------------------------------------
def _attempt(client, email, password):
    token = csrf_of(client.get("/login").text)
    return client.post("/login", data={"email": email, "password": password, "csrf": token},
                       follow_redirects=False)


def test_an_attempt_is_counted_before_its_check(site, monkeypatch):
    c = site["client"]()
    sign_in(c, "ta@example.com", course="test")
    c = site["client"]()
    seen = []
    check = auth._sign_in_check

    def watching(user, password):
        seen.append((len(auth.BY_EMAIL._failures[user["email"]]),
                     len(auth.BY_ADDRESS._failures["testclient"])))
        return check(user, password)

    monkeypatch.setattr(auth, "_sign_in_check", watching)
    assert _attempt(c, "ta@example.com", "nope").status_code == 401
    assert _attempt(c, "ta@example.com", PASSWORD).status_code == 303
    assert seen == [(1, 1), (2, 2)]                   # counted while it was checked
    assert len(auth.BY_EMAIL._failures["ta@example.com"]) == 1     # the success taken back


def test_successful_sign_ins_dont_use_up_the_limit(site, monkeypatch):
    monkeypatch.setattr(auth, "BY_ADDRESS", auth.Throttle(3, 900))
    c = site["client"]()
    for _ in range(5):
        sign_in(c, "ta@example.com", course="test")


def test_too_many_waiting_for_a_check_get_429(site, monkeypatch):
    sign_in(site["client"](), "ta@example.com", course="test")
    monkeypatch.setattr(auth, "_waiting", auth.WAITING)
    r = _attempt(site["client"](), "ta@example.com", PASSWORD)
    assert r.status_code == 429


def test_the_throttle_forgets_old_keys():
    t = auth.Throttle(2, 0.05)
    for n in range(100):
        t.fail(f"made-up-{n}@example.com")
    time.sleep(0.06)
    assert not t.blocked("someone@example.com")
    assert not t._failures                            # nothing kept for the made-up keys
    t.fail("a")
    t.fail("a")
    assert t.blocked("a")
    t.undo("a")
    assert not t.blocked("a")


def test_others_wrong_passwords_dont_lock_an_account(site, monkeypatch):
    """Someone at another address types the TA's e-mail: only they are held up."""
    sign_in(site["client"](), "ta@example.com", course="test")
    stranger = TestClient(site["app"], client=("203.0.113.9", 1))
    assert [_attempt(stranger, "ta@example.com", "nope").status_code for _ in range(6)] == [401] * 5 + [429]
    assert _attempt(site["client"](), "ta@example.com", PASSWORD).status_code == 303


def test_guessing_from_many_addresses_leaves_a_known_browser_in(site, monkeypatch):
    monkeypatch.setattr(auth, "BY_EMAIL", auth.Throttle(6, 900))
    mine = site["client"]()
    sign_in(mine, "ta@example.com", course="test")
    for n in range(6):
        _attempt(TestClient(site["app"], client=(f"203.0.113.{n}", 1)), "ta@example.com", "nope")
    assert _attempt(site["client"](), "ta@example.com", PASSWORD).status_code == 429      # a new browser
    assert _attempt(mine, "ta@example.com", PASSWORD).status_code == 303
    mine.headers.pop("X-CSRF-Token")                                    # a new session: the form's token
    assert _attempt(mine, "someone@example.com", "nope").status_code == 401         # known to one account
    codes = [_attempt(mine, "ta@example.com", "nope").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]                                                     # and limited too


def test_a_busy_address_still_lets_the_right_password_in(site, monkeypatch):
    """A student on the campus network makes 30 wrong sign-ins: the staff there still get in."""
    monkeypatch.setattr(auth, "BY_ADDRESS", auth.Throttle(3, 900))
    sign_in(site["client"](), "ta@example.com", course="test")
    student = site["client"]()
    checks, check = [], auth._sign_in_check
    monkeypatch.setattr(auth, "_sign_in_check", lambda *a: checks.append(1) or check(*a))
    codes = [_attempt(student, f"made-up-{n}@example.com", "nope").status_code for n in range(6)]
    assert codes == [401] * 3 + [429] * 3 and len(checks) == 3           # no argon2 for the made-up ones
    assert _attempt(site["client"](), "ta@example.com", "nope").status_code == 429
    assert _attempt(site["client"](), "ta@example.com", PASSWORD).status_code == 303


def test_a_forged_known_browser_cookie_is_ignored(site, monkeypatch):
    monkeypatch.setattr(auth, "BY_EMAIL", auth.Throttle(1, 900))
    uid = sign_in(site["client"](), "ta@example.com", course="test")
    auth.BY_EMAIL.fail("ta@example.com")
    key = site["app"].state.secret_key
    for secret, status in (("not the key", 429), (key, 303)):
        c = site["client"]()
        signed = auth.URLSafeTimedSerializer(secret, salt="yarats-known-browser").dumps([uid, "browser"])
        c.cookies.set(auth.KNOWN, signed, path="/login")
        assert _attempt(c, "ta@example.com", PASSWORD).status_code == status


def test_the_throttles_memory_is_bounded(site, monkeypatch):
    t = auth.Throttle(5, 900)
    monkeypatch.setattr(t, "MAX_KEYS", 10)
    for n in range(50):
        t.fail(str(n))
    assert list(t._failures) == [str(n) for n in range(40, 50)]
    _attempt(site["client"](), "x" * 50_000, "nope")
    assert max(map(len, auth.BY_EMAIL._failures)) <= auth.MAX_EMAIL


# ---- GETs from other sites, messages, numbers ------------------------------------------------
def test_a_get_from_another_site_notes_nothing(site):
    c = site["client"]()
    sign_in(c, "ta@example.com", course="test")
    store = site["app"].state.yarats.store
    r = c.get("/rats/test-rat/export.csv", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 200 and store.rat("test-rat")["exported"] is None
    c.get("/rats/test-rat/export.csv", headers={"Sec-Fetch-Site": "same-origin"})
    assert store.rat("test-rat")["exported"] is not None


def test_numbers_in_other_scripts_are_refused_not_a_crash(site):
    c = site["client"]()
    sign_in(c, "boss@example.com", course="test", role="admin")
    r = c.post("/courses/test/scores/settings", data={"trat": "²", "best": ""})
    assert r.status_code == 422
    assert c.get("/uploads?ids=²,1").status_code == 200


def test_csv_cells_a_spreadsheet_would_run():
    assert csv_cell('=HYPERLINK("http://x","y")') == '\'=HYPERLINK("http://x","y")'
    risky = ("+1 555", "@SUM(A1)", "-x", "\tx")
    assert [csv_cell(v) for v in risky] == ["'" + v for v in risky]
    assert [csv_cell(v) for v in ("-3", "-2.5", "Kari", "", 7, None)] == ["-3", "-2.5", "Kari", "", 7, None]
    body = csv_download([["name"], ["=1+1"]], "x.csv").body.decode()
    assert body.splitlines() == ["name", "'=1+1"]


# ---- roster previews -------------------------------------------------------------------------
def test_roster_previews_are_deleted_after_an_hour(tmp_path):
    (tmp_path / "tmp").mkdir()
    old, new = pending_roster(tmp_path, "old-one"), pending_roster(tmp_path, "new_one")
    old.write_text("{}")
    new.write_text("{}")
    an_hour_ago = time.time() - 3601
    os.utime(old, (an_hour_ago, an_hour_ago))
    assert sweep_rosters(tmp_path) == 1
    assert not old.exists() and new.exists()
    assert pending_roster(tmp_path, "../x") is None and pending_roster(tmp_path, "ｘ") is None


# ---- huge PDF pages --------------------------------------------------------------------------
def test_a_huge_pdf_page_is_rendered_smaller(monkeypatch):
    pdfium = pytest.importorskip("pypdfium2")
    from yarats.scan import pdf as scan_pdf
    doc = pdfium.PdfDocument.new()
    doc.new_page(595, 842)                            # A4
    doc.new_page(14400, 14400)                        # the largest page a PDF can have
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    monkeypatch.setattr(scan_pdf, "MAX_PIXELS", 2_000_000)
    a4, huge = list(scan_pdf.render_pages(buf.getvalue(), dpi=100))
    h, w = a4.shape                                   # under the cap: as asked (pdfium rounds up)
    assert abs(h - 842 * 100 / 72) <= 1 and abs(w - 595 * 100 / 72) <= 1
    assert huge.size <= 2_000_000 * 1.01
