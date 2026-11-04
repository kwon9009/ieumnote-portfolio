"""문서 양식 표 (F9-b-④, 결정 77): 상담사가 화면에서 고친 양식을 문서마다 한 줄, 학교 공용으로 — form_templates(kind 유니크 · spec JSON · updated_by · updated_at).
기본 양식은 코드(services/forms.py)에 있어 줄이 없으면 공식 양식 그대로다. 내릴 땐 표를 지운다(고친 양식은 사라진다 — 기본 양식으로 돌아간다).

Revision ID: e1f0a9b8c7d6
Revises: d0e9f8a7b6c5
Create Date: 2026-11-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e1f0a9b8c7d6'
down_revision: Union[str, Sequence[str], None] = 'd0e9f8a7b6c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'form_templates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('spec', sa.Text(), nullable=False),
        sa.Column('updated_by', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['updated_by'], ['counselors.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('kind', name='uq_form_templates_kind'),
    )


def downgrade() -> None:
    op.drop_table('form_templates')
