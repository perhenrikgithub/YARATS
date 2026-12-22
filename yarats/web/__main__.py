"""The website.

    python -m yarats.web [serve] [--data data] [--rat RAT.json --key KEY.json]
    python -m yarats.web adduser EMAIL --name "Full Name" [--site-admin] [--course ID --role admin|ta]
    python -m yarats.web backup --to BACKUP_FOLDER [--every MINUTES]
    python -m yarats.web restore --from BACKUP_FOLDER [--snapshot NAME] [--files]

serve: with --rat and --key, that RAT and the answer key of its printed sheets are
added (once) to the course the RAT file names. adduser: creates an account, or
changes an existing one, and asks for its password here. The first account must
be made this way, as a site admin, who then creates courses in the site. backup and
restore: see backup.py (a snapshot of the database and a mirror of the files).

Behind a reverse proxy (Caddy in compose.yaml), set FORWARDED_ALLOW_IPS to the proxy's
address (or * when only the proxy can reach the site): uvicorn then takes each
visitor's address from X-Forwarded-For, which the rate limits on sign-in and on
team codes count by, and https from X-Forwarded-Proto.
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
    Path(a.data, "tmp").mkdir(parents=True, exist_ok=True)     # TMPDIR in compose.yaml: uploads spool here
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
        # the password first: it ends the account's sessions and its unused password links
        store.new_password(uid, hash_password(password), by=None)
        changes = {**({"site_admin": True} if a.site_admin else {}), **({"name": a.name} if a.name else {})}
        if changes:
            store.update_user(uid, **changes)
    if a.course:
        store.set_role(a.course, uid, a.role)
    print(f"{a.email}: {'site admin' if a.site_admin else 'account'} ready"
          + (f", {a.role} on {a.course}" if a.course else ""))


def backup(a) -> None:
    from . import backup as b
    if a.every:
        b.loop(Path(a.data), Path(a.to), a.every)
    s = b.run(Path(a.data), Path(a.to))
    if not s["ok"]:
        raise SystemExit(f"backup failed: {s['error']}")
    print(f"{s['snapshot']} ({s['size'] // 1024} KB), {s['files']['files']} files "
          f"({s['files']['copied']} copied, {s['files']['removed']} removed), "
          f"{s['snapshots']} snapshots kept, {s['pruned']} removed, {s['seconds']} s")


def restore(a) -> None:
    from . import backup as b
    out = b.restore(Path(a.data), Path(a.source), a.snapshot, files=a.files)
    print(f"restored {out['snapshot']} (taken {out['taken']} UTC)"
          + (f"; kept what it replaced: {', '.join(out['kept'])}" if out["kept"] else ""))


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    commands = {"serve", "adduser", "backup", "restore", "-h", "--help"}
    if not commands & set(argv):                                   # no command: serve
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
    b = sub.add_parser("backup", help="back up the database and files (safe while the site runs)")
    b.add_argument("--data", default=argparse.SUPPRESS)
    b.add_argument("--to", required=True, help="the backup folder (best on another disk)")
    b.add_argument("--every", type=float, metavar="MINUTES", help="keep backing up, every MINUTES")
    r = sub.add_parser("restore", help="put a backup back (stop the site first)")
    r.add_argument("--data", default=argparse.SUPPRESS)
    r.add_argument("--from", dest="source", required=True, help="the backup folder")
    r.add_argument("--snapshot", help="which (a file name in its db/ folder; default: the newest)")
    r.add_argument("--files", action="store_true", help="the files too (scans, uploads, images, builds)")
    a = p.parse_args(argv)
    {"serve": serve, "adduser": adduser, "backup": backup, "restore": restore}[a.command](a)


if __name__ == "__main__":
    main()
