"""student_enrollments 테이블 추가

학년도마다의 자리(학년, 반, 번호)와 학적. students에는 지금 자리만 있어서 진급하면 지난해의 자리가 사라졌다.
지금 학년도의 줄은 앱이 students와 같게 맞춘다(models.py의 이벤트).

Revision ID: f0a1b2c3d4e5
Revises: e9f0a1b2c3d4
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f0a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = "e9f0a1b2c3d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "student_enrollments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("students.id"), nullable=False),
        sa.Column("school_year", sa.Integer(), nullable=False),
        sa.Column("grade", sa.Integer(), nullable=False),
        sa.Column("class_no", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        # enrolled | transferred | withdrawn | graduated
        sa.Column("status", sa.String(length=12), server_default=sa.text("'enrolled'"), nullable=False),
        sa.Column("started_on", sa.Date(), nullable=True),  # NULL이면 학년도의 처음부터
        sa.Column("ended_on", sa.Date(), nullable=True),  # NULL이면 학년도의 끝까지
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "school_year", name="uq_student_enrollments_year"),
    )
    op.create_index("ix_student_enrollments_class", "student_enrollments", ["school_year", "grade", "class_no"])
    # 이미 있는 학생은 지금 자리로 한 줄을 만든다
    op.execute(
        "INSERT INTO student_enrollments (student_id, school_year, grade, class_no, number) SELECT id, school_year, grade, class_no, number FROM students"
    )


def downgrade() -> None:
    op.drop_index("ix_student_enrollments_class", table_name="student_enrollments")
    op.drop_table("student_enrollments")
