"""학교 설정 (F14-a, 결정 78): 학교 공용 한 줄 school_settings(이름 · Wee 설치 구분 · 2학기 시작일 · 교시 시각 JSON · 누가 언제)와
counselors의 나이스 값 두 칸(neis_category · neis_affiliation — 비어 있으면 가이드 예시의 기본값). 줄이 없으면 기본값이라 데이터를 옮기지 않는다.
내릴 땐 표를 지우고 두 칸을 뺀다(SQLite는 칸 빼기를 표 다시 만들기로 한다 — batch).

Revision ID: f2a1b0c9d8e7
Revises: e1f0a9b8c7d6
Create Date: 2026-11-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f2a1b0c9d8e7'
down_revision: Union[str, Sequence[str], None] = 'e1f0a9b8c7d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'school_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('wee', sa.String(length=10), nullable=False),
        sa.Column('second_term_from', sa.String(length=5), nullable=False),
        sa.Column('periods', sa.Text(), nullable=False),
        sa.Column('updated_by', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['updated_by'], ['counselors.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.add_column('counselors', sa.Column('neis_category', sa.String(length=10), nullable=True))
    op.add_column('counselors', sa.Column('neis_affiliation', sa.String(length=30), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('counselors') as batch:
        batch.drop_column('neis_affiliation')
        batch.drop_column('neis_category')
    op.drop_table('school_settings')
