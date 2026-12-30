"""class_sessions 테이블 추가

학급 실시. 세션에서 만든 실시는 assessment_runs.session_id로 연결한다.

Revision ID: b8c7d6e5f4a3
Revises: a9b8c7d6e5f4
Create Date: 2026-11-03
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8c7d6e5f4a3"
down_revision: Union[str, Sequence[str], None] = "a9b8c7d6e5f4"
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
    # 테이블을 다시 만들지 않으므로 AUTOINCREMENT가 유지된다
    op.add_column("assessment_runs", sa.Column("session_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table(
        "assessment_runs", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch:
        batch.drop_column("session_id")
    op.drop_index("ix_class_sessions_code", table_name="class_sessions")
    op.drop_table("class_sessions")
