"""sheet team and audit log

A sheet keeps the team printed on it (`sheets.team`), so a later roster doesn't
move a student's earlier RATs to their new team; existing sheets take the team
their student has now. `audit` logs the changes that had no log of their own:
courses, accounts, staff roles, the roster, deleting and closing RATs.

Revision ID: 0007
Revises: 0006
Created: 2026-12-01 10:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('sheets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('team', sa.String(), nullable=True))
    op.execute("""
        UPDATE sheets SET team = (
            SELECT e.team FROM enrollments e JOIN rats r ON r.course_id = e.course_id
            WHERE e.student_id = sheets.student_id AND r.id = sheets.rat_id)
    """)

    op.create_table('audit',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('at', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('what', sa.String(), nullable=False),
    sa.Column('key', sa.String(), nullable=False),
    sa.Column('field', sa.String(), nullable=True),
    sa.Column('old', sa.Text(), nullable=True),
    sa.Column('new', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_audit_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit'))
    )
    with op.batch_alter_table('audit', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_audit_key'), ['key'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('audit', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_audit_key'))
    op.drop_table('audit')
    with op.batch_alter_table('sheets', schema=None) as batch_op:
        batch_op.drop_column('team')
