"""drawing_records, drawing_images 테이블 추가

그림검사(HTP, KFD) 기록. 백업이 DB 파일만 다루므로 그림도 DB에 암호화해 저장한다.

Revision ID: b1c2d3e4f5a6
Revises: 54c99dcf8262
Create Date: 2026-11-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "54c99dcf8262"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "drawing_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("counselor_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=4), nullable=False),
        sa.Column("tested_on", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("layout", sa.String(length=10), nullable=False),
        sa.Column("inquiry", sa.Text(), nullable=True),
        sa.Column("observation", sa.Text(), nullable=True),
        sa.Column("opinion", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
        sa.ForeignKeyConstraint(["counselor_id"], ["counselors.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drawing_records_student_id", "drawing_records", ["student_id"])
    op.create_table(
        "drawing_images",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("part", sa.String(length=10), nullable=False),
        sa.Column("content_type", sa.String(length=20), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["record_id"], ["drawing_records.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drawing_images_record_id", "drawing_images", ["record_id"])


def downgrade() -> None:
    op.drop_index("ix_drawing_images_record_id", table_name="drawing_images")
    op.drop_table("drawing_images")
    op.drop_index("ix_drawing_records_student_id", table_name="drawing_records")
    op.drop_table("drawing_records")
