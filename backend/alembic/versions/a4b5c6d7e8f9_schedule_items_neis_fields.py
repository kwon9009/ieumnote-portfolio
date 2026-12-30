"""schedule_items에 나이스 칸 추가

학생이 없는 일정(학급 검사, 회의, 행정 업무)을 완료할 때 적는 값. 학생 일정의 값은 상담일지에 있다.
neis_line은 학생 이름이 들어갈 수 있어 암호화하고, 나머지는 통계에서 집계하므로 평문으로 둔다.

Revision ID: a4b5c6d7e8f9
Revises: f2a3b4c5d6e7
Create Date: 2026-11-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a4b5c6d7e8f9"
down_revision: Union[str, Sequence[str], None] = "f2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ADDED = (
    ("neis_group", sa.Column("neis_group", sa.String(length=20), nullable=True)),  # 나이스 중분류
    ("neis_type", sa.Column("neis_type", sa.String(length=64), nullable=True)),  # 나이스 상담구분
    ("minutes", sa.Column("minutes", sa.Integer(), nullable=True)),  # 분
    ("headcount", sa.Column("headcount", sa.Integer(), nullable=True)),  # 상담인원
    ("neis_line", sa.Column("neis_line", sa.Text(), nullable=True)),  # 암호화
)


def upgrade() -> None:
    conn = op.get_bind()
    existing = {column["name"] for column in sa.inspect(conn).get_columns("schedule_items")}
    for name, column in ADDED:
        if name not in existing:
            op.add_column("schedule_items", column)


def downgrade() -> None:
    conn = op.get_bind()
    existing = {column["name"] for column in sa.inspect(conn).get_columns("schedule_items")}
    with op.batch_alter_table("schedule_items") as batch:  # SQLite는 칸을 지울 때도 테이블을 다시 만든다
        for name, _column in ADDED:
            if name in existing:
                batch.drop_column(name)
