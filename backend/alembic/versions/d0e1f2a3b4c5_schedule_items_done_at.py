"""schedule_items: 완료한 시각(done_at) — 홈 '지난 일정'에서 오늘 완료한 것을 흐리게 남기려고 (F1, 피드백 ⑪)

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-10-28

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd0e1f2a3b4c5'
down_revision: Union[str, Sequence[str], None] = 'c9d0e1f2a3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("schedule_items", sa.Column("done_at", sa.DateTime(), nullable=True))  # 기존 완료 일정은 비어 있다 — 홈에서 '오늘 완료'로 세지 않는다


def downgrade() -> None:
    # 완료한 시각은 기록물이 아니라 화면 보조 칸이라 지워도 된다(상태 칸 status는 그대로 남는다)
    with op.batch_alter_table("schedule_items") as batch:
        batch.drop_column("done_at")
