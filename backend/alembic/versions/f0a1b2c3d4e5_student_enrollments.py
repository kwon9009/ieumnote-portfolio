"""student_enrollments: 학생의 학적 이력 (F25-l, 결정 152). 학생 한 명에 학년도마다 한 줄: 그해의 자리(학년, 반, 번호)와 상태, 다닌 기간.

학생 표(students)는 지금의 자리 하나만 가진다. 진급하면 자리를 덮어써서 지난해의 자리가 남지 않았다(피드백 7번, 13번).
이 표가 지난 자리를 맡는다. 학생 표의 지금 자리는 그대로 두고(화면과 서류가 쓴다), 지금 자리의 학년도 줄은 앱이 늘 같은 값으로 맞춘다(models의 학생 이벤트).
올릴 때 학생마다 지금 자리로 한 줄을 만든다(상태는 재학). 지난해의 자리는 온전히 남아 있는 곳이 없어 만들지 않는다(일지에는 학년과 반만 있고 번호가 없다).
내리면 표를 지운다. 학생 표의 지금 자리는 그대로다.

Revision ID: f0a1b2c3d4e5
Revises: e9f0a1b2c3d4
Create Date: 2026-12-09
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f0a1b2c3d4e5'
down_revision: Union[str, Sequence[str], None] = 'e9f0a1b2c3d4'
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
        sa.Column("status", sa.String(length=12), server_default=sa.text("'enrolled'"), nullable=False),   # enrolled(재학), transferred(전출), withdrawn(자퇴), graduated(졸업)
        sa.Column("started_on", sa.Date(), nullable=True),   # 비어 있으면 그 학년도의 처음부터
        sa.Column("ended_on", sa.Date(), nullable=True),     # 비어 있으면 끝까지
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "school_year", name="uq_student_enrollments_year"),   # 한 학생에 학년도마다 한 줄
    )
    op.create_index("ix_student_enrollments_class", "student_enrollments", ["school_year", "grade", "class_no"])   # 그해 그 반의 학생 찾기
    # 있던 학생마다 지금 자리로 한 줄. 자리 칸은 암호 칸이 아니라 SQL로 옮길 수 있다
    op.execute("INSERT INTO student_enrollments (student_id, school_year, grade, class_no, number) SELECT id, school_year, grade, class_no, number FROM students")


def downgrade() -> None:
    op.drop_index("ix_student_enrollments_class", table_name="student_enrollments")
    op.drop_table("student_enrollments")
