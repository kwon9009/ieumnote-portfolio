"""session_notes에 kind 추가

student(학생 상담), guardian(보호자 상담). 보호자 상담은 회기로 세지 않는다.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-10-26
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, Sequence[str], None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("session_notes") as batch:
        batch.add_column(sa.Column("kind", sa.String(length=10), nullable=False, server_default=sa.text("'student'")))


def downgrade() -> None:
    with op.batch_alter_table("session_notes") as batch:
        batch.drop_column("kind")
