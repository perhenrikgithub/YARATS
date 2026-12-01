"""A site ready for trying the tRAT: a course with a class of six in three teams, a
course admin and a TA, and one RAT, a draft with a tRAT (build its sheets in the site,
at the address the phones use: the team sheets' QR codes link there).

    python -m tests.trat_setup out/trattest

Then serve it on the network and open it at the address printed (examples/trattest/
README.md has the steps). Delete the folder to start over.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from yarats.ratfile import Student, load_rat
from yarats.web.app import create_app
from yarats.web.auth import hash_password

ROOT = Path(__file__).resolve().parent.parent
RAT = ROOT / "examples" / "test_example.json"
COURSE, CODE, SEMESTER = "trat1000-2026h", "TRAT1000", "2026H"
PASSWORD = "trat-test-2026"
PEOPLE = [("admin@example.com", "Ada Admin", "admin"), ("ta@example.com", "Tor TA", "ta")]
CLASS = [("s1", "Ane Holm", "1"), ("s2", "Sindre Vik", "1"), ("s3", "Thea Moen", "2"),
         ("s4", "Jonas Berg", "2"), ("s5", "Ida Lie", "3"), ("s6", "Omar Ali", "3")]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("data", help="a new data folder, e.g. out/trattest")
    a = p.parse_args(argv)
    data = Path(a.data)
    if (data / "yarats.db").exists():
        raise SystemExit(f"{data} has a site already: delete the folder to start over")
    app = create_app(data)
    c = app.state.yarats
    users = {}
    for email, name, role in PEOPLE:
        users[role] = c.store.add_user(email, name, hash_password(PASSWORD))
    c.store.add_course(COURSE, CODE, SEMESTER, "tRAT test", icon="network-wired", user=users["admin"])
    for role, uid in users.items():
        c.store.set_role(COURSE, uid, role, by=users["admin"])
    students = [Student(sid, name, name.split()[0].lower(), team) for sid, name, team in CLASS]
    c.store.save_students(COURSE, students, user=users["admin"])
    data_json = json.loads(RAT.read_text())
    data_json["rat"]["id"] = f"{COURSE}-rat03"
    data_json["rat"]["date"] = None
    rat = load_rat(RAT)
    rat.id = data_json["rat"]["id"]
    c.rats.import_rat(rat, data_json, COURSE)
    print(f"\nReady in {data}: {CODE} {SEMESTER}, {rat.title} (a draft), {len(CLASS)} students in 3 teams.")
    for email, _name, role in PEOPLE:
        print(f"  {role:5}  {email}  password {PASSWORD}")
    print(f"\nServe it:  yarats-web --data {data} --host 0.0.0.0 --port 8001")
    return 0


if __name__ == "__main__":
    sys.exit(main())
