"""initial: every table, as the site went into use

The migrations written during development (0001-0012) collapsed into one on
2026-12-06; a database at 0012 has exactly this schema and is stamped 0013 by
db.connect (db.DEV_HEAD, db.SQUASHED). Later migrations revise this one.

Revision ID: 0013
Revises:
Created: 2026-12-06 20:03:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0013'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('courses',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('code', sa.String(), nullable=False),
    sa.Column('semester', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('institution', sa.String(), nullable=False),
    sa.Column('programme', sa.String(), nullable=False),
    sa.Column('created', sa.String(), nullable=False),
    sa.Column('icon', sa.String(), server_default='book', nullable=False),
    sa.Column('end_action', sa.String(), nullable=True),
    sa.Column('end_at', sa.String(), nullable=True),
    sa.Column('archived_at', sa.String(), nullable=True),
    sa.Column('trat_weight', sa.Integer(), server_default='30', nullable=False),
    sa.Column('best_rats', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_courses'))
    )
    op.create_table('students',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('login', sa.String(), nullable=False),
    sa.Column('updated', sa.String(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_students'))
    )
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('password_hash', sa.String(), nullable=True),
    sa.Column('site_admin', sa.Boolean(), server_default='0', nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('created', sa.String(), nullable=False),
    sa.Column('session_gen', sa.Integer(), server_default='0', nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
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

    op.create_table('changes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('sheet_id', sa.String(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=True),
    sa.Column('old', sa.String(), nullable=True),
    sa.Column('new', sa.String(), nullable=True),
    sa.Column('source', sa.String(), nullable=False),
    sa.Column('at', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_changes_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_changes'))
    )
    with op.batch_alter_table('changes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_changes_sheet_id'), ['sheet_id'], unique=False)

    op.create_table('course_staff',
    sa.Column('course_id', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_staff_course_id_courses')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_course_staff_user_id_users')),
    sa.PrimaryKeyConstraint('course_id', 'user_id', name=op.f('pk_course_staff'))
    )
    op.create_table('enrollments',
    sa.Column('course_id', sa.String(), nullable=False),
    sa.Column('student_id', sa.String(), nullable=False),
    sa.Column('team', sa.String(), nullable=True),
    sa.Column('section', sa.String(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('updated', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_enrollments_course_id_courses')),
    sa.ForeignKeyConstraint(['student_id'], ['students.id'], name=op.f('fk_enrollments_student_id_students')),
    sa.PrimaryKeyConstraint('course_id', 'student_id', name=op.f('pk_enrollments'))
    )
    op.create_table('invites',
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('expires', sa.String(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_invites_created_by_users')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_invites_user_id_users')),
    sa.PrimaryKeyConstraint('token_hash', name=op.f('pk_invites'))
    )
    op.create_table('rats',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('course_id', sa.String(), nullable=True),
    sa.Column('title', sa.String(), nullable=False),
    sa.Column('date', sa.String(), nullable=True),
    sa.Column('data', sa.Text(), nullable=False),
    sa.Column('state', sa.String(), nullable=False),
    sa.Column('has_trat', sa.Boolean(), server_default='1', nullable=False),
    sa.Column('in_scores', sa.Boolean(), server_default='1', nullable=False),
    sa.Column('trat_state', sa.String(), nullable=True),
    sa.Column('trat_opened_at', sa.String(), nullable=True),
    sa.Column('trat_minutes', sa.Integer(), nullable=True),
    sa.Column('trat_autoclose', sa.Boolean(), server_default='0', nullable=False),
    sa.Column('created', sa.String(), nullable=False),
    sa.Column('closed_at', sa.String(), nullable=True),
    sa.Column('number', sa.Integer(), nullable=True),
    sa.Column('revision', sa.Integer(), server_default='0', nullable=False),
    sa.Column('updated', sa.String(), nullable=True),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.Column('scores_changed', sa.String(), nullable=True),
    sa.Column('exported', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_rats_course_id_courses')),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_rats_updated_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rats'))
    )
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_rats_course_id'), ['course_id'], unique=False)

    op.create_table('uploads',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('course_id', sa.String(), nullable=True),
    sa.Column('filename', sa.String(), nullable=False),
    sa.Column('created', sa.String(), nullable=False),
    sa.Column('pages', sa.Integer(), nullable=False),
    sa.Column('done', sa.Integer(), nullable=False),
    sa.Column('state', sa.String(), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_uploads_course_id_courses')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_uploads_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_uploads'))
    )
    with op.batch_alter_table('uploads', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_uploads_course_id'), ['course_id'], unique=False)

    op.create_table('builds',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('rat_id', sa.String(), nullable=False),
    sa.Column('created', sa.String(), nullable=False),
    sa.Column('layout', sa.String(), nullable=False),
    sa.Column('state', sa.String(), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('pdf', sa.String(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['rat_id'], ['rats.id'], name=op.f('fk_builds_rat_id_rats')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_builds_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_builds'))
    )
    op.create_table('pages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('upload_id', sa.Integer(), nullable=False),
    sa.Column('page', sa.Integer(), nullable=False),
    sa.Column('outcome', sa.String(), nullable=False),
    sa.Column('sheet_id', sa.String(), nullable=True),
    sa.Column('rat_id', sa.String(), nullable=True),
    sa.Column('markers', sa.Integer(), nullable=True),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('image', sa.String(), nullable=True),
    sa.Column('assigned', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['upload_id'], ['uploads.id'], name=op.f('fk_pages_upload_id_uploads')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pages')),
    sa.UniqueConstraint('upload_id', 'page', name=op.f('uq_pages_upload_id'))
    )
    with op.batch_alter_table('pages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_pages_rat_id'), ['rat_id'], unique=False)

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

    op.create_table('sheets',
    sa.Column('sheet_id', sa.String(), nullable=False),
    sa.Column('rat_id', sa.String(), nullable=False),
    sa.Column('build_id', sa.Integer(), nullable=True),
    sa.Column('student_id', sa.String(), nullable=False),
    sa.Column('qr', sa.String(), nullable=False),
    sa.Column('seed', sa.String(), nullable=False),
    sa.Column('layout', sa.String(), nullable=False),
    sa.Column('questions', sa.Text(), nullable=False),
    sa.Column('team', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['build_id'], ['builds.id'], name=op.f('fk_sheets_build_id_builds')),
    sa.ForeignKeyConstraint(['rat_id'], ['rats.id'], name=op.f('fk_sheets_rat_id_rats')),
    sa.ForeignKeyConstraint(['student_id'], ['students.id'], name=op.f('fk_sheets_student_id_students')),
    sa.PrimaryKeyConstraint('sheet_id', name=op.f('pk_sheets'))
    )
    with op.batch_alter_table('sheets', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sheets_rat_id'), ['rat_id'], unique=False)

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

    op.create_table('answers',
    sa.Column('sheet_id', sa.String(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('states', sa.String(), nullable=True),
    sa.Column('auto', sa.String(), nullable=True),
    sa.Column('final', sa.String(), nullable=True),
    sa.Column('source', sa.String(), nullable=False),
    sa.Column('updated', sa.String(), nullable=False),
    sa.Column('reason', sa.String(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['sheet_id'], ['sheets.sheet_id'], name=op.f('fk_answers_sheet_id_sheets')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_answers_user_id_users')),
    sa.PrimaryKeyConstraint('sheet_id', 'position', name=op.f('pk_answers'))
    )
    op.create_table('no_sheet',
    sa.Column('sheet_id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('points', sa.Integer(), nullable=False),
    sa.Column('at', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['sheet_id'], ['sheets.sheet_id'], name=op.f('fk_no_sheet_sheet_id_sheets')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_no_sheet_user_id_users')),
    sa.PrimaryKeyConstraint('sheet_id', name=op.f('pk_no_sheet'))
    )
    op.create_table('review_holds',
    sa.Column('sheet_id', sa.String(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('until', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['sheet_id'], ['sheets.sheet_id'], name=op.f('fk_review_holds_sheet_id_sheets')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_review_holds_user_id_users')),
    sa.PrimaryKeyConstraint('sheet_id', name=op.f('pk_review_holds'))
    )
    op.create_table('scans',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('sheet_id', sa.String(), nullable=False),
    sa.Column('created', sa.String(), nullable=False),
    sa.Column('image', sa.String(), nullable=True),
    sa.Column('markers', sa.Integer(), nullable=True),
    sa.Column('confirmed', sa.Boolean(), nullable=False),
    sa.Column('page_id', sa.Integer(), nullable=True),
    sa.Column('blank', sa.Boolean(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['page_id'], ['pages.id'], name=op.f('fk_scans_page_id_pages')),
    sa.ForeignKeyConstraint(['sheet_id'], ['sheets.sheet_id'], name=op.f('fk_scans_sheet_id_sheets')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_scans_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_scans'))
    )
    with op.batch_alter_table('scans', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_scans_sheet_id'), ['sheet_id'], unique=False)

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



def downgrade() -> None:
    with op.batch_alter_table('scratches', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_scratches_team_sheet_id'))

    op.drop_table('scratches')
    with op.batch_alter_table('scans', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_scans_sheet_id'))

    op.drop_table('scans')
    op.drop_table('review_holds')
    op.drop_table('no_sheet')
    op.drop_table('answers')
    with op.batch_alter_table('team_sheets', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_team_sheets_rat_id'))

    op.drop_table('team_sheets')
    with op.batch_alter_table('sheets', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sheets_rat_id'))

    op.drop_table('sheets')
    with op.batch_alter_table('downloads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_downloads_build_id'))

    op.drop_table('downloads')
    op.drop_table('trat_scores')
    with op.batch_alter_table('rat_changes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_rat_changes_rat_id'))

    op.drop_table('rat_changes')
    with op.batch_alter_table('pages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_pages_rat_id'))

    op.drop_table('pages')
    op.drop_table('builds')
    with op.batch_alter_table('uploads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_uploads_course_id'))

    op.drop_table('uploads')
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_rats_course_id'))

    op.drop_table('rats')
    op.drop_table('invites')
    op.drop_table('enrollments')
    op.drop_table('course_staff')
    with op.batch_alter_table('changes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_changes_sheet_id'))

    op.drop_table('changes')
    with op.batch_alter_table('audit', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_audit_key'))

    op.drop_table('audit')
    op.drop_table('users')
    op.drop_table('students')
    op.drop_table('courses')
