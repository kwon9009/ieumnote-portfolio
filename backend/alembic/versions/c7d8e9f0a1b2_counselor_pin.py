"""counselors: pin_hash — 잠금 해제 PIN의 해시 (F20-b, 결정 96)

잠금 창을 숫자 PIN(4~6자리)으로 풀게 한다. 비어 있으면 PIN이 없어 비밀번호로만 푼다. PIN 원문은 저장하지 않는다(비밀번호와 같은 해시).

Revision ID: c7d8e9f0a1b2
Revises: b1c2d3e4f5a6
Create Date: 2026-11-10
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c7d8e9f0a1b2'
down_revision: Union[str, Sequence[str], None] = 'b1c2d3e4f5a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("counselors") as batch:
        batch.add_column(sa.Column("pin_hash", sa.String(length=255), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("counselors") as batch:
        batch.drop_column("pin_hash")
