"""students에 concern_group, suicide_risk 추가

학생정서행동특성검사의 결과. 상담사가 정하는 케이스의 위험도와는 따로 둔다.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-10-26
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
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
