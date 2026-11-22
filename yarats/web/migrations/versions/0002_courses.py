"""courses, course staff, invites, enrollments

RATs and uploads belong to a course; staff have a role per course; a student's
team is per course (enrollments). Existing RATs get the course their file names
(code and semester); their students are enrolled there with the team they had.

Revision ID: 0002
Revises: 0001
Created: 2026-11-22 01:38:16.942318
"""
import json
import re

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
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
    sa.PrimaryKeyConstraint('id', name=op.f('pk_courses'))
    )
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
    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.add_column(sa.Column('course_id', sa.String(), nullable=True))
        batch_op.create_index(batch_op.f('ix_rats_course_id'), ['course_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_rats_course_id_courses'), 'courses', ['course_id'], ['id'])

    with op.batch_alter_table('uploads', schema=None) as batch_op:
        batch_op.add_column(sa.Column('course_id', sa.String(), nullable=True))
        batch_op.create_index(batch_op.f('ix_uploads_course_id'), ['course_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_uploads_course_id_courses'), 'courses', ['course_id'], ['id'])

    _move_data()

    with op.batch_alter_table('students', schema=None) as batch_op:
        batch_op.drop_column('active')
        batch_op.drop_column('section')
        batch_op.drop_column('team')

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('site_admin', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.alter_column('password_hash',
               existing_type=sa.VARCHAR(),
               nullable=True)
        batch_op.drop_column('role')



def course_slug(code: str, semester: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{code} {semester}".lower()).strip("-") or "course"


def _move_data() -> None:
    db = op.get_bind()
    now = db.execute(sa.text("SELECT datetime('now')")).scalar()
    for rat_id, data in db.execute(sa.text("SELECT id, data FROM rats")).all():
        course = (json.loads(data).get("course") or {})
        cid = course_slug(course.get("code", ""), course.get("semester", ""))
        db.execute(sa.text("INSERT OR IGNORE INTO courses (id, code, semester, name, institution, programme, created) "
                           "VALUES (:id, :code, :sem, :name, :inst, :prog, :now)"),
                   {"id": cid, "code": course.get("code") or cid, "sem": course.get("semester") or "",
                    "name": course.get("name") or "", "inst": course.get("institution") or "",
                    "prog": course.get("programme") or "", "now": now})
        db.execute(sa.text("UPDATE rats SET course_id=:c WHERE id=:r"), {"c": cid, "r": rat_id})
    db.execute(sa.text(
        "INSERT OR IGNORE INTO enrollments (course_id, student_id, team, section, active, updated) "
        "SELECT DISTINCT r.course_id, st.id, st.team, st.section, st.active, st.updated FROM students st "
        "JOIN sheets sh ON sh.student_id = st.id JOIN rats r ON r.id = sh.rat_id"))
    db.execute(sa.text(
        "UPDATE uploads SET course_id = (SELECT r.course_id FROM pages p JOIN rats r ON r.id = p.rat_id "
        "WHERE p.upload_id = uploads.id LIMIT 1)"))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('role', sa.VARCHAR(), nullable=False, server_default='ta'))
        batch_op.alter_column('password_hash',
               existing_type=sa.VARCHAR(),
               nullable=False)
        batch_op.drop_column('site_admin')

    with op.batch_alter_table('uploads', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_uploads_course_id_courses'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_uploads_course_id'))
        batch_op.drop_column('course_id')

    with op.batch_alter_table('students', schema=None) as batch_op:
        batch_op.add_column(sa.Column('team', sa.VARCHAR(), nullable=True))
        batch_op.add_column(sa.Column('section', sa.VARCHAR(), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('active', sa.BOOLEAN(), nullable=False, server_default=sa.true()))

    with op.batch_alter_table('rats', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_rats_course_id_courses'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_rats_course_id'))
        batch_op.drop_column('course_id')

    op.drop_table('invites')
    op.drop_table('enrollments')
    op.drop_table('course_staff')
    op.drop_table('courses')
