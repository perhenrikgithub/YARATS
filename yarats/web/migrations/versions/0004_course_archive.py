"""course archive

A course can be archived (its RATs kept, students and scores deleted) as well as
deleted, both a day after asking: `end_action` ("archive" or "delete") at
`end_at`, which replaces `delete_at`. `archived_at` marks an archived course.

Revision ID: 0004
Revises: 0003
Created: 2026-11-26 20:14:14.548802
"""
import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('end_action', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('end_at', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('archived_at', sa.String(), nullable=True))
    op.execute("UPDATE courses SET end_action = 'delete', end_at = delete_at WHERE delete_at IS NOT NULL")
    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.drop_column('delete_at')


def downgrade() -> None:
    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('delete_at', sa.VARCHAR(), nullable=True))
    op.execute("UPDATE courses SET delete_at = end_at WHERE end_action = 'delete'")
    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.drop_column('archived_at')
        batch_op.drop_column('end_at')
        batch_op.drop_column('end_action')
