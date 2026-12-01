"""the tRAT: team sheets, scratches, scores set by hand; downloads

`team_sheets` holds one card per team and RAT (its option order, the hashes of its
link and short code), `scratches` every scratch on it, unique per question and
attempt; `trat_scores` a student's tRAT score set by hand. A RAT gets `has_trat`, `in_scores` and
`trat_state` (not started, open, closed, cancelled). `downloads` records who
downloaded a build's PDF, and when.

Revision ID: 0008
Revises: 0007
Created: 2026-12-01 18:17:03
"""
import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('trat_scores',
    sa.Column('rat_id', sa.String(), nullable=False),
    sa.Column('student_id', sa.String(), nullable=False),
    sa.Column('points', sa.Integer(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('at', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['rat_id'], ['rats.id'], name=op.f('fk_trat_scores_rat_id_rats')),
    sa.ForeignKeyConstraint(['student_id'], ['students.id'], name=op.f('fk_trat_scores_student_id_students')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_trat_scores_user_id_users')),
    sa.PrimaryKeyConstraint('rat_id', 'student_id', name=op.f('pk_trat_scores'))
    )
    op.create_table('downloads',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('build_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('at', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['build_id'], ['builds.id'], name=op.f('fk_downloads_build_id_builds')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_downloads_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_downloads'))
    )
    with op.batch_alter_table('downloads', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_downloads_build_id'), ['build_id'], unique=False)

    op.create_table('team_sheets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('rat_id', sa.String(), nullable=False),
    sa.Column('team', sa.String(), nullable=False),
    sa.Column('build_id', sa.Integer(), nullable=True),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('code_hash', sa.String(), nullable=False),
    sa.Column('seed', sa.String(), nullable=False),
    sa.Column('questions', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['build_id'], ['builds.id'], name=op.f('fk_team_sheets_build_id_builds')),
    sa.ForeignKeyConstraint(['rat_id'], ['rats.id'], name=op.f('fk_team_sheets_rat_id_rats')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_team_sheets')),
    sa.UniqueConstraint('code_hash', name=op.f('uq_team_sheets_code_hash')),
    sa.UniqueConstraint('rat_id', 'team', name=op.f('uq_team_sheets_rat_id')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_team_sheets_token_hash'))
    )
    with op.batch_alter_table('team_sheets', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_team_sheets_rat_id'), ['rat_id'], unique=False)

    op.create_table('scratches',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('team_sheet_id', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('attempt', sa.Integer(), nullable=False),
    sa.Column('letter', sa.String(), nullable=False),
    sa.Column('at', sa.String(), nullable=False),
    sa.Column('device', sa.String(), nullable=True),
    sa.Column('void_at', sa.String(), nullable=True),
    sa.Column('void_by', sa.Integer(), nullable=True),
    sa.Column('void_reason', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['team_sheet_id'], ['team_sheets.id'], name=op.f('fk_scratches_team_sheet_id_team_sheets')),
    sa.ForeignKeyConstraint(['void_by'], ['users.id'], name=op.f('fk_scratches_void_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_scratches')),
    sa.UniqueConstraint('team_sheet_id', 'position', 'attempt', name=op.f('uq_scratches_team_sheet_id'))
    )
    with op.batch_alter_table('scratches', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_scratches_team_sheet_id'), ['team_sheet_id'], unique=False)

    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.add_column(sa.Column('has_trat', sa.Boolean(), server_default='1', nullable=False))
        batch_op.add_column(sa.Column('in_scores', sa.Boolean(), server_default='1', nullable=False))
        batch_op.add_column(sa.Column('trat_state', sa.String(), nullable=True))



def downgrade() -> None:
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.drop_column('trat_state')
        batch_op.drop_column('in_scores')
        batch_op.drop_column('has_trat')

    with op.batch_alter_table('scratches', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_scratches_team_sheet_id'))

    op.drop_table('scratches')
    with op.batch_alter_table('team_sheets', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_team_sheets_rat_id'))

    op.drop_table('team_sheets')
    with op.batch_alter_table('downloads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_downloads_build_id'))

    op.drop_table('downloads')
    op.drop_table('trat_scores')
