"""Write a new migration from the difference between db.py and the schema the
existing migrations build:  python -m yarats.web.migrations "what changed"

Revision ids count on from the highest there is (db.DEV_HEAD at least: ids from
development, before the migrations were collapsed, are never used again).
"""
import sys
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

from ..db import DEV_HEAD, MIGRATIONS


def main() -> None:
    message = " ".join(sys.argv[1:]) or "schema change"
    with tempfile.TemporaryDirectory() as tmp:
        engine = create_engine(f"sqlite:///{Path(tmp) / 'scratch.db'}")
        cfg = Config()
        cfg.set_main_option("script_location", str(MIGRATIONS))
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            ids = [int(p.name[:4]) for p in (MIGRATIONS / "versions").glob("[0-9][0-9][0-9][0-9]_*.py")]
            n = max(ids, default=int(DEV_HEAD))
            command.revision(cfg, message=message, autogenerate=True, rev_id=f"{n + 1:04d}")


if __name__ == "__main__":
    main()
