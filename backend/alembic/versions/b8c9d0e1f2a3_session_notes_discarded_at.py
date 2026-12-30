"""session_notes에 discarded_at 추가

지운 일지는 폐기 대기로 두고 실제로 지우지 않는다.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-10-27
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b8c9d0e1f2a3"
down_revision: Union[str, Sequence[str], None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # NULL이면 지우지 않은 일지
    op.add_column("session_notes", sa.Column("discarded_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    # 지운 일지가 있으면 되돌리지 않는다. 기록물의 폐기는 심의를 거쳐야 해서 여기서 정할 수 없다(공공기록물법 제27조)
    discarded = (
        op.get_bind().execute(sa.text("SELECT COUNT(*) FROM session_notes WHERE discarded_at IS NOT NULL")).scalar()
    )
    if discarded:
        raise RuntimeError(
            f"지운 일지가 {discarded}건 있어 되돌릴 수 없습니다. 복원하거나 기록물 절차에 따라 폐기한 뒤 다시 실행하세요."
        )
    with op.batch_alter_table("session_notes") as batch:
        batch.drop_column("discarded_at")
