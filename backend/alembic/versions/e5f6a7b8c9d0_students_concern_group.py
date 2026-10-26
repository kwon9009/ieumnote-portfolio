"""students: 학생정서·행동특성검사 관심군 칸 — concern_group(general · priority · 없음) · suicide_risk (4-9-d, 다른 상담 도구 벤치마크 3번)

케이스의 위험도(우리 판단)와 출처가 다른 공식 검사 결과라 학생에 붙는 별도 칸. 기존 행은 '해당 없음'.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-10-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, Sequence[str], None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("students") as batch:
        batch.add_column(sa.Column("concern_group", sa.String(length=10), nullable=True))
        batch.add_column(sa.Column("suicide_risk", sa.Boolean(), nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    with op.batch_alter_table("students") as batch:
        batch.drop_column("suicide_risk")
        batch.drop_column("concern_group")
