"""school_seals: 학교 직인 그림 (F25-q, 결정 157). 학교 공용 한 줄(id = 1).

서류 맺음 부분의 '학교장 (직인)' 자리에 직인 그림을 넣어 인쇄할 수 있게 한다(피드백 15번).
그림은 학교가 전자이미지관인대장에 등록한 직인의 파일을 올린 것이고, 표 안에 암호로 둔다(그림검사 그림 drawing_images.data와 같은 방식).
올려도 줄은 생기지 않는다. 처음에는 직인 그림을 쓰지 않는 학교다. 내리면 표를 지운다(올려 둔 직인 그림도 함께 사라진다).

Revision ID: a1b2c3d4e5f6
Revises: f0a1b2c3d4e5
Create Date: 2026-12-09
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = 'f0a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "school_seals",
        sa.Column("id", sa.Integer(), nullable=False),   # 늘 1
        sa.Column("content_type", sa.String(length=20), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.Text(), nullable=False),   # 암호문(enc:v1:...)
        sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("counselors.id"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("school_seals")
