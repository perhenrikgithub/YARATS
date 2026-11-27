"""rat change log

Changes to a RAT after its sheets were built (text fixes, scoring adjustments)
are logged; a RAT remembers when its scores last changed and when the scores CSV
was last downloaded, to remind that Canvas needs the new scores.

Revision ID: 0006
Revises: 0005
Created: 2026-11-26 22:55:31.795691
"""
import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('rat_changes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('rat_id', sa.String(), nullable=False),
    sa.Column('at', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('question_id', sa.String(), nullable=True),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('old', sa.Text(), nullable=True),
    sa.Column('new', sa.Text(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['rat_id'], ['rats.id'], name=op.f('fk_rat_changes_rat_id_rats')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_rat_changes_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rat_changes'))
    )
    with op.batch_alter_table('rat_changes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_rat_changes_rat_id'), ['rat_id'], unique=False)

    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.add_column(sa.Column('scores_changed', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('exported', sa.String(), nullable=True))



def downgrade() -> None:
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.drop_column('exported')
        batch_op.drop_column('scores_changed')

    with op.batch_alter_table('rat_changes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_rat_changes_rat_id'))

    op.drop_table('rat_changes')
