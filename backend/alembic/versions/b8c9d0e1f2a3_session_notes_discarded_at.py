"""session_notes: 지운 일지는 폐기 대기(discarded_at)로 — 진짜 지우지 않는다 (P5-5, 결정 4)

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-10-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b8c9d0e1f2a3'
down_revision: Union[str, Sequence[str], None] = 'a7b8c9d0e1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("session_notes", sa.Column("discarded_at", sa.DateTime(), nullable=True))  # 비어 있으면 살아 있는 일지


def downgrade() -> None:
    # 지운 일지가 있으면 되돌리지 않는다 — 옛 모양엔 '지운 일지'가 없어 진짜 지우거나 되살려야 하는데, 어느 쪽도 이행이 정할 일이 아니다(공공기록물법 제27조: 폐기는 심의를 거친다)
    discarded = op.get_bind().execute(sa.text("SELECT COUNT(*) FROM session_notes WHERE discarded_at IS NOT NULL")).scalar()
    if discarded:
        raise RuntimeError(f"지운 일지(폐기 대기)가 {discarded}건 있어 되돌릴 수 없습니다 — 되살리거나 학교 기록물 절차로 폐기한 뒤에.")
    with op.batch_alter_table("session_notes") as batch:
        batch.drop_column("discarded_at")
