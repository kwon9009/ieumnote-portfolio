"""class_session_students: 학급 실시에 참여할 학생 (F25-i, 결정 149). 반의 일부만 골라 세션을 열면 고른 학생마다 한 줄이 생긴다.

줄이 없는 세션은 반 전체다. 그래서 전부터 있던 세션은 그대로 반 전체로 남는다(옮길 자료가 없다).
세션은 3시간짜리 임시 값이라 내릴 때 표를 지운다(실시와 응답은 assessment_runs에 그대로 남는다).

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
Create Date: 2026-12-07
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd8e9f0a1b2c3'
down_revision: Union[str, Sequence[str], None] = 'c7d8e9f0a1b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "class_session_students",
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("class_sessions.id"), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("students.id"), nullable=False),
        sa.PrimaryKeyConstraint("session_id", "student_id"),
    )


def downgrade() -> None:
    op.drop_table("class_session_students")
