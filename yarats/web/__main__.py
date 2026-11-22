"""Start the website:

    python -m yarats.web [--data data] [--rat RAT.json --key KEY.json]

With --rat and --key, that RAT and the answer key of its printed sheets are added
to the site (once; later starts find them in the database). Then open the printed
link in a browser.
"""
from __future__ import annotations

import argparse
import secrets
from pathlib import Path

import uvicorn

from .app import create_app
from .db import OldDatabase


def access_code(data_dir: Path, given: str | None) -> str:
    """Reuse the code across restarts so browsers stay signed in."""
    if given:
        return given
    f = data_dir / "access_code.txt"
    if f.exists():
        return f.read_text().strip()
    data_dir.mkdir(parents=True, exist_ok=True)
    code = secrets.token_urlsafe(9)
    f.write_text(code + "\n")
    return code


def main() -> None:
    p = argparse.ArgumentParser(description="YARATS website")
    p.add_argument("--data", default="data",
                   help="folder for the database, uploads and images (default: data)")
    p.add_argument("--rat", help="add this RAT file (yarats/rat-v1 JSON) ...")
    p.add_argument("--key", help="... with the answer key built together with its printed sheets")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--code", help="access code (default: saved in <data>/access_code.txt)")
    a = p.parse_args()
    if bool(a.rat) != bool(a.key):
        p.error("--rat and --key go together")

    data = Path(a.data)
    code = access_code(data, a.code)
    try:
        app = create_app(data, token=code, rat_path=a.rat, key_path=a.key)
    except OldDatabase as e:
        raise SystemExit(str(e)) from None
    rats = app.state.yarats.rats.all()
    print("\n  YARATS · " + (", ".join(v.rat.title for v in rats) if rats else "no RATs yet"))
    host = "localhost" if a.host in ("127.0.0.1", "0.0.0.0") else a.host
    print(f"\n  Open  http://{host}:{a.port}/?t={code}\n")
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
