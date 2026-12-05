"""the tRAT: a time limit that may close it, counted from its opening

Revision ID: 0011
Revises: 0010
Created: 2026-12-05 12:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.add_column(sa.Column('trat_opened_at', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('trat_minutes', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('trat_autoclose', sa.Boolean(), server_default='0', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.drop_column('trat_autoclose')
        batch_op.drop_column('trat_minutes')
        batch_op.drop_column('trat_opened_at')
