"""rat number and revision

A RAT made in the editor has a number (RAT 4), and a revision raised on every
save, so two people editing the same RAT don't overwrite each other unseen.
Existing RATs get their number from their title ("RAT 3 · Transport layer").

Revision ID: 0005
Revises: 0004
Created: 2026-11-26 22:15:45.824972
"""
import re

import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.add_column(sa.Column('number', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('revision', sa.Integer(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('updated', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('updated_by', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_rats_updated_by_users'), 'users', ['updated_by'], ['id'])
    db = op.get_bind()
    for rat_id, title in db.execute(sa.text("SELECT id, title FROM rats")).all():
        m = re.match(r"\s*RAT\s*(\d+)", title or "", re.I)
        if m:
            db.execute(sa.text("UPDATE rats SET number = :n WHERE id = :id"), {"n": int(m.group(1)), "id": rat_id})


def downgrade() -> None:
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_rats_updated_by_users'), type_='foreignkey')
        batch_op.drop_column('updated_by')
        batch_op.drop_column('updated')
        batch_op.drop_column('revision')
        batch_op.drop_column('number')

