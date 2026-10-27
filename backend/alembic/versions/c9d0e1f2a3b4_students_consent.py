"""students: 상담 동의(민감정보 별도 동의) 동의일 · 동의자 칸 (P5-6, 결정 22)

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-10-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c9d0e1f2a3b4'
down_revision: Union[str, Sequence[str], None] = 'b8c9d0e1f2a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("students", sa.Column("consent_at", sa.Date(), nullable=True))  # 비어 있으면 '확인 전'
    op.add_column("students", sa.Column("consent_by", sa.String(length=10), nullable=True))  # student | guardian


def downgrade() -> None:
    # 적어 둔 동의 기록을 이행이 지우지는 않는다 — 비운 뒤에 되돌린다
    recorded = op.get_bind().execute(sa.text("SELECT COUNT(*) FROM students WHERE consent_at IS NOT NULL OR consent_by IS NOT NULL")).scalar()
    if recorded:
        raise RuntimeError(f"상담 동의가 적힌 학생이 {recorded}명 있어 되돌릴 수 없습니다 — 동의 기록은 이행이 지우지 않습니다.")
    with op.batch_alter_table("students") as batch:
        batch.drop_column("consent_by")
        batch.drop_column("consent_at")
