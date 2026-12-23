"""Accounts and access: signing in, CSRF, courses kept apart, TA and admin rights,
password links, creating courses, adding a RAT, the adduser command."""
import json
import re
import shutil

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("argon2")
if not shutil.which("pdflatex"):
    pytest.skip("pdflatex not installed", allow_module_level=True)

from fastapi.testclient import TestClient

from yarats.web import auth
from yarats.web.app import create_app

from .conftest import PASSWORD, sign_in


@pytest.fixture
def site(built_class, tmp_path):
    """A site with course "test" (from the filled RAT, sheets built) and an empty
    course "other"; a fresh client and the sheet ids."""
    res, filled_rat = built_class, built_class["rat"]
    app = create_app(tmp_path / "data", rat_path=filled_rat, key_path=res["key"])
    app.state.yarats.store.add_course("other", "OTHER", "2027V", "Another course")
    for throttle in (auth.BY_PAIR, auth.BY_EMAIL, auth.BY_ADDRESS):
        throttle._failures.clear()
    sids = [s["sheet_id"] for s in json.loads(res["key"].read_text())["sheets"]]
    return {"client": lambda: TestClient(app), "sids": sids, "app": app, "res": res, "rat": filled_rat}


def csrf_of(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def test_signed_out(site):
    c = site["client"]()
    r = c.get("/rats/test-rat", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/rats/test-rat"
    assert c.get(f"/api/sheet/{site['sids'][0]}").status_code == 401
    assert c.get("/").url.path == "/login"
    assert c.get("/static/app.css").status_code == 200


def test_every_page_has_the_icon(site):
    c = site["client"]()
    for page in ("/login", "/t"):                        # the staff's pages and the phones'
        icons = re.findall(r'<link rel="(?:icon|apple-touch-icon)" href="([^"]+)"', c.get(page).text)
        assert len(icons) == 3, page
        types = [(r.status_code, r.headers["content-type"]) for r in map(c.get, icons)]
        assert [t[0] for t in types] == [200] * 3
        assert types[1][1].startswith("image/svg+xml") and types[2][1] == "image/png"
    r = c.get("/favicon.ico")                            # asked for without a page
    assert r.status_code == 200 and r.content.startswith(b"\0\0\1\0")


def test_sign_in_and_out(site):
    c = site["client"]()
    sign_in(c, "ta@example.com", course="test")
    home = c.get("/").text                               # a card per course, the TA's one only
    assert 'href="/courses/test"' in home and 'href="/courses/other"' not in home
    assert "Needs the admin role on a course" in home and 'action="/admin/courses"' not in home
    page = c.get("/courses/test").text
    assert "Ta" in page and "Sign out" in page
    c.post("/logout", data={"csrf": csrf_of(page)})
    assert c.get("/courses/test", follow_redirects=False).status_code == 303


def test_wrong_password_and_the_brake(site):
    c = site["client"]()
    sign_in(c, "ta@example.com", course="test")
    c = site["client"]()
    for _ in range(5):
        token = csrf_of(c.get("/login").text)
        r = c.post("/login", data={"email": "ta@example.com", "password": "nope", "csrf": token})
        assert r.status_code == 401 and "Wrong e-mail or password" in r.text
    token = csrf_of(c.get("/login").text)
    r = c.post("/login", data={"email": "ta@example.com", "password": PASSWORD, "csrf": token})
    assert r.status_code == 429                     # even the right password waits now
    token = csrf_of(c.get("/login").text)
    r = c.post("/login", data={"email": "nobody@example.com", "password": "x", "csrf": token})
    assert r.status_code == 401


def test_every_post_needs_the_csrf_token(site):
    c = site["client"]()
    sign_in(c, "ta@example.com", course="test")
    sid = site["sids"][0]
    good = c.headers.pop("X-CSRF-Token")
    assert c.post(f"/sheet/{sid}/no-sheet", data={"kind": "zero"}).status_code == 403
    assert c.post(f"/sheet/{sid}/no-sheet", data={"kind": "zero", "csrf": "forged"}).status_code == 403
    assert c.post(f"/api/sheet/{sid}/answer", json={"position": 1, "value": "A"}).status_code == 403
    assert c.post("/login", data={"email": "x", "password": "y"}).status_code == 403
    r = c.post(f"/sheet/{sid}/no-sheet", data={"kind": "zero", "csrf": good}, follow_redirects=False)
    assert r.status_code == 303
    assert c.post(f"/api/sheet/{sid}/answer", json={"position": 1, "value": "A"},
                  headers={"X-CSRF-Token": good}).status_code == 200


def test_courses_are_kept_apart(site):
    c = site["client"]()
    sign_in(c, "outsider@example.com", course="other", role="admin")
    sid = site["sids"][0]
    for url in ("/courses/test", "/rats/test-rat", "/rats/test-rat/export.csv", f"/review/{sid}",
                f"/api/sheet/{sid}", "/courses/test/staff"):
        assert c.get(url, follow_redirects=False).status_code == 404, url
    assert c.post(f"/sheet/{sid}/no-sheet", data={"kind": "zero"}).status_code == 404
    assert c.post(f"/api/sheet/{sid}/answer", json={"position": 1, "value": "A"}).status_code == 404
    pdf = [("files", ("a.pdf", b"%PDF", "application/pdf"))]
    assert c.post("/courses/test/uploads", files=pdf).status_code == 404
    assert c.get("/courses/other").status_code == 200
    assert "TEST" not in c.get("/courses/other").text


def test_ta_and_admin_rights(site):
    c = site["client"]()
    ta = sign_in(c, "ta@example.com", course="test")
    staff = c.get("/courses/test/staff")                          # a TA may look, not change
    assert staff.status_code == 200 and "ta@example.com" in staff.text
    assert not any(x in staff.text for x in ("Add a TA", "New password link", 'value="remove"'))
    new_ta = {"email": "x@example.com", "name": "X", "role": "ta"}
    assert c.post("/courses/test/staff", data=new_ta).status_code == 403
    assert c.post(f"/courses/test/staff/{ta}/link").status_code == 403
    assert 'href="/courses/test/staff"' in c.get("/courses/test").text
    assert c.post("/courses/test/rats/new").status_code == 403
    assert c.post("/rats/test-rat/close").status_code == 409     # a TA may close it, once it's ready
    assert "Close this RAT" in c.get("/rats/test-rat").text
    assert "/admin/courses" not in c.get("/courses/test").text and c.get("/admin/courses").status_code == 404

    sign_in(c, "boss@example.com", course="test", role="admin")
    assert c.get("/courses/test/staff").status_code == 200
    page = c.get("/rats/test-rat").text
    assert "Close this RAT</button></span>" in page and "Delete this RAT" in page   # greyed out: none in
    c.post(f"/sheet/{site['sids'][0]}/no-sheet", data={"kind": "absent"})
    page = c.get("/rats/test-rat").text
    assert "Close this RAT" in page and "Delete this RAT" not in page


def test_adding_a_ta_and_the_password_link(site):
    admin = site["client"]()
    sign_in(admin, "boss@example.com", course="test", role="admin")
    r = admin.post("/courses/test/staff",
                   data={"email": "New.TA@example.com", "name": "Nina Ny", "role": "ta"})
    link = re.search(r'value="(http[^"]+/invite/[^"]+)"', r.text).group(1)
    path = link.split("testserver")[1]
    assert "Nina Ny" in r.text and "hasn't set a password yet" in r.text

    ta = site["client"]()
    page = ta.get(path)
    assert "Welcome, Nina Ny" in page.text
    short = ta.post(path, data={"password": "short", "again": "short", "csrf": csrf_of(page.text)})
    assert short.status_code == 422 and "at least 10" in short.text
    done = ta.post(path, data={"password": "a long new password", "again": "a long new password",
                               "csrf": csrf_of(page.text)}, follow_redirects=False)
    assert done.status_code == 303
    assert ta.get("/courses/test").status_code == 200                 # signed in, on the course
    assert ta.get(path).status_code == 404                            # the link worked once

    fresh = site["client"]()
    token = csrf_of(fresh.get("/login").text)
    assert fresh.post("/login", data={"email": "new.ta@example.com", "password": "a long new password",
                                      "csrf": token}, follow_redirects=False).status_code == 303

    # adding someone who has an account: no link, just the role
    r = admin.post("/courses/test/staff", data={"email": "new.ta@example.com", "role": "ta"})
    assert "already has an account" in r.text and "/invite/" not in r.text


def test_password_links_reach_no_further_than_the_admin(site):
    store = site["app"].state.yarats.store
    admin = site["client"]()
    sign_in(admin, "boss@example.com", course="test", role="admin")
    both = store.add_user("both@example.com", "Both Courses", auth.hash_password(PASSWORD))
    store.set_role("test", both, "ta")
    store.set_role("other", both, "admin")
    r = admin.post(f"/courses/test/staff/{both}/link")
    assert r.status_code == 403 and "courses you don&#39;t run" in r.text

    only = store.add_user("only@example.com", "Only Test", auth.hash_password(PASSWORD))
    store.set_role("test", only, "ta")
    r = admin.post(f"/courses/test/staff/{only}/link")
    assert r.status_code == 200 and "/invite/" in r.text
    assert store.user(only)["password_hash"]                 # the old password works until the link is used

    site_admin = site["client"]()
    sign_in(site_admin, "root@example.com", site_admin=True)
    assert "/invite/" in site_admin.post(f"/courses/test/staff/{both}/link").text


def test_a_course_keeps_an_admin(site):
    root = site["client"]()
    sign_in(root, "root@example.com", site_admin=True)
    admin = site["client"]()
    me = sign_in(admin, "boss@example.com", course="test", role="admin")
    r = root.post(f"/courses/test/staff/{me}", data={"role": "ta"})
    assert r.status_code == 409 and "at least one admin" in r.text
    other = sign_in(site["client"](), "second@example.com", course="test", role="admin")
    r = root.post(f"/courses/test/staff/{other}", data={"role": "remove"})
    assert r.status_code == 200 and "account is deleted" in r.text           # on no other course
    assert "second@example.com" not in admin.get("/courses/test/staff").text
    page = admin.get("/courses/test/staff").text
    assert "The roles" in page and "The course responsible" in page


def test_only_site_admins_make_admins(site):
    admin = site["client"]()
    me = sign_in(admin, "boss@example.com", course="test", role="admin")
    ta = sign_in(site["client"](), "ta@example.com", course="test")
    other = sign_in(site["client"](), "second@example.com", course="test", role="admin")
    page = admin.get("/courses/test/staff").text
    assert "Add a TA" in page and 'value="admin"' not in page            # no role choice, no admin option
    assert page.count('value="remove"') == 1                            # the TA's Remove only
    r = admin.post("/courses/test/staff", data={"email": "x@example.com", "name": "X", "role": "admin"})
    assert r.status_code == 403
    for uid, role in ((ta, "admin"), (other, "ta"), (other, "remove"), (me, "ta")):
        assert admin.post(f"/courses/test/staff/{uid}", data={"role": role}).status_code == 403
    assert admin.post(f"/courses/test/staff/{ta}", data={"role": "remove"}).status_code == 200   # a TA can be
    root = site["client"]()
    sign_in(root, "root@example.com", site_admin=True)
    assert 'value="admin"' in root.get("/courses/test/staff").text


def test_course_admins_create_and_archive_but_not_delete(site):
    store = site["app"].state.yarats.store
    admin = site["client"]()
    me = sign_in(admin, "boss@example.com", course="test", role="admin")
    home = admin.get("/").text
    assert 'action="/admin/courses"' in home and "admin_email" not in home and "You become its admin" in home
    r = admin.post("/admin/courses", data={"code": "TTM4200", "semester": "2027V",
                                          "admin_email": "someone@example.com"})
    assert "Set up the course" in r.text                                # on the new course's page
    assert store.roles(me)["ttm4200-2027v"] == "admin" and store.user_by_email("someone@example.com") is None
    assert admin.post("/courses/ttm4200-2027v/archive", follow_redirects=False).status_code == 303
    assert admin.post("/courses/test/delete").status_code in (403, 404)
    ta = site["client"]()
    sign_in(ta, "ta@example.com", course="test")
    assert ta.post("/admin/courses", data={"code": "X", "semester": "2027V"}).status_code == 403


def test_site_admin_creates_a_course(site):
    c = site["client"]()
    sign_in(c, "root@example.com", site_admin=True)
    r = c.post("/admin/courses", data={"code": "ttm4105", "semester": "2027h", "name": "Accessnett",
                                       "admin_email": "prof@example.com", "admin_name": "Pia Prof"})
    assert "TTM4105 2027H is created" in r.text and "/invite/" in r.text
    store = site["app"].state.yarats.store
    assert store.course("ttm4105-2027h")["name"] == "Accessnett"
    prof = store.user_by_email("prof@example.com")
    assert store.roles(prof["id"]) == {"ttm4105-2027h": "admin"}
    again = c.post("/admin/courses", data={"code": "TTM4105", "semester": "2027H", "name": "Kept"})
    assert again.status_code == 409 and "exists already" in again.text
    assert 'value="Kept"' in again.text and 'action="/admin/courses" hidden' not in again.text   # form open
    assert c.get("/").status_code == 200 and "TTM4105" in c.get("/").text
    assert c.get("/admin/courses", follow_redirects=False).headers["location"] == "/"


def test_a_course_icon(site):
    c = site["client"]()
    sign_in(c, "root@example.com", site_admin=True)
    store = site["app"].state.yarats.store
    c.post("/admin/courses", data={"code": "TTM4110", "semester": "2027V", "icon": "flask"})
    c.post("/admin/courses", data={"code": "TTM4120", "semester": "2027V", "icon": "../etc"})
    assert store.course("ttm4110-2027v")["icon"] == "flask"
    assert store.course("ttm4120-2027v")["icon"] == "book"          # not one offered: the default
    home = c.get("/").text
    assert 'class="fa-solid fa-flask"></i></span>' in home and 'name="icon" value="atom"' in home


def test_adduser_command(tmp_path, capsys):
    from yarats.web.__main__ import main
    main(["--data", str(tmp_path), "adduser", "root@example.com", "--name", "Root", "--site-admin",
          "--password", PASSWORD])
    assert "site admin ready" in capsys.readouterr().out
    c = TestClient(create_app(tmp_path))
    token = csrf_of(c.get("/login").text)
    assert c.post("/login", data={"email": "root@example.com", "password": PASSWORD, "csrf": token},
                  follow_redirects=False).status_code == 303
    assert c.get("/admin/courses").status_code == 200


def test_help_says_who_can_do_what(site):
    ta = site["client"]()
    sign_in(ta, "ta@example.com", course="test")
    page = ta.get("/help").text
    assert "Using YARATS" in page and "TA on TEST" in page
    assert 'class="rolechip ta mine"' in page and 'class="rolechip admin mine"' not in page
    assert "Review keys" in page and 'href="/help/scanning"' in page
    root = site["client"]()
    sign_in(root, "root@example.com", site_admin=True)
    page = root.get("/help").text
    assert "site admin (admin on every course)" in page and '<th class="mine">Site admin</th>' in page
