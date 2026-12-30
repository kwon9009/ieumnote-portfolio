"""audit_logs에 ip, detail 추가

없는 이메일로 로그인한 기록도 남길 수 있게 counselor_id와 target_id에 NULL을 허용한다.

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-10-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f6a7b8c9d0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQLite는 NOT NULL을 바꿀 때 테이블을 다시 만든다
    with op.batch_alter_table("audit_logs") as batch:
        batch.alter_column("counselor_id", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("target_id", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("ip", sa.String(length=45), nullable=True))
        batch.add_column(sa.Column("detail", sa.String(length=200), nullable=True))


def downgrade() -> None:
    # 상담사나 대상이 비어 있는 기록은 이전 구조에 넣을 수 없다. 접속기록은 2년 이상 보관해야 하므로 지우지 않고 멈춘다
    blank = (
        op.get_bind()
        .execute(sa.text("SELECT COUNT(*) FROM audit_logs WHERE counselor_id IS NULL OR target_id IS NULL"))
        .scalar()
    )
    if blank:
        raise RuntimeError(
            f"audit_logs에 상담사나 대상이 비어 있는 기록이 {blank}개 있어 되돌릴 수 없습니다. 접속기록은 2년 동안 보관해야 합니다."
        )
    with op.batch_alter_table("audit_logs") as batch:
        batch.drop_column("detail")
        batch.drop_column("ip")
        batch.alter_column("target_id", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("counselor_id", existing_type=sa.Integer(), nullable=False)
