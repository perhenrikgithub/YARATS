"""Alembic environment. The site runs migrations itself (db.upgrade) and hands
over its connection. For a new migration after changing db.py:

    python -m yarats.web.migrations "what changed"
"""
from alembic import context

from yarats.web.db import Base

config = context.config
conn = config.attributes.get("connection")
# render_as_batch: SQLite can't ALTER most things, Alembic copies the table instead
context.configure(connection=conn, target_metadata=Base.metadata, render_as_batch=True)
with context.begin_transaction():
    context.run_migrations()
