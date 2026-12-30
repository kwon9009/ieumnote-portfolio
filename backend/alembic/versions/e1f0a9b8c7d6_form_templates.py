"""form_templates 테이블 추가

상담사가 고친 문서 양식. 줄이 없으면 기본 양식(services/forms.py)을 쓴다.

Revision ID: e1f0a9b8c7d6
Revises: d0e9f8a7b6c5
Create Date: 2026-11-04
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e1f0a9b8c7d6"
down_revision: Union[str, Sequence[str], None] = "d0e9f8a7b6c5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "form_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("spec", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["counselors.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kind", name="uq_form_templates_kind"),
    )


def downgrade() -> None:
    op.drop_table("form_templates")
