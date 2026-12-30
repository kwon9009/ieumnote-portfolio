"""school_settings 테이블 추가

학교 이름, Wee 설치 구분, 2학기 시작일, 교시. counselors에는 나이스에 적는 구분과 소속을 더한다.

Revision ID: f2a1b0c9d8e7
Revises: e1f0a9b8c7d6
Create Date: 2026-11-04
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2a1b0c9d8e7"
down_revision: Union[str, Sequence[str], None] = "e1f0a9b8c7d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("wee", sa.String(length=10), nullable=False),
        sa.Column("second_term_from", sa.String(length=5), nullable=False),
        sa.Column("periods", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["counselors.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.add_column("counselors", sa.Column("neis_category", sa.String(length=10), nullable=True))
    op.add_column("counselors", sa.Column("neis_affiliation", sa.String(length=30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("counselors") as batch:
        batch.drop_column("neis_affiliation")
        batch.drop_column("neis_category")
    op.drop_table("school_settings")
