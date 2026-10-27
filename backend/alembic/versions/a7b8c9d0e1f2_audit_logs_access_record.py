"""audit_logs: 접속지(ip) · detail 칸, 로그인 실패 기록을 위해 counselor_id · target_id 를 비울 수 있게 (P5-4)

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-10-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a7b8c9d0e1f2'
down_revision: Union[str, Sequence[str], None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQLite는 칸의 NOT NULL을 바로 못 바꿔서 표를 다시 만든다(batch). 기존 줄은 그대로 옮겨지고 새 칸은 비어 있다
    with op.batch_alter_table("audit_logs") as batch:
        batch.alter_column("counselor_id", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("target_id", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("ip", sa.String(length=45), nullable=True))
        batch.add_column(sa.Column("detail", sa.String(length=200), nullable=True))


def downgrade() -> None:
    # 상담사나 대상이 비어 있는 줄(없는 이메일의 로그인 실패)은 옛 모양(NOT NULL)에 들어갈 수 없다 — 지우지 않고 멈춘다(접속기록은 2년 이상 보관)
    blank = op.get_bind().execute(sa.text("SELECT COUNT(*) FROM audit_logs WHERE counselor_id IS NULL OR target_id IS NULL")).scalar()
    if blank:
        raise RuntimeError(f"audit_logs에 상담사나 대상이 비어 있는 줄이 {blank}개 있어(로그인 실패 기록) 되돌릴 수 없습니다 — 접속기록은 지우지 않습니다(2년 보관).")
    with op.batch_alter_table("audit_logs") as batch:
        batch.drop_column("detail")
        batch.drop_column("ip")
        batch.alter_column("target_id", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("counselor_id", existing_type=sa.Integer(), nullable=False)
