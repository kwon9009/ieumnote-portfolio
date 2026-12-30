"""counselors에 key_wrap 추가

상담사의 비밀번호로 암호화한 DATA_KEY. 백업 파일에 함께 들어가서 다른 PC에서도 이메일과 비밀번호로 복원할 수 있다.
비어 있으면 다음에 로그인할 때 채운다.

Revision ID: 54c99dcf8262
Revises: d5e6f7a8b9c0
Create Date: 2026-11-06
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "54c99dcf8262"
down_revision: Union[str, Sequence[str], None] = "d5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("counselors") as batch:
        batch.add_column(sa.Column("key_wrap", sa.String(length=400), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("counselors") as batch:
        batch.drop_column("key_wrap")
