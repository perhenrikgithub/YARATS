"""Accounts across courses: one TA on two courses; archiving a course takes its TAs off
it and deletes an account left without a course; a site admin's Accounts page; the
role next to the name at the top."""
import re

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from yarats.web.app import create_app
from yarats.web.auth import hash_password

from .conftest import PASSWORD, sign_in


@pytest.fixture
def site(tmp_path):
    app = create_app(tmp_path / "data")
    store = app.state.yarats.store
    for cid, code in (("a-2026h", "A"), ("b-2026h", "B")):
        store.add_course(cid, code, "2026H")
    users = {name: store.add_user(f"{name}@example.org", name.title(), hash_password(PASSWORD))
             for name in ("boss", "tor", "tina")}
    store.set_role("a-2026h", users["boss"], "admin")
    store.set_role("a-2026h", users["tor"], "ta")
    store.set_role("b-2026h", users["tor"], "ta")              # Tor is TA on two courses
    store.set_role("a-2026h", users["tina"], "ta")             # Tina only on A
    return {"app": app, "store": store, "users": users}


def login(app, email):
    c = TestClient(app)
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/login").text).group(1)
    return c.post("/login", data={"email": email, "password": PASSWORD, "csrf": token, "next": "/"},
                  follow_redirects=False)


def test_a_ta_on_two_courses_sees_both(site):
    c = TestClient(site["app"])
    sign_in(c, "tor@example.org")
    home = c.get("/").text
    assert "/courses/a-2026h" in home and "/courses/b-2026h" in home


def test_archiving_takes_the_tas_off_and_deletes_an_account_without_a_course(site):
    store, u = site["store"], site["users"]
    store.archive_course("a-2026h")
    assert store.roles(u["tor"]) == {"b-2026h": "ta"}            # still on B
    assert store.roles(u["boss"]) == {"a-2026h": "admin"}        # admins keep the archived course
    assert store.user(u["tor"])["active"] and store.user(u["boss"])["active"]
    tina = store.user(u["tina"])                                  # on no course: deleted
    assert tina["name"] == "Deleted account" and tina["password_hash"] is None and not tina["active"]
    assert store.user_by_email("tina@example.org") is None
    log = [(r["key"], r["field"], r["old"], r["new"]) for r in store.audit("staff")]
    assert (f"a-2026h/{u['tina']}", "role", "ta", None) in log

    assert login(site["app"], "tor@example.org").status_code == 303
    r = login(site["app"], "tina@example.org")
    assert r.status_code == 401 and "Wrong e-mail or password" in r.text


def test_adding_the_person_again_makes_a_new_account(site):
    store, u = site["store"], site["users"]
    store.archive_course("a-2026h")
    boss = TestClient(site["app"])
    sign_in(boss, "boss@example.org")
    store.add_course("c-2027v", "C", "2027V")
    store.set_role("c-2027v", u["boss"], "admin")
    r = boss.post("/courses/c-2027v/staff", data={"email": "tina@example.org", "name": "Tina", "role": "ta"})
    assert "has an account now" in r.text and "/invite/" in r.text
    new = store.user_by_email("tina@example.org")
    assert new["id"] != u["tina"] and store.roles(new["id"]) == {"c-2027v": "ta"}


def test_removing_someone_from_their_last_course_deletes_the_account(site):
    store, u = site["store"], site["users"]
    boss = TestClient(site["app"])
    sign_in(boss, "boss@example.org")
    page = boss.get("/courses/a-2026h/staff").text
    assert "so their account is deleted." in page and "keep their account" in page    # Tina; Tor
    r = boss.post(f"/courses/a-2026h/staff/{u['tor']}", data={"role": "remove"}, follow_redirects=False)
    assert r.status_code == 303 and store.user(u["tor"])["active"]                     # still on B
    r = boss.post(f"/courses/a-2026h/staff/{u['tina']}", data={"role": "remove"})
    assert "account is deleted" in r.text and store.user(u["tina"])["name"] == "Deleted account"


def test_deleting_a_course_deletes_accounts_left_without_one(site):
    store, u = site["store"], site["users"]
    store.delete_course("a-2026h")
    assert store.user_by_email("boss@example.org") is None and store.user_by_email("tina@example.org") is None
    assert store.user(u["tor"])["active"]


def test_the_accounts_page_lists_roles_archived_last(site):
    store = site["store"]
    admin = TestClient(site["app"])
    sign_in(admin, "site@example.org", site_admin=True)
    assert "Accounts" in admin.get("/").text
    page = admin.get("/admin/accounts").text
    assert "TA · A 2026H" in page and "TA · B 2026H" in page
    assert "Close" not in page and "Delete" not in page                       # a list, nothing to do there
    store.add_course("c-2027v", "C", "2027V")
    store.set_role("c-2027v", store.user_by_email("boss@example.org")["id"], "ta")
    store.archive_course("a-2026h")
    page = admin.get("/admin/accounts").text
    assert "Tina" not in page                                                   # deleted
    assert page.index("TA · C 2027V") < page.index("Admin · A 2026H (archived)")
    tor = TestClient(site["app"])
    sign_in(tor, "tor@example.org")
    assert tor.get("/admin/accounts", follow_redirects=False).status_code in (303, 401, 403, 404)


def test_the_role_shows_next_to_the_name(site):
    store, u = site["store"], site["users"]
    c = TestClient(site["app"])
    sign_in(c, "tor@example.org")
    assert "Tor (TA)" in c.get("/").text
    store.set_role("b-2026h", u["tor"], "admin")
    assert "Tor (TA/admin)" in c.get("/").text
    admin = TestClient(site["app"])
    sign_in(admin, "site@example.org", site_admin=True)
    assert "(site admin)" in admin.get("/").text
