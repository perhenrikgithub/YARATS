"""course icon and scheduled deletion

A course has an icon (a Font Awesome name; existing courses get "book") and,
once a site admin has deleted it, the time its data is removed.

Revision ID: 0003
Revises: 0002
Created: 2026-11-26 19:03:10.451250
"""
import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('icon', sa.String(), server_default='book', nullable=False))
        batch_op.add_column(sa.Column('delete_at', sa.String(), nullable=True))



def downgrade() -> None:
    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.drop_column('delete_at')
        batch_op.drop_column('icon')

