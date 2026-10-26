"""session_notes: 구분 칸 kind — student(학생 회기) · guardian(보호자 상담) (4-10, 결정 18)

보호자 통화도 일지로 남기되 회기로 세지 않는다. 기존 일지는 전부 학생 회기.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-10-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f6a7b8c9d0e1'
down_revision: Union[str, Sequence[str], None] = 'e5f6a7b8c9d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("session_notes") as batch:
        batch.add_column(sa.Column("kind", sa.String(length=10), nullable=False, server_default=sa.text("'student'")))


def downgrade() -> None:
    with op.batch_alter_table("session_notes") as batch:
        batch.drop_column("kind")
