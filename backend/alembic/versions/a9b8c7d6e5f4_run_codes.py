"""run_codes: 다른 기기에서 실시(F6, 결정 72) — 한 실시에 1회용 6자리 코드. 학생 기기는 이 코드로만 들어온다.

코드는 2시간짜리 임시 값이라 내릴 때 그냥 지운다(실시 · 응답은 assessment_runs에 그대로).

Revision ID: a9b8c7d6e5f4
Revises: e8f9a0b1c2d3
Create Date: 2026-11-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a9b8c7d6e5f4'
down_revision: Union[str, Sequence[str], None] = 'e8f9a0b1c2d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "run_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("assessment_runs.id"), nullable=False, unique=True),
        sa.Column("code", sa.String(length=6), nullable=False),
        sa.Column("key", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("opened_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("counselors.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_run_codes_code", "run_codes", ["code"])


def downgrade() -> None:
    op.drop_index("ix_run_codes_code", table_name="run_codes")
    op.drop_table("run_codes")
