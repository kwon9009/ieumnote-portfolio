"""class_sessions: 학급 실시(F7, 결정 73) — 한 반에 세션 코드 하나. assessment_runs.session_id로 그 세션에서 만든 실시를 잇는다.

세션은 3시간짜리 임시 값이라 내릴 때 지운다(실시 · 응답은 assessment_runs에 그대로, session_id 칸만 빠진다).
assessment_runs는 AUTOINCREMENT를 지켜야 한다(80721e58a67a) — 칸을 더할 땐 ALTER로, 뺄 땐 table_kwargs로.

Revision ID: b8c7d6e5f4a3
Revises: a9b8c7d6e5f4
Create Date: 2026-11-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b8c7d6e5f4a3'
down_revision: Union[str, Sequence[str], None] = 'a9b8c7d6e5f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "class_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("counselor_id", sa.Integer(), sa.ForeignKey("counselors.id"), nullable=False),
        sa.Column("assessment_id", sa.String(length=50), sa.ForeignKey("assessments.id"), nullable=False),
        sa.Column("school_year", sa.Integer(), nullable=False),
        sa.Column("grade", sa.Integer(), nullable=False),
        sa.Column("class_no", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=6), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_class_sessions_code", "class_sessions", ["code"])
    op.add_column("assessment_runs", sa.Column("session_id", sa.Integer(), nullable=True))  # ALTER ADD COLUMN — 표를 다시 만들지 않아 AUTOINCREMENT가 남는다


def downgrade() -> None:
    with op.batch_alter_table("assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}) as batch:
        batch.drop_column("session_id")
    op.drop_index("ix_class_sessions_code", table_name="class_sessions")
    op.drop_table("class_sessions")
