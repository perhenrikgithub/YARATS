"""Accounts across courses: one TA on two courses; archiving a course takes its TAs off
it and deletes an account left without a course; a site admin's Accounts page; the
role next to the name at the top; password links that work only while their maker could
still make them."""
import re

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from yarats.web.app import create_app
from yarats.web.auth import hash_password, new_invite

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


# ---- password links -------------------------------------------------------------------------
def link_in(page: str) -> str | None:
    m = re.search(r'value="http[^"]+?(/invite/[^"]+)"', page)
    return m and m.group(1)


def use(app, path: str) -> int:
    """Set a password with a link; the answer's status (303: it worked)."""
    c = TestClient(app)
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/login").text).group(1)
    new = "a brand new password"
    form = {"password": new, "again": new, "csrf": token}
    return c.post(path, data=form, follow_redirects=False).status_code


@pytest.fixture
def boss(site):
    c = TestClient(site["app"])
    sign_in(c, "boss@example.org")
    return c


def test_a_link_stops_working_when_the_person_gets_another_course(site, boss):
    store, tina = site["store"], site["users"]["tina"]
    path = link_in(boss.post(f"/courses/a-2026h/staff/{tina}/link").text)
    store.set_role("b-2026h", tina, "ta")                       # a course Boss doesn't run
    assert TestClient(site["app"]).get(path).status_code == 404
    assert use(site["app"], path) == 404
    assert login(site["app"], "tina@example.org").status_code == 303           # her password stands


def test_a_link_stops_working_when_the_person_becomes_admin(site, boss):
    store, tina = site["store"], site["users"]["tina"]
    path = link_in(boss.post(f"/courses/a-2026h/staff/{tina}/link").text)
    store.set_role("a-2026h", tina, "admin")
    assert use(site["app"], path) == 404
    store.set_role("a-2026h", tina, "ta")
    store.update_user(tina, site_admin=True)
    assert use(site["app"], path) == 404


def test_a_link_stops_working_when_its_maker_leaves(site, boss):
    store, u = site["store"], site["users"]
    store.set_role("b-2026h", u["boss"], "ta")                  # keeps the account
    path = link_in(boss.post(f"/courses/a-2026h/staff/{u['tina']}/link").text)
    store.set_role("a-2026h", u["boss"], None)
    assert use(site["app"], path) == 404
    store.set_role("a-2026h", u["boss"], "admin")
    assert use(site["app"], path) == 303                         # and works while they run the course


def test_a_site_admins_link_works_for_anyone(site):
    root = site["store"].add_user("root@example.org", "Root", hash_password(PASSWORD), site_admin=True)
    assert use(site["app"], new_invite(site["store"], site["users"]["boss"], root)) == 303


def test_only_a_site_admin_makes_a_link_for_another_admin(site, boss):
    store, u = site["store"], site["users"]
    store.set_role("a-2026h", u["tina"], "admin")
    r = boss.post(f"/courses/a-2026h/staff/{u['tina']}/link")
    assert r.status_code == 403 and "is an admin" in r.text and "/invite/" not in r.text
    page = boss.get("/courses/a-2026h/staff").text
    assert f"/staff/{u['tina']}/link" not in page and f"/staff/{u['boss']}/link" in page
    assert link_in(boss.post(f"/courses/a-2026h/staff/{u['boss']}/link").text)         # their own


def test_adduser_ends_the_links_an_account_has(site, tmp_path, boss):
    from yarats.web.__main__ import main
    path = link_in(boss.post(f"/courses/a-2026h/staff/{site['users']['tina']}/link").text)
    main(["--data", str(tmp_path / "data"), "adduser", "tina@example.org", "--password", "another password"])
    assert use(site["app"], path) == 404


def test_an_account_on_no_course_is_out_of_a_course_admins_reach(site, boss):
    store = site["store"]
    nils = store.add_user("nils@example.org", "Nils", hash_password(PASSWORD))          # by adduser
    r = boss.post("/courses/a-2026h/staff", data={"email": "nils@example.org", "role": "ta"})
    assert r.status_code == 403 and "Ask a site admin" in r.text
    for role in ("ta", "remove"):
        assert boss.post(f"/courses/a-2026h/staff/{nils}", data={"role": role}).status_code == 404
    assert store.user(nils)["name"] == "Nils" and store.roles(nils) == {}


def test_someone_added_to_a_second_course_before_their_first_sign_in(site, boss):
    """The first course's link no longer works, and the second admin is told what to do."""
    store, app = site["store"], site["app"]
    first = link_in(boss.post("/courses/a-2026h/staff", data={"email": "ny@example.org", "name": "Ny",
                                                              "role": "ta"}).text)
    other = TestClient(app)
    sign_in(other, "berit@example.org", course="b-2026h", role="admin")
    r = other.post("/courses/b-2026h/staff", data={"email": "ny@example.org", "role": "ta"})
    assert "Ask a site admin for a link" in r.text and "/invite/" not in r.text
    assert use(app, first) == 404
    root = TestClient(app)
    sign_in(root, "root@example.org", site_admin=True)
    ny = store.user_by_email("ny@example.org")["id"]
    assert use(app, link_in(root.post(f"/courses/b-2026h/staff/{ny}/link").text)) == 303
