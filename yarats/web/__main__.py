"""The website.

    python -m yarats.web [serve] [--data data] [--rat RAT.json --key KEY.json]
    python -m yarats.web adduser EMAIL --name "Full Name" [--site-admin] [--course ID --role admin|ta]

serve: with --rat and --key, that RAT and the answer key of its printed sheets are
added (once) to the course the RAT file names. adduser: creates an account, or
changes an existing one, and asks for its password here. The first account must
be made this way, as a site admin, who then creates courses in the site.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from .auth import MIN_PASSWORD, ROLES, hash_password, password_problem, tidy_name
from .db import OldDatabase


def serve(a) -> None:
    import uvicorn

    from .app import create_app
    if bool(a.rat) != bool(a.key):
        raise SystemExit("--rat and --key go together")
    try:
        app = create_app(Path(a.data), rat_path=a.rat, key_path=a.key)
    except OldDatabase as e:
        raise SystemExit(str(e)) from None
    store = app.state.yarats.store
    print(f"\n  YARATS · {len(store.courses())} course(s), {len(store.rats())} RAT(s)")
    if not store.users():
        print("  No accounts yet. Make the first:  python -m yarats.web adduser you@example.com "
              "--name 'Your Name' --site-admin")
    host = "localhost" if a.host in ("127.0.0.1", "0.0.0.0") else a.host
    print(f"\n  Open  http://{host}:{a.port}/")
    if a.host == "0.0.0.0":
        print(f"  On the network (phones, other computers): http://{lan_address()}:{a.port}/\n"
              "  Open the site at that address when you build team sheets: their QR codes link there.")
    print()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


def lan_address() -> str:
    """This computer's address on the local network (no packet is sent)."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def adduser(a) -> None:
    from .store import Store
    store = Store(Path(a.data) / "yarats.db")
    if a.course and store.course(a.course) is None:
        known = ", ".join(c["id"] for c in store.courses()) or "none"
        raise SystemExit(f"no course {a.course!r} (courses: {known})")
    a.name = tidy_name(a.name) if a.name else a.name
    password = a.password
    while password is None:
        first = getpass.getpass(f"Password for {a.email} (at least {MIN_PASSWORD} characters): ")
        problem = password_problem(first, getpass.getpass("Once more: "))
        if problem:
            print(problem, file=sys.stderr)
        else:
            password = first
    user = store.user_by_email(a.email)
    if user is None:
        uid = store.add_user(a.email, a.name or a.email, hash_password(password), site_admin=a.site_admin)
    else:
        uid = user["id"]
        changes = {"password_hash": hash_password(password)}
        if a.site_admin:
            changes["site_admin"] = True
        if a.name:
            changes["name"] = a.name
        store.update_user(uid, **changes)
    if a.course:
        store.set_role(a.course, uid, a.role)
    print(f"{a.email}: {'site admin' if a.site_admin else 'account'} ready"
          + (f", {a.role} on {a.course}" if a.course else ""))


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if not {"serve", "adduser", "-h", "--help"} & set(argv):      # no command given: serve
        argv = ["serve", *argv]
    p = argparse.ArgumentParser(prog="yarats-web", description="YARATS website")
    p.add_argument("--data", default="data",
                   help="folder for the database, uploads and images (default: data)")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="run the website (the default)")
    s.add_argument("--data", default=argparse.SUPPRESS)
    s.add_argument("--rat", help="add this RAT file (yarats/rat-v1 JSON) ...")
    s.add_argument("--key", help="... with the answer key built together with its printed sheets")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    u = sub.add_parser("adduser", help="create or update an account (asks for the password)")
    u.add_argument("--data", default=argparse.SUPPRESS)
    u.add_argument("email")
    u.add_argument("--name")
    u.add_argument("--site-admin", action="store_true", help="admin on every course, and may create courses")
    u.add_argument("--course", help="put the account on this course (its id, e.g. ttm4100-2027v) ...")
    u.add_argument("--role", choices=ROLES, default="ta", help="... with this role (default: ta)")
    u.add_argument("--password", help=argparse.SUPPRESS)          # for scripts and tests
    a = p.parse_args(argv)
    {"serve": serve, "adduser": adduser}[a.command](a)


if __name__ == "__main__":
    main()
